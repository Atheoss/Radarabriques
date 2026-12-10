import csv
import gzip
import io
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from bonsplans.flux import devise_du_prix, lire_offres, lire_prix, lire_stock, promo_en_cours

RACINE = Path(__file__).resolve().parent.parent
EXEMPLE = RACINE / "exemples" / "flux_exemple.csv"
MAINTENANT = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
EN_COURS = "2026-12-09T08:46+0000/2026-12-16T08:46+0000"
TERMINEE = "2026-11-01T00:00+0000/2026-11-08T00:00+0000"


class TestLirePrix(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(lire_prix("89.99"), 89.99)
        self.assertEqual(lire_prix("89,99 €"), 89.99)
        self.assertEqual(lire_prix("1 299,99"), 1299.99)
        self.assertEqual(lire_prix("1.299,99"), 1299.99)
        self.assertEqual(lire_prix("1,299.99"), 1299.99)
        self.assertEqual(lire_prix("EUR89.99"), 89.99)

    def test_invalides(self):
        self.assertIsNone(lire_prix(None))
        self.assertIsNone(lire_prix(""))
        self.assertIsNone(lire_prix("gratuit"))
        self.assertIsNone(lire_prix("0"))


class TestLireStock(unittest.TestCase):
    def test_valeurs(self):
        for valeur in ("1", "yes", "true", "in stock", "En stock - expédié sous 24 h", "12"):
            self.assertTrue(lire_stock(valeur), valeur)
        for valeur in ("0", "no", "false", "out of stock", "Rupture de stock", "indisponible"):
            self.assertFalse(lire_stock(valeur), valeur)
        self.assertIsNone(lire_stock(""))
        self.assertIsNone(lire_stock("peut-être"))

    def test_valeurs_google(self):
        self.assertTrue(lire_stock("in_stock"))
        for valeur in ("out_of_stock", "preorder", "backorder"):
            self.assertFalse(lire_stock(valeur), valeur)


class TestDeviseEtPromo(unittest.TestCase):
    def test_devise_du_prix(self):
        self.assertEqual(devise_du_prix("36.99 EUR"), "EUR")
        self.assertEqual(devise_du_prix("EUR89.99"), "EUR")
        self.assertEqual(devise_du_prix("19.99 USD"), "USD")
        self.assertIsNone(devise_du_prix("89,99 €"))
        self.assertIsNone(devise_du_prix(None))

    def test_promo_en_cours(self):
        self.assertTrue(promo_en_cours(EN_COURS, MAINTENANT))
        self.assertFalse(promo_en_cours(TERMINEE, MAINTENANT))
        self.assertTrue(promo_en_cours("", MAINTENANT))  # pas de période : promo en cours
        self.assertTrue(promo_en_cours("2026-12-01/2026-12-31", MAINTENANT))
        self.assertFalse(promo_en_cours("bientôt", MAINTENANT))  # illisible : ignorée


class TestLireOffres(unittest.TestCase):
    def test_flux_exemple_awin(self):
        offres = list(lire_offres({"nom": "Exemple", "url": str(EXEMPLE), "colonnes": "awin"}, RACINE))
        titres = [o.titre for o in offres]
        # Le kit LED, la peluche et l'offre en dollars sont écartés.
        self.assertEqual(len(offres), 6, titres)
        self.assertFalse(any("Kit" in t or "Peluche" in t for t in titres))
        self.assertFalse(any(o.marchand == "US Shop" for o in offres))

        nuit_etoilee = next(o for o in offres if "21333" in o.titre)
        self.assertEqual(nuit_etoilee.prix, 119.99)
        self.assertTrue(nuit_etoilee.en_stock)
        chateau = next(o for o in offres if "10305" in o.titre)
        self.assertFalse(chateau.en_stock)

    def test_flux_gzip_et_point_virgule(self):
        contenu = (
            "aw_deep_link;product_name;merchant_name;search_price;in_stock;brand_name\n"
            "https://example.com/a;LEGO Icons 10497;Boutique;79,99;1;LEGO\n"
        )
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "flux.csv.gz"
            chemin.write_bytes(gzip.compress(contenu.encode("utf-8")))
            offres = list(lire_offres({"url": str(chemin), "colonnes": "awin"}, Path(dossier)))
        self.assertEqual(len(offres), 1)
        self.assertEqual(offres[0].prix, 79.99)
        self.assertEqual(offres[0].marchand, "Boutique")

    def test_flux_google(self):
        entete = ["advertiser_name", "title", "aw_deep_link", "image_link", "gtin", "brand",
                  "availability", "price", "sale_price", "sale_price_effective_date"]
        lignes = [
            ["Joybuy FR", "LEGO Disney 43266 La Robe de Cendrillon", "https://aw/1", "https://img/1",
             "5702017814551", "LEGO", "in_stock", "39.29 EUR", "36.99 EUR", EN_COURS],
            ["Joybuy FR", "LEGO Star Wars 75313 AT-AT", "https://aw/2", "", "", "LEGO",
             "in_stock", "849.99 EUR", "599.99 EUR", TERMINEE],
            ["Joybuy FR", "LEGO Icons 10497 Galaxy Explorer", "https://aw/3", "", "", "LEGO",
             "out_of_stock", "99.99 EUR", "", ""],
            ["Joybuy FR", "LEGO City 60479 Fourgon", "https://aw/4", "", "", "LEGO",
             "in_stock", "19.99 USD", "", ""],
            ["Joybuy FR", "ELEGOO Kit 12345", "https://aw/5", "", "", "ELEGOO",
             "in_stock", "29.99 EUR", "", ""],
        ]
        texte = io.StringIO()
        ecrivain = csv.writer(texte)
        ecrivain.writerow(entete)
        ecrivain.writerows(lignes)
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "google.csv.gz"
            chemin.write_bytes(gzip.compress(texte.getvalue().encode("utf-8")))
            source = {"nom": "Joybuy", "url": str(chemin), "colonnes": "google"}
            offres = {o.titre[:14]: o for o in lire_offres(source, Path(dossier), MAINTENANT)}

        # L'offre en dollars et ELEGOO sont écartées.
        self.assertEqual(sorted(offres), ["LEGO Disney 43", "LEGO Icons 104", "LEGO Star Wars"])
        robe = offres["LEGO Disney 43"]
        self.assertEqual(robe.prix, 36.99)  # promo en cours
        self.assertTrue(robe.en_stock)
        self.assertEqual(robe.lien, "https://aw/1")
        self.assertEqual(robe.marchand, "Joybuy FR")
        self.assertEqual(robe.ean, "5702017814551")
        self.assertEqual(robe.image, "https://img/1")
        self.assertEqual(offres["LEGO Star Wars"].prix, 849.99)  # promo terminée
        self.assertFalse(offres["LEGO Icons 104"].en_stock)

    def test_flux_xml(self):
        contenu = """<?xml version="1.0" encoding="UTF-8"?>
<products>
  <product><name>LEGO Technic 42143 Ferrari</name><price>329.99</price>
    <url>https://example.com/f</url><availability>in stock</availability></product>
  <product><name>Peluche</name><price>9.99</price><url>https://example.com/p</url></product>
</products>"""
        source = {
            "nom": "XML",
            "format": "xml",
            "element_produit": "product",
            "marchand": "Boutique XML",
            "colonnes": {"titre": "name", "prix": "price", "lien": "url", "stock": "availability"},
        }
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "flux.xml"
            chemin.write_text(contenu, encoding="utf-8")
            offres = list(lire_offres({**source, "url": str(chemin)}, Path(dossier)))
        self.assertEqual(len(offres), 1)
        self.assertEqual(offres[0].marchand, "Boutique XML")
        self.assertTrue(offres[0].en_stock)

    def test_stock_absent(self):
        contenu = "aw_deep_link,product_name,search_price\nhttps://example.com/a,LEGO 10497,79.99\n"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "flux.csv"
            chemin.write_text(contenu, encoding="utf-8")
            sans = list(lire_offres({"url": str(chemin)}, Path(dossier)))
            avec = list(lire_offres({"url": str(chemin), "stock_si_absent": True}, Path(dossier)))
        self.assertFalse(sans[0].en_stock)
        self.assertTrue(avec[0].en_stock)


if __name__ == "__main__":
    unittest.main()
