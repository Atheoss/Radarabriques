"""Mise en forme des messages et envoi par l'API Bot de Telegram."""

from __future__ import annotations

import html
import logging
import time
from datetime import datetime

import requests

from . import journal
from .detection import BonPlan

log = logging.getLogger(__name__)

# Obligatoire sur chaque publication (voir CLAUDE.md).
MENTION_AFFILIATION = "Lien affilié : je touche une petite commission si tu achètes, sans surcoût pour toi."
LIMITE_LEGENDE_PHOTO = 1024


class ErreurTelegram(Exception):
    pass


def formater_prix(prix: float) -> str:
    """1299.99 -> « 1 299,99 € » (espaces insécables)."""
    texte = f"{prix:,.2f}".replace(",", " ").replace(".", ",")
    return f"{texte} €"


def formater_remise(remise: float) -> str:
    return f"−{round(remise * 100)} %"


def _texte(valeur: str) -> str:
    return html.escape(valeur, quote=False)


def construire_message(
    bon_plan: BonPlan, infos_set=None, maintenant: datetime | None = None, fenetre_jours: int = 30
) -> str:
    """Message au format HTML de Telegram. `infos_set` : ligne de la table sets (ou None)."""
    offre = bon_plan.offre
    nom = infos_set["nom"] if infos_set is not None and infos_set["nom"] else None
    if nom:
        theme = infos_set["theme"]
        titre = " ".join(p for p in ("LEGO", theme, offre.numero) if p) + f" – {nom}"
    else:
        titre = offre.titre

    lignes = [f"🧱 <b>{_texte(titre)}</b>", ""]
    lignes.append(f"💶 <b>{formater_prix(offre.prix)}</b> chez {_texte(offre.marchand)}")
    if bon_plan.prix_public and bon_plan.remise_prix_public and bon_plan.remise_prix_public > 0:
        lignes.append(
            f"🏷️ Prix public : {formater_prix(bon_plan.prix_public)} ({formater_remise(bon_plan.remise_prix_public)})"
        )
    if "plus_bas" in bon_plan.raisons and bon_plan.plus_bas_precedent:
        jours = min(int(bon_plan.jours_historique), fenetre_jours)
        lignes.append(
            f"📉 Plus bas prix relevé depuis {jours} jours (précédent : {formater_prix(bon_plan.plus_bas_precedent)})"
        )
    lignes += ["", f'👉 <a href="{html.escape(offre.lien, quote=True)}">Voir l’offre</a>', ""]

    mention = MENTION_AFFILIATION
    if maintenant:
        mention += f" Prix relevé le {maintenant.astimezone():%d/%m à %Hh%M}, il peut changer à tout moment."
    lignes.append(f"<i>{_texte(mention)}</i>")
    return "\n".join(lignes)


class Telegram:
    def __init__(self, token: str, chat_id: str, session=None, timeout: float = 30):
        if not token or not chat_id:
            raise ErreurTelegram("token ou chat_id manquant (TELEGRAM_TOKEN et TELEGRAM_CHAT_ID dans .env)")
        self.token = token
        self.chat_id = chat_id
        self.session = session or requests.Session()
        self.timeout = timeout

    def _appeler(self, methode: str, donnees: dict) -> dict:
        url = f"https://api.telegram.org/bot{self.token}/{methode}"
        for essai in range(3):
            try:
                reponse = self.session.post(url, json=donnees, timeout=self.timeout)
                contenu = reponse.json()
            except (requests.RequestException, ValueError) as e:
                # Le message d'erreur peut contenir l'URL, donc le token : on le masque.
                detail = journal.masquer(str(e).replace(self.token, "***"))
                raise ErreurTelegram(f"{methode} : {type(e).__name__} : {detail}") from None
            if contenu.get("ok"):
                return contenu["result"]
            attente = (contenu.get("parameters") or {}).get("retry_after")
            if reponse.status_code == 429 and attente and essai < 2:
                log.warning("Telegram demande d'attendre %s s", attente)
                time.sleep(min(float(attente), 60))
                continue
            raise ErreurTelegram(f"{methode} : {contenu.get('description') or reponse.status_code}")
        raise ErreurTelegram(f"{methode} : trop de tentatives")

    def envoyer(self, texte: str, image: str | None = None) -> int | None:
        """Publie le message (avec photo si possible) et renvoie l'identifiant du message."""
        if image and len(texte) <= LIMITE_LEGENDE_PHOTO:
            try:
                resultat = self._appeler(
                    "sendPhoto", {"chat_id": self.chat_id, "photo": image, "caption": texte, "parse_mode": "HTML"}
                )
                return resultat.get("message_id")
            except ErreurTelegram as e:
                log.warning("Envoi avec photo impossible (%s), envoi du texte seul", e)
        resultat = self._appeler(
            "sendMessage",
            {
                "chat_id": self.chat_id,
                "text": texte,
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
            },
        )
        return resultat.get("message_id")
