import unittest
from datetime import datetime, timezone

import requests

from bonsplans import journal
from bonsplans.detection import BonPlan
from bonsplans.flux import Offre
from bonsplans.telegram import ErreurTelegram, Telegram, construire_message, formater_prix

TOKEN = "123456789:AAFakeTokenPourLesTests_abcdef"


def bon_plan(titre="LEGO Star Wars 75313 AT-AT", lien="https://example.com/a?x=1&y=2", raisons=("prix_public",)):
    offre = Offre(titre=titre, prix=619.99, lien=lien, marchand="Boutique <A>", en_stock=True, numero="75313")
    return BonPlan(offre=offre, prix_public=849.99, remise_prix_public=1 - 619.99 / 849.99,
                   plus_bas_precedent=659.99, baisse_plus_bas=0.06, jours_historique=12.5, raisons=list(raisons))


class FausseReponse:
    def __init__(self, contenu, status_code=200):
        self.contenu = contenu
        self.status_code = status_code

    def json(self):
        return self.contenu


class FausseSession:
    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.appels = []

    def post(self, url, json=None, timeout=None):
        self.appels.append((url, json))
        reponse = self.reponses.pop(0)
        if isinstance(reponse, Exception):
            raise reponse
        return reponse


class TestMessage(unittest.TestCase):
    def test_formater_prix(self):
        self.assertEqual(formater_prix(1299.99), "1 299,99 €")
        self.assertEqual(formater_prix(79.9), "79,90 €")

    def test_message_contient_les_elements(self):
        texte = construire_message(bon_plan(), maintenant=datetime(2026, 12, 9, 12, tzinfo=timezone.utc))
        self.assertIn("Lien affilié", texte)
        self.assertIn("619,99", texte)
        self.assertIn("849,99", texte)
        self.assertIn("−27 %", texte)
        self.assertIn("Boutique &lt;A&gt;", texte)  # HTML échappé
        self.assertIn('href="https://example.com/a?x=1&amp;y=2"', texte)
        self.assertIn("Prix relevé le", texte)

    def test_message_avec_infos_brickset(self):
        infos = {"nom": "AT-AT", "theme": "Star Wars", "image": None}
        texte = construire_message(bon_plan(raisons=("plus_bas",)), infos)
        self.assertIn("<b>LEGO Star Wars 75313 – AT-AT</b>", texte)
        self.assertIn("Plus bas prix relevé depuis 12 jours", texte)


class TestEnvoi(unittest.TestCase):
    def test_photo_puis_repli_sur_texte(self):
        session = FausseSession([
            FausseReponse({"ok": False, "description": "Bad Request: wrong file"}, 400),
            FausseReponse({"ok": True, "result": {"message_id": 42}}),
        ])
        bot = Telegram(TOKEN, "@chaine", session=session)
        self.assertEqual(bot.envoyer("texte", image="https://example.com/i.jpg"), 42)
        self.assertTrue(session.appels[0][0].endswith("/sendPhoto"))
        self.assertTrue(session.appels[1][0].endswith("/sendMessage"))
        self.assertEqual(session.appels[1][1]["parse_mode"], "HTML")

    def test_erreur_reseau_sans_token(self):
        erreur = requests.ConnectionError(f"Max retries exceeded with url: /bot{TOKEN}/sendMessage")
        bot = Telegram(TOKEN, "@chaine", session=FausseSession([erreur]))
        with self.assertRaises(ErreurTelegram) as contexte:
            bot.envoyer("texte")
        self.assertNotIn(TOKEN, str(contexte.exception))

    def test_configuration_manquante(self):
        with self.assertRaises(ErreurTelegram):
            Telegram("", "@chaine")


class TestMasquage(unittest.TestCase):
    def test_motifs(self):
        self.assertNotIn(TOKEN, journal.masquer(f"https://api.telegram.org/bot{TOKEN}/sendMessage"))
        url = "https://productdata.awin.com/datafeed/download/apikey/abc123def456/language/fr/"
        self.assertNotIn("abc123def456", journal.masquer(url))

    def test_secret_declare(self):
        journal.ajouter_secret("valeur-tres-secrete")
        self.assertEqual(journal.masquer("x valeur-tres-secrete y"), "x *** y")


if __name__ == "__main__":
    unittest.main()
