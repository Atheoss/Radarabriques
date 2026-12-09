"""Chargement de config.yaml ; les secrets viennent de l'environnement ou de .env."""

from __future__ import annotations

import copy
import os
import re
from pathlib import Path

import yaml

from . import journal

DEFAUTS: dict = {
    "base_de_donnees": "donnees/bonsplans.db",
    "telegram": {"token": "", "chat_id": "", "delai_entre_messages_s": 2},
    "brickset": {
        "cle_api": "",
        "pays_prix_public": "DE",
        "rafraichir_apres_jours": 30,
        "max_sets_par_passage": 100,
        "taille_lot": 50,
    },
    "prix_publics_manuels": {},
    "sets_suivis": [],
    "prix_minimum": 15,
    "detection": {},  # valeurs par défaut : detection.Regles
    "flux": [],
}

_VARIABLE = re.compile(r"\$\{(\w+)\}")


class ErreurConfig(Exception):
    pass


def charger_env(chemin: Path) -> None:
    """Lit un fichier .env (NOM=valeur) sans écraser les variables déjà définies."""
    if not chemin.is_file():
        return
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        nom, valeur = ligne.split("=", 1)
        nom = nom.strip().removeprefix("export ").strip()
        valeur = valeur.strip().strip('"').strip("'")
        os.environ.setdefault(nom, valeur)


def _remplacer_variables(valeur):
    if isinstance(valeur, str):
        def remplacer(m: re.Match) -> str:
            contenu = os.environ.get(m.group(1), "")
            journal.ajouter_secret(contenu)
            return contenu

        return _VARIABLE.sub(remplacer, valeur)
    if isinstance(valeur, dict):
        return {cle: _remplacer_variables(v) for cle, v in valeur.items()}
    if isinstance(valeur, list):
        return [_remplacer_variables(v) for v in valeur]
    return valeur


def _fusionner(base: dict, ajout: dict) -> dict:
    resultat = copy.deepcopy(base)
    for cle, valeur in (ajout or {}).items():
        if isinstance(valeur, dict) and isinstance(resultat.get(cle), dict):
            resultat[cle] = _fusionner(resultat[cle], valeur)
        elif valeur is not None:
            resultat[cle] = valeur
    return resultat


def chemin_depuis(valeur: str, dossier: Path) -> str:
    """Rend un chemin relatif au dossier de la configuration (URL et :memory: inchangées)."""
    if valeur == ":memory:" or re.match(r"^https?://", valeur):
        return valeur
    chemin = Path(valeur)
    return str(chemin if chemin.is_absolute() else dossier / chemin)


def charger_config(chemin: str | Path) -> dict:
    chemin = Path(chemin).resolve()
    if not chemin.is_file():
        raise ErreurConfig(
            f"configuration introuvable : {chemin} (copie config.example.yaml en config.yaml)"
        )
    charger_env(chemin.parent / ".env")
    charger_env(Path.cwd() / ".env")
    try:
        brut = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ErreurConfig(f"{chemin.name} invalide : {e}") from e
    if not isinstance(brut, dict):
        raise ErreurConfig(f"{chemin.name} doit contenir un dictionnaire de paramètres")

    config = _remplacer_variables(_fusionner(DEFAUTS, brut))
    config["dossier"] = chemin.parent
    config["base_de_donnees"] = chemin_depuis(str(config["base_de_donnees"]), chemin.parent)
    if not isinstance(config["flux"], list):
        raise ErreurConfig("« flux » doit être une liste")
    try:
        config["prix_publics_manuels"] = {
            str(numero): float(prix) for numero, prix in (config["prix_publics_manuels"] or {}).items()
        }
        config["prix_minimum"] = float(config["prix_minimum"])
    except (TypeError, ValueError) as e:
        raise ErreurConfig(f"prix invalide dans la configuration : {e}") from e
    config["sets_suivis"] = [str(numero) for numero in config["sets_suivis"] or []]
    return config
