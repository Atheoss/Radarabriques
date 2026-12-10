import unittest

from bonsplans.sets import est_lego, extraire_numero, normaliser_ean


class TestExtraireNumero(unittest.TestCase):
    def test_titre_simple(self):
        self.assertEqual(extraire_numero("LEGO Star Wars 75313 AT-AT"), "75313")

    def test_ignore_le_nombre_de_pieces(self):
        self.assertEqual(extraire_numero("LEGO Technic Ferrari Daytona SP3 - 3778 pièces - 42143"), "42143")

    def test_ignore_l_annee(self):
        self.assertEqual(extraire_numero("LEGO Technic 2022 42141 McLaren F1"), "42141")

    def test_ignore_un_prix(self):
        self.assertEqual(extraire_numero("LEGO Icons 10316 Fondcombe 1299,99 €"), "10316")

    def test_reference_collee(self):
        self.assertEqual(extraire_numero("LEGO Réf.75313 AT-AT"), "75313")

    def test_numero_connu_prioritaire(self):
        self.assertEqual(extraire_numero("Pack LEGO 40567 + 10305", {"10305"}), "10305")

    def test_numero_a_4_chiffres(self):
        self.assertEqual(extraire_numero("LEGO Classic 6080 Château du roi"), "6080")

    def test_ean_ignore(self):
        self.assertIsNone(extraire_numero("LEGO mug 5702017154329"))

    def test_sans_numero(self):
        self.assertIsNone(extraire_numero("LEGO Star Wars mug"))


class TestEstLego(unittest.TestCase):
    def test_set_lego(self):
        self.assertTrue(est_lego("LEGO Icons 10497 L'explorateur de galaxie"))

    def test_marque_lego_sans_lego_dans_le_titre(self):
        self.assertTrue(est_lego("Star Wars 75313 AT-AT", marque="LEGO"))

    def test_kit_eclairage(self):
        self.assertFalse(est_lego("Kit d'éclairage LED pour LEGO 75313 AT-AT"))

    def test_briques_compatibles(self):
        self.assertFalse(est_lego("Briques compatibles LEGO 1000 pièces"))

    def test_autre_marque(self):
        self.assertFalse(est_lego("LEGO Star Wars 75313 vitrine", marque="Briksmax"))
        self.assertFalse(est_lego("Peluche licorne 30 cm", marque="Doudou"))

    def test_marque_contenant_lego(self):
        # « ELEGOO » contient « lego » mais n'est pas du LEGO.
        self.assertFalse(est_lego("ELEGOO Kit de démarrage 12345", marque="ELEGOO"))
        self.assertTrue(est_lego("Star Wars 75313 AT-AT", marque="LEGO®"))


class TestEan(unittest.TestCase):
    def test_normalisation(self):
        self.assertEqual(normaliser_ean("05702017154329"), "5702017154329")
        self.assertEqual(normaliser_ean(" 5702017154329 "), "5702017154329")
        self.assertIsNone(normaliser_ean(""))


if __name__ == "__main__":
    unittest.main()
