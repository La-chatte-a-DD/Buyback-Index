import json
import unittest

import lectures_lot6 as l


class TestLecturesLot6(unittest.TestCase):
    def test_achats_orca(self):
        releves = [{"taux": 1.0, "coffre": 100, "prix_moyen_jusqu_au_suivant": 2}, {"taux": 1.1, "coffre": 110}]
        orca, dollars = l.achats_orca(releves)
        self.assertAlmostEqual(orca, 10)  # 100 xORCA × 0,1
        self.assertAlmostEqual(dollars, 20)

    def test_semaine_en_double(self):
        with self.assertRaisesRegex(ValueError, "deux fois"):
            l.versements_resupply([{"fin_de_periode": 1, "rythme_par_seconde": 1}] * 2)

    def test_versements_entre(self):
        periode = [{"fin_de_periode": l.SEMAINE, "rythme_par_seconde": 2}]
        self.assertEqual(l.versements_entre(periode, 0, 100), 200)
        self.assertEqual(l.versements_entre(periode, l.SEMAINE, 2 * l.SEMAINE), 0)

    def test_chiffres_des_notes(self):
        """Les totaux cités dans notes_e21_saisie.json."""
        d = json.loads(l.FICHIER.read_text(encoding="utf-8"))
        orca, dollars = l.achats_orca(d["orca"]["releves"])
        self.assertEqual((round(orca / 1e6, 1), round(dollars / 1e6, 1)), (2.4, 2.9))
        r = d["resupply"]
        self.assertEqual((len(r["releves"]), round(l.versements_resupply(r["releves"]), -3)), (53, 784000))
        self.assertEqual(round(l.versements_entre(r["releves"], *l.FENETRE), -3), 757000)
        debut, fin = map(l.circulation_resupply, r["circulation"])
        self.assertEqual((round(debut / 1e6, 1), round(fin / 1e6, 1)), (14.3, 29.1))
        x = r["circulation"][1]
        self.assertEqual(round((x["stakes_convex"] + x["stakes_yearn"]) / r["releves"][-1]["stakes"], 1), 0.3)


if __name__ == "__main__":
    unittest.main()
