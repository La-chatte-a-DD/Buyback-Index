import unittest
from datetime import datetime, timezone

import circulation_pulsex as c
import pilote_v3 as pilote


def lecture(proprietaire=c.ZERO, jour="2026-12-16"):
    horodatage = int(datetime.fromisoformat(jour + "T10:00:00+00:00").timestamp())
    return {"bloc": 1, "horodatage": horodatage, "offre_totale_brute": str(141_320 * 10 ** 9 * 10 ** 18),
            "proprietaire": proprietaire}


class TestCirculationPulsex(unittest.TestCase):
    def test_offre_non_creable_facteur_1(self):
        # 141,32 T PLSX lus le 16/12, après la fin de la fenêtre (15/12) : début = fin = offre lue, facteur 1.
        r = c.construire("2025-12-15", "2026-12-15", lecture())
        self.assertEqual((r["debut"], r["fin"], r["facteur_dilution"], r["facteur_dilution_prudent"]),
                         (141.32e12, 141.32e12, 1, 1))
        self.assertEqual(r["lecture"]["lu_le"], "2026-12-16T10:00:00+00:00")
        # champs lus par pilote_v3.lire_reconstitution()
        for k in ("date_debut", "date_fin", "debut", "fin", "facteur_dilution", "facteur_dilution_prudent"):
            self.assertIn(k, r)

    def test_proprietaire_non_nul_refuse(self):
        with self.assertRaises(ValueError):
            c.construire("2025-12-15", "2026-12-15", lecture(proprietaire="0x" + "1" * 40))

    def test_lecture_avant_la_fin_refusee(self):
        for jour in ("2026-12-15", "2026-12-10"):
            with self.assertRaises(ValueError):
                c.construire("2025-12-15", "2026-12-15", lecture(jour=jour))

    def test_debut_attendu(self):
        self.assertEqual(pilote.debut_attendu({"date_debut_utilisee": "introuvable"}, "2026-12-15"), "2025-12-15")
        self.assertEqual(pilote.debut_attendu({"date_debut_utilisee": "2025-12-17"}, "2026-12-15"), "2025-12-17")


if __name__ == "__main__":
    unittest.main()
