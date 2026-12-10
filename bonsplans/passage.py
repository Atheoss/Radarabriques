"""Un passage complet : collecte → identification → prix publics → détection → publication."""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import requests

from . import brickset, db, detection, flux, telegram
from .sets import extraire_numero

log = logging.getLogger(__name__)


def maintenant_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def collecter(config: dict, maintenant: datetime | None = None) -> tuple[list[flux.Offre], int, int]:
    """Lit tous les flux actifs. Un flux en échec est journalisé et n'arrête pas les autres."""
    offres: list[flux.Offre] = []
    reussis = echecs = 0
    for source in config["flux"]:
        if not source.get("actif", True):
            continue
        nom = source.get("nom") or source.get("url") or "?"
        debut = time.monotonic()
        try:
            lues = list(flux.lire_offres(source, config["dossier"], maintenant))
        except Exception as e:  # noqa: BLE001 — un flux cassé ne doit jamais bloquer les autres
            echecs += 1
            log.error("Flux « %s » en échec : %s: %s", nom, type(e).__name__, e)
            continue
        reussis += 1
        offres.extend(lues)
        log.info("Flux « %s » : %d offres LEGO (%.1f s)", nom, len(lues), time.monotonic() - debut)
    return offres, reussis, echecs


def identifier(conn: sqlite3.Connection, offres: list[flux.Offre], config: dict) -> list[flux.Offre]:
    """Associe chaque offre à un numéro de set (EAN d'abord, puis titre) et applique les filtres."""
    suivis = set(config["sets_suivis"])
    connus = db.numeros_connus(conn) | suivis | set(config["prix_publics_manuels"])
    retenues = []
    for offre in offres:
        offre.numero = db.numero_par_ean(conn, offre.ean) or extraire_numero(offre.titre, connus)
        if not offre.numero:
            log.debug("Numéro de set introuvable : %s", offre.titre)
            continue
        if suivis and offre.numero not in suivis:
            continue
        if offre.prix < config["prix_minimum"]:
            continue
        retenues.append(offre)
    return retenues


def maj_brickset(conn: sqlite3.Connection, config: dict, numeros: set[str], maintenant: datetime) -> None:
    """Complète le catalogue (nom, thème, prix public) des sets vus dans les flux."""
    conf = config["brickset"]
    if not conf["cle_api"]:
        log.info("Pas de clé Brickset : seuls les prix publics saisis à la main sont utilisés")
        return
    avant = (maintenant - timedelta(days=float(conf["rafraichir_apres_jours"]))).isoformat()
    a_chercher = db.sets_a_rafraichir(conn, numeros, avant)[: int(conf["max_sets_par_passage"])]
    horodatage = maintenant.isoformat()
    taille = max(1, int(conf["taille_lot"]))
    trouves_total = inconnus_total = 0
    for i in range(0, len(a_chercher), taille):
        lot = a_chercher[i : i + taille]
        try:
            trouves = brickset.chercher_sets(conf["cle_api"], lot, conf["pays_prix_public"])
        except (brickset.ErreurBrickset, requests.RequestException) as e:
            log.error("Brickset indisponible : %s", e)
            break
        for infos in trouves:
            db.maj_set(conn, infos, horodatage)
        inconnus = set(lot) - {infos["numero"] for infos in trouves}
        for numero in inconnus:
            db.marquer_inconnu(conn, numero, horodatage)
        trouves_total += len(trouves)
        inconnus_total += len(inconnus)
    # Le catalogue est gardé même en --dry-run : ce sont des données de référence, pas des relevés.
    conn.commit()
    if a_chercher:
        log.info("Brickset : %d set(s) mis à jour, %d numéro(s) inconnu(s)", trouves_total, inconnus_total)


def prix_publics(conn: sqlite3.Connection, numeros: set[str], manuels: dict[str, float]) -> dict[str, float]:
    resultat = {}
    for numero in numeros:
        if numero in manuels:
            resultat[numero] = manuels[numero]
            continue
        infos = db.infos_set(conn, numero)
        if infos is not None and infos["prix_public"]:
            resultat[numero] = infos["prix_public"]
    return resultat


def publier(
    conn: sqlite3.Connection,
    config: dict,
    bons_plans: list[detection.BonPlan],
    regles: detection.Regles,
    maintenant: datetime,
    dry_run: bool,
    sortie: Callable[[str], None],
    bot=None,
) -> int:
    """Publie les bons plans (ou les affiche en --dry-run). Renvoie le nombre de publications."""
    if not bons_plans:
        return 0
    if not dry_run and bot is None:
        try:
            bot = telegram.Telegram(config["telegram"]["token"], config["telegram"]["chat_id"])
        except telegram.ErreurTelegram as e:
            log.error("Publication impossible : %s", e)
            return 0

    publies = 0
    for i, bon_plan in enumerate(bons_plans):
        offre = bon_plan.offre
        infos = db.infos_set(conn, offre.numero)
        texte = telegram.construire_message(bon_plan, infos, maintenant, regles.fenetre_plus_bas_jours)
        image = (infos["image"] if infos is not None else None) or offre.image
        if dry_run:
            sortie(f"──── Publication {i + 1}/{len(bons_plans)} (NON envoyée : --dry-run) ────\n{texte}\n")
            continue
        if publies:
            time.sleep(float(config["telegram"]["delai_entre_messages_s"]))
        try:
            message_id = bot.envoyer(texte, image)
        except telegram.ErreurTelegram as e:
            log.error("Envoi du set %s impossible : %s", offre.numero, e)
            continue
        db.enregistrer_publication(conn, offre, maintenant.isoformat(), message_id)
        conn.commit()
        publies += 1
        log.info("Publié : set %s à %.2f € chez %s", offre.numero, offre.prix, offre.marchand)
    return publies


def executer_passage(
    config: dict,
    dry_run: bool = False,
    maintenant: datetime | None = None,
    sortie: Callable[[str], None] = print,
    bot=None,
) -> int:
    """Renvoie 0 si tout s'est bien passé, 1 si un flux a échoué, 2 si aucun flux n'a pu être lu."""
    maintenant = maintenant or maintenant_utc()
    regles = detection.Regles.depuis_config(config["detection"])
    conn = db.ouvrir(config["base_de_donnees"])
    try:
        offres, reussis, echecs = collecter(config, maintenant)
        if not any(source.get("actif", True) for source in config["flux"]):
            # Normal tant qu'aucun marchand n'a accepté : pas une panne.
            log.warning("Aucun flux actif : rien à relever pour l'instant")
        elif reussis == 0:
            log.error("Aucun flux n'a pu être lu")
            return 2

        offres = identifier(conn, offres, config)
        maj_brickset(conn, config, {o.numero for o in offres}, maintenant)
        if config["brickset"]["cle_api"]:
            gardes = set(config["prix_publics_manuels"]) | set(config["sets_suivis"])
            offres = [o for o in offres if o.numero in gardes or not db.est_inconnu(conn, o.numero)]

        publics = prix_publics(conn, {o.numero for o in offres}, config["prix_publics_manuels"])
        # Détection AVANT d'enregistrer les relevés : on compare au passé, pas au passage en cours.
        bons_plans = detection.selectionner(conn, offres, publics, regles, maintenant)
        horodatage = maintenant.isoformat()
        for offre in offres:
            db.enregistrer_releve(conn, offre, horodatage)
        log.info(
            "%d offre(s) sur %d set(s), %d avec prix public, %d bon(s) plan(s) retenu(s)",
            len(offres), len({o.numero for o in offres}), len(publics), len(bons_plans),
        )

        publier(conn, config, bons_plans, regles, maintenant, dry_run, sortie, bot)
        if dry_run:
            conn.rollback()
            log.info("Mode --dry-run : rien n'a été envoyé ni enregistré (hors cache Brickset)")
        else:
            conn.commit()
        return 1 if echecs else 0
    finally:
        conn.close()


def importer_catalogue(config: dict, annees: list[int], maintenant: datetime | None = None) -> int:
    """Pré-remplit le catalogue Brickset (noms, EAN, prix publics) pour les années données."""
    conf = config["brickset"]
    if not conf["cle_api"]:
        log.error("Clé Brickset manquante (BRICKSET_API_KEY dans .env)")
        return 1
    horodatage = (maintenant or maintenant_utc()).isoformat()
    conn = db.ouvrir(config["base_de_donnees"])
    try:
        for annee in annees:
            try:
                sets_annee = brickset.catalogue_annee(conf["cle_api"], annee, conf["pays_prix_public"])
            except (brickset.ErreurBrickset, requests.RequestException) as e:
                log.error("Brickset, année %d : %s", annee, e)
                return 1
            for infos in sets_annee:
                db.maj_set(conn, infos, horodatage)
            conn.commit()
            avec_prix = sum(1 for infos in sets_annee if infos["prix_public"])
            log.info("Brickset %d : %d sets importés, dont %d avec prix public", annee, len(sets_annee), avec_prix)
        return 0
    finally:
        conn.close()


def tester_telegram(config: dict) -> int:
    try:
        bot = telegram.Telegram(config["telegram"]["token"], config["telegram"]["chat_id"])
        bot.envoyer("✅ Test du bot : la connexion à la chaîne fonctionne. Tu peux supprimer ce message.")
    except telegram.ErreurTelegram as e:
        log.error("Test Telegram en échec : %s", e)
        return 1
    log.info("Message de test envoyé")
    return 0
