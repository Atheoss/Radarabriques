"""Identification d'un set LEGO à partir du titre d'une offre ou de son EAN."""

from __future__ import annotations

import re
from collections.abc import Collection

# Nombre de 4 à 6 chiffres isolé (les EAN, plus longs, sont exclus).
_NOMBRE = re.compile(r"(?<!\d)\d{4,6}(?!\d)")

# Ce qui suit un nombre qui n'est pas un numéro de set : décimales d'un prix, quantité, dimension...
_SUFFIXE_EXCLU = re.compile(
    r"^\s*(?:[.,]\d|pi[eè]ces?\b|pcs?\b|[ée]l[ée]ments?\b|briques?\b|€|eur\b|ans\b|cm\b|mm\b|k?g\b)",
    re.IGNORECASE,
)

# Accessoires « pour LEGO » qui ne sont pas des sets (éclairages, vitrines, briques compatibles...).
_ACCESSOIRE = re.compile(
    r"\b(?:compatibles?|pour|type|style|fa[çc]on)\s+(?:avec\s+)?(?:les?\s+)?(?:briques?\s+)?lego"
    r"|\b(?:kit|set)\s+(?:d['’]\s*)?(?:[ée]clairage|lumi[èe]re|led)"
    r"|\bled\b|\bvitrine\b|\bpr[ée]sentoir\b|\bdisplay\b|\blight\s+kit\b",
    re.IGNORECASE,
)

_LEGO = re.compile(r"\blego\b", re.IGNORECASE)


def est_lego(titre: str, marque: str | None = None) -> bool:
    """Vrai si l'offre est un produit LEGO (et non un accessoire « compatible LEGO »)."""
    if _ACCESSOIRE.search(titre):
        return False
    if marque:
        # Mot entier : « ELEGOO » (électronique) n'est pas du LEGO.
        return _LEGO.search(marque) is not None
    return _LEGO.search(titre) is not None


def extraire_numero(titre: str, connus: Collection[str] = ()) -> str | None:
    """Trouve le numéro de set dans un titre, ex. « LEGO Star Wars 75313 AT-AT » -> « 75313 ».

    Un numéro déjà connu (catalogue Brickset, sets suivis) est prioritaire. Sinon on
    préfère 5 chiffres (presque tous les sets récents), puis 6, puis 4 hors années.
    """
    candidats = []
    for m in _NOMBRE.finditer(titre):
        if re.search(r"\d[.,]$", titre[: m.start()]):  # partie décimale d'un nombre
            continue
        if _SUFFIXE_EXCLU.match(titre[m.end():]):
            continue
        candidats.append(m.group())

    for candidat in candidats:
        if candidat in connus:
            return candidat
    for longueur in (5, 6, 4):
        for candidat in candidats:
            if len(candidat) != longueur:
                continue
            if longueur == 4 and 1950 <= int(candidat) <= 2039:  # probablement une année
                continue
            return candidat
    return None


def normaliser_ean(ean: str | None) -> str | None:
    """Garde les chiffres et retire les zéros de tête (EAN-13 et GTIN-14 deviennent comparables)."""
    if not ean:
        return None
    return re.sub(r"\D", "", ean).lstrip("0") or None
