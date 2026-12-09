import gzip
import tempfile
import unittest
from pathlib import Path

from bonsplans.flux import lire_offres, lire_prix, lire_stock

RACINE = Path(__file__).resolve().parent.parent
EXEMPLE = RACINE / "exemples" / "flux_exemple.csv"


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
