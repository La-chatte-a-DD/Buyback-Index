"""Fréquence des burns citée dans fiches.json (Overtime, Lighter), refaite depuis burns_reguliers.json."""
import unittest
from datetime import date

import burns_reguliers as r
import test_relecture_lot2 as lot2


class Burns(lot2.Relecture):
    SCRIPT = r

    def test_le_fichier_suit_les_listes(self):
        for projet, liste in (("overtime", r.BURNS_OVER), ("lighter", r.BURNS_LIT)):
            p = self.p[projet]
            self.assertEqual([b["tx"] for b in p["burns"]], list(liste))
            self.assertEqual([b["date"] for b in p["burns"]], sorted(b["date"] for b in p["burns"]))
            self.assertAlmostEqual(p["adresse_de_burn"] - p["adresse_de_burn_avant"], sum(b["tokens"] for b in p["burns"]), 1)

    def test_overtime_brule_chaque_mois(self):
        p = self.p["overtime"]
        jours = [date.fromisoformat(b["date"][:10]) for b in p["burns"]]
        ecart = max((b - a).days for a, b in zip(jours, jours[1:]))
        self.assertEqual((len(p["burns"]), len({(j.year, j.month) for j in jours}), ecart), (27, 12, 31))
        self.cite("overtime", "27 burns en 2026", "27 burns in 2026", "31 jours", "31 days")
        self.nombre("overtime", p["total_brule"], "8.9", "M OVER")
        self.nombre("overtime", p["offre_creee"], "69.42", "M OVER", 2)
        self.assertEqual((f"{p['adresse_de_burn'] / 1e6:.1f}", f"{(p['offre_creee'] - p['adresse_de_burn']) / 1e6:.1f}"), ("17.1", "52.3"))
        self.cite("overtime", "17,1 M sont", "17.1M are", "52,3 M restants", "leaving 52.3M")
        self.assertEqual(self.fiches["overtime"]["devenir"]["garde"], "non")

    def test_lighter_brule_chaque_trimestre(self):
        burns = [b for b in self.p["lighter"]["burns"] if b["tokens"] > 1]
        self.assertEqual([(b["date"][:10], round(b["tokens"])) for b in burns], [("2026-07-10", 15638702), ("2026-10-09", 2452017), ("2027-01-02", 5291257)])
        self.assertEqual(self.p["lighter"]["adresse_de_burn"], 23381977)  # cité dans la fiche : test_lecture_lighter.py
        self.assertEqual(self.fiches["lighter"]["devenir"]["garde"], "en_partie")  # les LIT rachetés n'attendent pas le burn


if __name__ == "__main__":
    unittest.main()
