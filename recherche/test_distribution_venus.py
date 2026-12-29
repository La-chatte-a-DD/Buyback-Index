"""Tests de distribution_venus.py, sans réseau."""
import json
import unittest
from datetime import date

import distribution_venus as d
import pilote_v3 as pilote


class TestDistributionVenus(unittest.TestCase):
    JOURS = {"2026-09-10": 100, **{f"2026-09-{j}": 4 for j in range(23, 29)}, "2026-09-29": 54, "2026-10-01": 24, "2026-10-02": 90}

    def test_interets_fictifs(self):
        self.assertEqual(d.fictifs(self.JOURS, 500, date(2025, 12, 16)), 500)  # période longue : toutes les réserves
        self.assertEqual(d.fictifs(self.JOURS, 500, date(2026, 9, 17)), 70)  # (54 - 4) + (24 - 4), rien après le correctif
        self.assertEqual(d.fictifs(self.JOURS, 60, date(2026, 9, 17)), 60)  # jamais plus que les réserves
        self.assertEqual(d.fictifs(self.JOURS, 500, date(2026, 11, 16)), 0)

    def test_controle_avec_les_revenus_publies(self):
        jours = {"2026-08-31": 9e9, "2026-09-29": 146_000 + 95, "2026-10-01": 158_400}
        self.assertAlmostEqual(d.part_expliquee(jours, 100), 0.95)
        for reserves in (90, 200):  # écart plus grand que les réserves, ou trop petit
            with self.assertRaises(ValueError):
                d.part_expliquee(jours, reserves)

    def test_montants_reportes_dans_la_regle(self):
        mesure = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["venus"]
        for cle in ("date_fin", "retenu_365j", "retenu_90j", "retenu_30j", "exclu_365j"):
            self.assertEqual(regle[cle], mesure[cle], cle)
        for n in pilote.DUREES:
            self.assertEqual(regle["revenus_exclus"][f"{n}j"], mesure[f"revenus_exclus_{n}j"])
        self.assertEqual(mesure["revenus_exclus_365j"], mesure["lecture_tusd"]["reserves"])


if __name__ == "__main__":
    unittest.main()
