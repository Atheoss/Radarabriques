"""Lecture des flux produits des réseaux d'affiliation (CSV ou XML, compressés ou non).

Les flux peuvent contenir tout le catalogue d'un marchand : on les lit en continu,
ligne par ligne, sans tout charger en mémoire, et on ne garde que les produits LEGO.
"""

from __future__ import annotations

import contextlib
import csv
import gzip
import io
import itertools
import logging
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import requests

from . import USER_AGENT
from .sets import est_lego, normaliser_ean

log = logging.getLogger(__name__)

csv.field_size_limit(10_000_000)  # certaines descriptions dépassent la limite par défaut

# Correspondance champ -> colonne(s) du flux. Une liste = première colonne non vide.
PREREGLAGES: dict[str, dict] = {
    "awin": {
        "titre": "product_name",
        "prix": ["search_price", "store_price", "display_price"],
        "lien": "aw_deep_link",
        "marchand": "merchant_name",
        "ean": ["ean", "product_GTIN"],
        "stock": ["in_stock", "stock_status"],
        "marque": "brand_name",
        "image": ["merchant_image_url", "aw_image_url"],
        "devise": "currency",
    },
}


@dataclass
class Offre:
    titre: str
    prix: float
    lien: str
    marchand: str
    en_stock: bool
    ean: str | None = None
    marque: str | None = None
    image: str | None = None
    source: str = ""
    numero: str | None = None  # rempli à l'identification


def lire_prix(valeur) -> float | None:
    """« 89.99 », « 89,99 € », « 1 299,99 », « EUR89.99 » -> float ; None si illisible."""
    if valeur is None:
        return None
    texte = re.sub(r"[^\d,.]", "", str(valeur))
    if not texte:
        return None
    if "," in texte and "." in texte:
        # Le dernier séparateur est le séparateur décimal.
        if texte.rfind(",") > texte.rfind("."):
            texte = texte.replace(".", "").replace(",", ".")
        else:
            texte = texte.replace(",", "")
    else:
        texte = texte.replace(",", ".")
    try:
        prix = float(texte)
    except ValueError:
        return None
    return prix if prix > 0 else None


_STOCK_NON = ("out of stock", "outofstock", "rupture", "indisponible", "unavailable", "épuisé", "epuise")
_STOCK_OUI = ("in stock", "instock", "in_stock", "en stock", "disponible", "available")


def lire_stock(valeur) -> bool | None:
    """Interprète une colonne de stock ; None si la valeur est absente ou inconnue."""
    if valeur is None:
        return None
    texte = str(valeur).strip().lower()
    if not texte:
        return None
    if texte in ("yes", "y", "true", "oui"):
        return True
    if texte in ("no", "n", "false", "non"):
        return False
    # Les négations d'abord : « indisponible » contient « disponible ».
    if any(mot in texte for mot in _STOCK_NON):
        return False
    if any(mot in texte for mot in _STOCK_OUI):
        return True
    try:
        return float(texte.replace(",", ".")) > 0  # quantité en stock
    except ValueError:
        return None


def _colonnes(source: dict) -> dict:
    colonnes = source.get("colonnes", "awin")
    if isinstance(colonnes, str):
        if colonnes not in PREREGLAGES:
            raise ValueError(f"préréglage de colonnes inconnu : {colonnes}")
        return PREREGLAGES[colonnes]
    if not isinstance(colonnes, dict):
        raise ValueError("« colonnes » doit être un préréglage ou un dictionnaire")
    return colonnes


def _champ(ligne: dict, cles) -> str | None:
    if not cles:
        return None
    for cle in [cles] if isinstance(cles, str) else cles:
        valeur = ligne.get(cle)
        if valeur is not None and str(valeur).strip():
            return str(valeur).strip()
    return None


def ligne_vers_offre(ligne: dict, colonnes: dict, source: dict) -> Offre | None:
    """Convertit une ligne du flux en offre ; None si ce n'est pas une offre LEGO exploitable."""
    titre = _champ(ligne, colonnes.get("titre"))
    if not titre:
        return None
    marque = _champ(ligne, colonnes.get("marque"))
    if not est_lego(titre, marque):
        return None
    devise = _champ(ligne, colonnes.get("devise"))
    if devise and devise.upper() not in ("EUR", "€"):
        return None
    prix = lire_prix(_champ(ligne, colonnes.get("prix")))
    lien = _champ(ligne, colonnes.get("lien"))
    if prix is None or not lien:
        return None
    en_stock = lire_stock(_champ(ligne, colonnes.get("stock")))
    if en_stock is None:
        en_stock = bool(source.get("stock_si_absent", False))
    marchand = source.get("marchand") or _champ(ligne, colonnes.get("marchand")) or source.get("nom") or "?"
    return Offre(
        titre=titre,
        prix=prix,
        lien=lien,
        marchand=str(marchand),
        en_stock=en_stock,
        ean=normaliser_ean(_champ(ligne, colonnes.get("ean"))),
        marque=marque,
        image=_champ(ligne, colonnes.get("image")),
        source=str(source.get("nom", "")),
    )


def _telecharger(url: str) -> Path:
    fd, nom = tempfile.mkstemp(prefix="bonsplans-flux-")
    try:
        with os.fdopen(fd, "wb") as fichier, requests.get(
            url, stream=True, timeout=(15, 300), headers={"User-Agent": USER_AGENT}
        ) as reponse:
            reponse.raise_for_status()
            for bloc in reponse.iter_content(1 << 16):
                fichier.write(bloc)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(nom)
        raise
    return Path(nom)


@contextlib.contextmanager
def _ouvrir(source: dict, dossier: Path) -> Iterator[io.BufferedIOBase]:
    """Ouvre le flux (URL ou fichier local) et le décompresse si besoin (gzip, zip)."""
    url = str(source.get("url") or "")
    if not url:
        raise ValueError("pas d'« url » pour ce flux")
    temporaire = None
    try:
        if url.startswith(("http://", "https://")):
            temporaire = chemin = _telecharger(url)
        else:
            chemin = Path(url) if Path(url).is_absolute() else dossier / url
        with contextlib.ExitStack() as pile:
            brut = pile.enter_context(open(chemin, "rb"))
            debut = brut.read(4)
            brut.seek(0)
            if debut[:2] == b"\x1f\x8b":
                yield pile.enter_context(gzip.GzipFile(fileobj=brut))
            elif debut == b"PK\x03\x04":
                archive = pile.enter_context(zipfile.ZipFile(brut))
                noms = [n for n in archive.namelist() if not n.endswith("/")]
                if not noms:
                    raise ValueError("archive zip vide")
                yield pile.enter_context(archive.open(noms[0]))
            else:
                yield brut
    finally:
        if temporaire:
            with contextlib.suppress(OSError):
                os.remove(temporaire)


def _lignes_csv(binaire, source: dict) -> Iterator[dict]:
    encodage = source.get("encodage", "utf-8-sig")
    with io.TextIOWrapper(binaire, encoding=encodage, errors="replace", newline="") as texte:
        entete = texte.readline()
        if not entete:
            return
        separateur = source.get("separateur") or max(",;|\t", key=entete.count)
        lecteur = csv.DictReader(itertools.chain([entete], texte), delimiter=separateur)
        lecteur.fieldnames = [nom.strip() for nom in lecteur.fieldnames or []]
        yield from lecteur


def _nom_local(balise: str) -> str:
    return balise.rsplit("}", 1)[-1]


def _lignes_xml(binaire, source: dict) -> Iterator[dict]:
    element = source.get("element_produit", "product")
    for _, noeud in ET.iterparse(binaire, events=("end",)):
        if _nom_local(noeud.tag) != element:
            continue
        ligne = dict(noeud.attrib)
        for enfant in noeud:
            ligne[_nom_local(enfant.tag)] = (enfant.text or "").strip()
        yield ligne
        noeud.clear()


def lire_offres(source: dict, dossier: Path) -> Iterator[Offre]:
    """Renvoie les offres LEGO d'un flux décrit dans la configuration."""
    colonnes = _colonnes(source)
    format_flux = str(source.get("format") or "csv").lower()
    with _ouvrir(source, dossier) as binaire:
        if format_flux == "csv":
            lignes = _lignes_csv(binaire, source)
        elif format_flux == "xml":
            lignes = _lignes_xml(binaire, source)
        else:
            raise ValueError(f"format de flux inconnu : {format_flux}")
        for ligne in lignes:
            offre = ligne_vers_offre(ligne, colonnes, source)
            if offre:
                yield offre
