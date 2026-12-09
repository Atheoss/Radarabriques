import unittest
from datetime import datetime, timedelta, timezone

from bonsplans import db
from bonsplans.detection import Regles, evaluer, selectionner
from bonsplans.flux import Offre

MAINTENANT = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def offre(numero="75313", prix=100.0, marchand="Boutique A", en_stock=True):
    return Offre(titre=f"LEGO {numero}", prix=prix, lien="https://example.com", marchand=marchand,
                 en_stock=en_stock, numero=numero)


def il_y_a(**duree):
    return (MAINTENANT - timedelta(**duree)).isoformat()


class TestDetection(unittest.TestCase):
    def setUp(self):
        self.conn = db.ouvrir(":memory:")
        self.regles = Regles()

    def tearDown(self):
        self.conn.close()

    def releve(self, prix, debut, fin, numero="75313", marchand="Boutique A", en_stock=True):
        self.conn.execute(
            "INSERT INTO releves (numero, marchand, prix, en_stock, lien, titre, debut, vu_le)"
            " VALUES (?, ?, ?, ?, '', '', ?, ?)",
            (numero, marchand, prix, int(en_stock), debut, fin),
        )

    def publication(self, prix, quand, numero="75313"):
        db.enregistrer_publication(self.conn, offre(numero, prix), quand, 1)

    def evaluer(self, o, prix_public=None):
        return evaluer(self.conn, o, prix_public, self.regles, MAINTENANT)

    # --- Remise par rapport au prix public ---

    def test_remise_suffisante(self):
        bon_plan = self.evaluer(offre(prix=74), prix_public=100)
        self.assertIsNotNone(bon_plan)
        self.assertEqual(bon_plan.raisons, ["prix_public"])

    def test_remise_pile_au_seuil(self):
        self.assertIsNotNone(self.evaluer(offre(prix=75), prix_public=100))

    def test_remise_insuffisante(self):
        self.assertIsNone(self.evaluer(offre(prix=80), prix_public=100))

    def test_remise_invraisemblable(self):
        self.assertIsNone(self.evaluer(offre(prix=20), prix_public=100))

    def test_rupture_de_stock(self):
        self.assertIsNone(self.evaluer(offre(prix=50, en_stock=False), prix_public=100))

    # --- Baisse par rapport au plus bas des 30 derniers jours ---

    def test_baisse_avec_historique_suffisant(self):
        self.releve(100, il_y_a(days=10), il_y_a(hours=1))
        bon_plan = self.evaluer(offre(prix=94))
        self.assertIsNotNone(bon_plan)
        self.assertEqual(bon_plan.raisons, ["plus_bas"])
        self.assertEqual(bon_plan.plus_bas_precedent, 100)

    def test_historique_trop_court(self):
        self.releve(100, il_y_a(days=5), il_y_a(hours=1))
        self.assertIsNone(self.evaluer(offre(prix=94)))

    def test_baisse_insuffisante(self):
        self.releve(100, il_y_a(days=10), il_y_a(hours=1))
        self.assertIsNone(self.evaluer(offre(prix=96)))

    def test_plus_bas_hors_fenetre_ignore(self):
        self.releve(90, il_y_a(days=60), il_y_a(days=40))
        self.releve(100, il_y_a(days=39), il_y_a(hours=1))
        bon_plan = self.evaluer(offre(prix=94))
        self.assertIsNotNone(bon_plan)
        self.assertEqual(bon_plan.plus_bas_precedent, 100)

    def test_plus_bas_tous_marchands_en_stock(self):
        self.releve(100, il_y_a(days=10), il_y_a(hours=1), marchand="A")
        self.releve(95, il_y_a(days=10), il_y_a(hours=1), marchand="B")
        self.releve(50, il_y_a(days=10), il_y_a(hours=1), marchand="C", en_stock=False)
        bon_plan = self.evaluer(offre(prix=94))
        self.assertIsNone(bon_plan)  # 94 n'est que 1 % sous les 95 de B ; le 50 hors stock ne compte pas

    def test_prix_inchange_ne_declenche_pas(self):
        self.releve(94, il_y_a(days=10), il_y_a(hours=1))
        self.assertIsNone(self.evaluer(offre(prix=94)))

    # --- Délai entre deux publications ---

    def test_pas_de_republication_sous_72h(self):
        self.publication(74, il_y_a(hours=24))
        self.assertIsNone(self.evaluer(offre(prix=73), prix_public=100))

    def test_republication_sous_72h_si_nouvelle_baisse(self):
        self.publication(74, il_y_a(hours=24))
        self.assertIsNotNone(self.evaluer(offre(prix=71), prix_public=100))

    def test_republication_apres_72h(self):
        self.publication(74, il_y_a(hours=80))
        self.assertIsNotNone(self.evaluer(offre(prix=74), prix_public=100))

    # --- Sélection ---

    def test_meilleure_offre_par_set(self):
        bons = selectionner(
            self.conn, [offre(prix=74, marchand="A"), offre(prix=72, marchand="B")],
            {"75313": 100}, self.regles, MAINTENANT,
        )
        self.assertEqual(len(bons), 1)
        self.assertEqual(bons[0].offre.marchand, "B")

    def test_maximum_par_passage_et_tri(self):
        offres = [offre(numero=str(10000 + i), prix=70 - i) for i in range(7)]
        prix_publics = {o.numero: 100 for o in offres}
        bons = selectionner(self.conn, offres, prix_publics, self.regles, MAINTENANT)
        self.assertEqual([b.offre.prix for b in bons], [64, 65, 66, 67, 68])


class TestRegles(unittest.TestCase):
    def test_depuis_config(self):
        regles = Regles.depuis_config({"remise_min_prix_public": 0.3, "max_publications_par_passage": 3})
        self.assertEqual(regles.remise_min_prix_public, 0.3)
        self.assertEqual(regles.max_publications_par_passage, 3)
        self.assertEqual(regles.historique_min_jours, 7)

    def test_parametre_inconnu(self):
        with self.assertRaises(ValueError):
            Regles.depuis_config({"remise_minimum": 0.3})


class TestReleves(unittest.TestCase):
    def test_une_ligne_tant_que_le_prix_ne_change_pas(self):
        conn = db.ouvrir(":memory:")
        o = offre(prix=100)
        db.enregistrer_releve(conn, o, il_y_a(hours=2))
        db.enregistrer_releve(conn, o, il_y_a(hours=1))
        lignes = conn.execute("SELECT prix, debut, vu_le FROM releves").fetchall()
        self.assertEqual(len(lignes), 1)
        self.assertEqual(lignes[0]["vu_le"], il_y_a(hours=1))

        db.enregistrer_releve(conn, offre(prix=90), MAINTENANT.isoformat())
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM releves").fetchone()[0], 2)
        conn.close()


if __name__ == "__main__":
    unittest.main()
