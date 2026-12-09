"""Règles de détection des bons plans (seuils réglables dans config.yaml, section detection)."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, fields
from datetime import datetime, timedelta

from . import db
from .flux import Offre

log = logging.getLogger(__name__)

_TOLERANCE = 1e-9  # évite qu'un arrondi flottant fasse rater un seuil pile


@dataclass
class Regles:
    remise_min_prix_public: float = 0.25
    baisse_min_plus_bas: float = 0.05
    fenetre_plus_bas_jours: int = 30
    historique_min_jours: float = 7.0
    delai_republication_heures: float = 72.0
    nouvelle_baisse_min: float = 0.03
    max_publications_par_passage: int = 5
    remise_max_plausible: float = 0.70

    @classmethod
    def depuis_config(cls, valeurs: dict | None) -> Regles:
        valeurs = valeurs or {}
        defauts = {champ.name: champ.default for champ in fields(cls)}
        inconnus = sorted(set(valeurs) - set(defauts))
        if inconnus:
            raise ValueError(f"paramètre(s) de détection inconnu(s) : {', '.join(inconnus)}")
        try:
            return cls(**{nom: type(defauts[nom])(valeur) for nom, valeur in valeurs.items()})
        except (TypeError, ValueError) as e:
            raise ValueError(f"valeur de détection invalide : {e}") from e


@dataclass
class BonPlan:
    offre: Offre
    prix_public: float | None
    remise_prix_public: float | None
    plus_bas_precedent: float | None
    baisse_plus_bas: float | None
    jours_historique: float
    raisons: list[str]

    @property
    def score(self) -> float:
        return max(self.remise_prix_public or 0.0, self.baisse_plus_bas or 0.0)


def evaluer(
    conn: sqlite3.Connection, offre: Offre, prix_public: float | None, regles: Regles, maintenant: datetime
) -> BonPlan | None:
    """Applique les règles à une offre. À appeler AVANT d'enregistrer les relevés du passage."""
    if not offre.en_stock:
        return None

    remise = 1 - offre.prix / prix_public if prix_public else None
    if remise is not None and remise > regles.remise_max_plausible:
        log.warning(
            "Set %s à %.2f € chez %s : remise de %.0f %% invraisemblable (erreur de prix ou mauvais set ?), ignoré",
            offre.numero, offre.prix, offre.marchand, remise * 100,
        )
        return None

    depuis = (maintenant - timedelta(days=regles.fenetre_plus_bas_jours)).isoformat()
    plus_bas = db.plus_bas_prix(conn, offre.numero, depuis)
    premier = db.premier_releve(conn, offre.numero)
    jours = (maintenant - datetime.fromisoformat(premier)).total_seconds() / 86400 if premier else 0.0
    baisse = 1 - offre.prix / plus_bas if plus_bas else None

    raisons = []
    if remise is not None and remise + _TOLERANCE >= regles.remise_min_prix_public:
        raisons.append("prix_public")
    if (
        jours + _TOLERANCE >= regles.historique_min_jours
        and baisse is not None
        and baisse + _TOLERANCE >= regles.baisse_min_plus_bas
    ):
        raisons.append("plus_bas")
    if not raisons:
        return None

    derniere = db.derniere_publication(conn, offre.numero)
    if derniere:
        ecart = maintenant - datetime.fromisoformat(derniere["publie_le"])
        seuil = derniere["prix"] * (1 - regles.nouvelle_baisse_min)
        if ecart < timedelta(hours=regles.delai_republication_heures) and offre.prix > seuil + _TOLERANCE:
            log.debug("Set %s déjà publié il y a %s à %.2f €, pas de nouvelle baisse suffisante",
                      offre.numero, ecart, derniere["prix"])
            return None

    return BonPlan(
        offre=offre,
        prix_public=prix_public,
        remise_prix_public=remise,
        plus_bas_precedent=plus_bas,
        baisse_plus_bas=baisse,
        jours_historique=jours,
        raisons=raisons,
    )


def selectionner(
    conn: sqlite3.Connection,
    offres: list[Offre],
    prix_publics: dict[str, float],
    regles: Regles,
    maintenant: datetime,
) -> list[BonPlan]:
    """Garde la meilleure offre en stock par set, applique les règles, trie par remise."""
    meilleures: dict[str, Offre] = {}
    for offre in offres:
        if not offre.en_stock or not offre.numero:
            continue
        actuelle = meilleures.get(offre.numero)
        if actuelle is None or offre.prix < actuelle.prix:
            meilleures[offre.numero] = offre

    bons_plans = []
    for offre in meilleures.values():
        bon_plan = evaluer(conn, offre, prix_publics.get(offre.numero), regles, maintenant)
        if bon_plan:
            bons_plans.append(bon_plan)
    bons_plans.sort(key=lambda bp: bp.score, reverse=True)

    maximum = regles.max_publications_par_passage
    if len(bons_plans) > maximum:
        log.info("%d bons plans détectés : seuls les %d meilleurs sont retenus", len(bons_plans), maximum)
    return bons_plans[:maximum]
