"""Journaux simples sur la sortie standard, avec masquage des secrets.

Les URL des flux et de l'API Telegram contiennent des clés : tout ce qui est
journalisé passe par masquer() pour qu'aucune clé ne finisse dans un fichier de log.
"""

from __future__ import annotations

import logging
import re
import sys

_SECRETS: set[str] = set()

# Masqués même s'ils n'ont pas été déclarés : token Telegram, clé dans une URL de flux.
_MOTIFS = [
    (re.compile(r"bot\d+:[A-Za-z0-9_-]+"), "bot***"),
    (re.compile(r"(api_?key[/=])[^/&\s]+", re.IGNORECASE), r"\1***"),
]


def ajouter_secret(valeur: str | None) -> None:
    """Déclare une valeur à masquer dans tous les journaux."""
    if valeur and len(valeur) >= 6:
        _SECRETS.add(valeur)


def masquer(texte: str) -> str:
    for secret in sorted(_SECRETS, key=len, reverse=True):
        texte = texte.replace(secret, "***")
    for motif, remplacement in _MOTIFS:
        texte = motif.sub(remplacement, texte)
    return texte


class FormatteurMasque(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return masquer(super().format(record))


def configurer(verbeux: bool = False) -> None:
    gestionnaire = logging.StreamHandler(sys.stdout)
    gestionnaire.setFormatter(FormatteurMasque("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    racine = logging.getLogger()
    racine.handlers[:] = [gestionnaire]
    racine.setLevel(logging.DEBUG if verbeux else logging.INFO)
    # urllib3 journalise les URL complètes en DEBUG : on le garde discret.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
