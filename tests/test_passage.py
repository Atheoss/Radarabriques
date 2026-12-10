"""Tests de bout en bout sur le flux d'exemple (sans réseau)."""

import os
import sqlite3
import tempfile
import unittest
from datetime import timedelta, timezone, datetime
from pathlib import Path

from bonsplans import brickset, journal
from bonsplans.config import charger_config
from bonsplans.passage import executer_passage

RACINE = Path(__file__).resolve().parent.parent
MAINTENANT = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


class FauxBot:
    def __init__(self):
        self.messages = []

    def envoyer(self, texte, image=None):
        self.messages.append(texte)
        return len(self.messages)


class TestPassage(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.config = charger_config(RACINE / "exemples" / "config.demo.yaml")
        self.config["base_de_donnees"] = str(Path(self.dossier.name) / "test.db")

    def tearDown(self):
        self.dossier.cleanup()

    def compter(self, table):
        conn = sqlite3.connect(self.config["base_de_donnees"])
        try:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            conn.close()

    def test_dry_run_affiche_sans_rien_enregistrer(self):
        sorties = []
        code = executer_passage(self.config, dry_run=True, maintenant=MAINTENANT, sortie=sorties.append)
        self.assertEqual(code, 0)
        # AT-AT (-27 %), Ferrari (-27 %) et Nuit étoilée (-29 %) ; pas Galaxy (-20 %) ni le château (rupture).
        self.assertEqual(len(sorties), 3)
        self.assertIn("21333", sorties[0])
        self.assertTrue(all("Lien affilié" in s for s in sorties))
        self.assertTrue(all("NON envoyée" in s for s in sorties))
        self.assertEqual(self.compter("releves"), 0)
        self.assertEqual(self.compter("publications"), 0)

    def test_publication_puis_pas_de_doublon(self):
        bot = FauxBot()
        self.assertEqual(executer_passage(self.config, maintenant=MAINTENANT, bot=bot), 0)
        self.assertEqual(len(bot.messages), 3)
        self.assertEqual(self.compter("publications"), 3)
        # 75313 chez 2 marchands, 10497, 42143, 10305 (en rupture mais suivi), 21333.
        self.assertEqual(self.compter("releves"), 6)

        # Une heure plus tard, mêmes prix : rien de nouveau à publier.
        executer_passage(self.config, maintenant=MAINTENANT + timedelta(hours=1), bot=bot)
        self.assertEqual(len(bot.messages), 3)

    def test_flux_en_panne_ne_bloque_pas_les_autres(self):
        self.config["flux"] = [{"nom": "Cassé", "url": "introuvable.csv"}] + self.config["flux"]
        bot = FauxBot()
        self.assertEqual(executer_passage(self.config, maintenant=MAINTENANT, bot=bot), 1)
        self.assertEqual(len(bot.messages), 3)

    def test_aucun_flux_lisible(self):
        self.config["flux"] = [{"nom": "Cassé", "url": "introuvable.csv"}]
        self.assertEqual(executer_passage(self.config, maintenant=MAINTENANT, bot=FauxBot()), 2)

    def test_aucun_flux_actif_n_est_pas_une_panne(self):
        self.config["flux"] = [{"nom": "Awin", "url": "introuvable.csv", "actif": False}]
        bot = FauxBot()
        with self.assertLogs("bonsplans", level="WARNING") as journal_:
            code = executer_passage(self.config, maintenant=MAINTENANT, bot=bot)
        self.assertEqual(code, 0)
        self.assertEqual(bot.messages, [])
        self.assertTrue(any("Aucun flux actif" in ligne for ligne in journal_.output))


class TestBrickset(unittest.TestCase):
    def test_convertir_set(self):
        donnees = {
            "number": "75313", "numberVariant": 1, "name": "AT-AT", "theme": "Star Wars", "year": 2021,
            "LEGOCom": {"US": {"retailPrice": 849.99}, "DE": {"retailPrice": 849.99}},
            "barcode": {"EAN": "5702016913668", "UPC": ""},
            "image": {"imageURL": "https://images.brickset.com/sets/images/75313-1.jpg"},
        }
        infos = brickset.convertir_set(donnees, "DE")
        self.assertEqual(infos["numero"], "75313")
        self.assertEqual(infos["prix_public"], 849.99)
        self.assertEqual(infos["ean"], "5702016913668")

    def test_sans_prix_pour_le_pays(self):
        infos = brickset.convertir_set({"number": "10497", "LEGOCom": {"US": {"retailPrice": 99.99}}}, "DE")
        self.assertIsNone(infos["prix_public"])


class TestConfig(unittest.TestCase):
    def test_variables_et_env(self):
        with tempfile.TemporaryDirectory() as dossier:
            dossier = Path(dossier)
            (dossier / ".env").write_text("BONSPLANS_TEST_TOKEN=987654:SecretDeTest\n", encoding="utf-8")
            (dossier / "config.yaml").write_text(
                "telegram:\n  token: ${BONSPLANS_TEST_TOKEN}\nbase_de_donnees: base.db\n", encoding="utf-8"
            )
            try:
                config = charger_config(dossier / "config.yaml")
            finally:
                os.environ.pop("BONSPLANS_TEST_TOKEN", None)
        self.assertEqual(config["telegram"]["token"], "987654:SecretDeTest")
        self.assertEqual(config["telegram"]["delai_entre_messages_s"], 2)  # valeur par défaut gardée
        self.assertEqual(Path(config["base_de_donnees"]), dossier / "base.db")
        self.assertNotIn("SecretDeTest", journal.masquer("token=987654:SecretDeTest"))


if __name__ == "__main__":
    unittest.main()
