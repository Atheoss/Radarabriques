"""Point d'entrée : python -m bonsplans [passage|catalogue|test-telegram] [--dry-run]."""

from __future__ import annotations

import argparse
import contextlib
import logging
import sys
from datetime import date

from . import journal, passage
from .config import ErreurConfig, charger_config

log = logging.getLogger("bonsplans")


def main(argv: list[str] | None = None) -> int:
    # Les emojis des messages doivent s'afficher même si la sortie est redirigée vers un fichier.
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="python -m bonsplans",
        description="Bons plans LEGO : collecte des prix, détection des baisses et publication Telegram.",
    )
    parser.add_argument(
        "commande", nargs="?", default="passage", choices=["passage", "catalogue", "test-telegram"],
        help="passage (défaut) : collecte + détection + publication ; catalogue : import Brickset ;"
             " test-telegram : envoie un message de test",
    )
    parser.add_argument("--config", default="config.yaml", help="fichier de configuration (défaut : config.yaml)")
    parser.add_argument("--dry-run", action="store_true", help="affiche les publications sans rien envoyer ni enregistrer")
    parser.add_argument("--annees", nargs="+", type=int, help="(catalogue) années à importer, ex. 2025 2026")
    parser.add_argument("-v", "--verbeux", action="store_true", help="journaux détaillés")
    args = parser.parse_args(argv)

    journal.configurer(args.verbeux)
    try:
        config = charger_config(args.config)
        if args.commande == "catalogue":
            annee = date.today().year
            return passage.importer_catalogue(config, args.annees or [annee - 2, annee - 1, annee])
        if args.commande == "test-telegram":
            return passage.tester_telegram(config)
        return passage.executer_passage(config, dry_run=args.dry_run)
    except (ErreurConfig, ValueError) as e:
        log.error("Configuration : %s", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
