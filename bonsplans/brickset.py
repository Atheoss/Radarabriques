"""Client minimal de l'API Brickset v3 (catalogue des sets et prix publics LEGO.com).

Documentation : https://brickset.com/article/52664/api-version-3-documentation
L'API a un quota d'appels par jour : les résultats sont gardés en base (table sets)
et ne sont redemandés qu'après `rafraichir_apres_jours`.
"""

from __future__ import annotations

import json

import requests

from . import USER_AGENT
from .sets import normaliser_ean

URL_GET_SETS = "https://brickset.com/api/v3.asmx/getSets"
TAILLE_PAGE_MAX = 500


class ErreurBrickset(Exception):
    pass


def appeler_get_sets(cle_api: str, params: dict, session=None, timeout: float = 30) -> list[dict]:
    reponse = (session or requests).post(
        URL_GET_SETS,
        data={"apiKey": cle_api, "userHash": "", "params": json.dumps(params)},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    reponse.raise_for_status()
    try:
        contenu = reponse.json()
    except ValueError as e:
        raise ErreurBrickset("réponse illisible (pas du JSON)") from e
    if contenu.get("status") != "success":
        raise ErreurBrickset(contenu.get("message") or "réponse en erreur")
    return contenu.get("sets") or []


def convertir_set(donnees: dict, pays: str = "DE") -> dict:
    """Extrait d'un set Brickset les champs utiles à la base."""
    prix = ((donnees.get("LEGOCom") or {}).get(pays) or {}).get("retailPrice")
    return {
        "numero": str(donnees.get("number") or "").strip(),
        "nom": donnees.get("name"),
        "theme": donnees.get("theme"),
        "annee": donnees.get("year"),
        "prix_public": float(prix) if prix else None,
        "ean": normaliser_ean((donnees.get("barcode") or {}).get("EAN")),
        "image": (donnees.get("image") or {}).get("imageURL"),
    }


def _variante_principale(donnees: dict) -> bool:
    return donnees.get("numberVariant", 1) == 1


def chercher_sets(cle_api: str, numeros: list[str], pays: str = "DE", session=None) -> list[dict]:
    """Un seul appel pour plusieurs sets (setNumber accepte une liste séparée par des virgules)."""
    if not numeros:
        return []
    params = {"setNumber": ",".join(f"{numero}-1" for numero in numeros), "pageSize": TAILLE_PAGE_MAX}
    sets_trouves = appeler_get_sets(cle_api, params, session)
    return [convertir_set(s, pays) for s in sets_trouves if _variante_principale(s) and s.get("number")]


def catalogue_annee(cle_api: str, annee: int, pays: str = "DE", session=None, pages_max: int = 20) -> list[dict]:
    """Tous les sets d'une année (quelques appels, par pages de 500)."""
    resultats: list[dict] = []
    for page in range(1, pages_max + 1):
        params = {"year": str(annee), "pageSize": TAILLE_PAGE_MAX, "pageNumber": page}
        sets_page = appeler_get_sets(cle_api, params, session)
        resultats.extend(convertir_set(s, pays) for s in sets_page if _variante_principale(s) and s.get("number"))
        if len(sets_page) < TAILLE_PAGE_MAX:
            break
    return resultats
