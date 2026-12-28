"""Tests de distribution_curve.py, sans réseau."""
import json
import unittest
from datetime import date, timedelta

import distribution_curve as d
import pilote_v3 as pilote

FIN = date(2026, 12, 15)


class TestDistributionCurve(unittest.TestCase):
    def test_semaines_au_prorata(self):
        jeudi = date(2026, 12, 10)  # 6 jours sur 7 avant le 15/12 inclus
        self.assertAlmostEqual(d.frais_par_periode({jeudi: 700, jeudi - timedelta(7): 70}, FIN, 30), 670)
        self.assertEqual(d.frais_par_periode({date(2025, 12, 1): 700}, FIN, 365), 0)

    def test_part_votium(self):
        tours = [{"paye_le": "2026-07-07", "usd": 100}, {"paye_le": "2026-07-21", "usd": 5000}]
        # Avant le 12/07 : tout sauf le mercredi 08/07 ; ensuite : seulement les jours de Votium (le 09/12, primes veCRV).
        primes = {"2026-07-07": 60, "2026-07-08": 777, "2026-07-10": 5, "2026-07-21": 3, "2026-12-07": 40, "2026-12-09": 999}
        self.assertEqual(d.part_votium(tours, primes, FIN, 365), 108)
        self.assertEqual(d.part_votium(tours, primes, FIN, 30), 40)
        with self.assertRaises(ValueError):  # plus que ce que Votium a versé : la règle des jours ne tient plus
            d.part_votium(tours, {**primes, "2026-07-10": 50}, FIN, 365)

    def test_valeur_d_un_tour(self):
        cvx, usdc, swan = "0x4e3fbd56cd56c3e72c1403e103b45db9da5b9d2b", "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", next(iter(d.SANS_PRIX))
        prix = {"convex-finance": {"2026-12-08": 2}}
        self.assertEqual(d.valeur([(cvx, 3 * 10 ** 18), (usdc, 5 * 10 ** 6), (swan, 10 ** 18)], date(2026, 12, 8), prix), 11)

    def test_montants_reportes_dans_la_regle(self):
        mesure = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["curve"]
        for cle in ("date_fin", "retenu_365j", "retenu_90j", "retenu_30j"):
            self.assertEqual(regle[cle], mesure[cle], cle)
        for n in pilote.DUREES:
            self.assertEqual(regle["revenus_exclus"][f"{n}j"], mesure[f"revenus_exclus_{n}j"])
        p = mesure["periodes"]["365j"]
        self.assertAlmostEqual(regle["exclu_365j"], p["holders_revenue_defillama"] - p["retenu"], 2)


if __name__ == "__main__":
    unittest.main()
