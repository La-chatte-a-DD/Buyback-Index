"""Tests de distribution_ramses.py, sans réseau."""
import json
import unittest
from datetime import date
from unittest.mock import patch

import distribution_ramses as d
import pilote_v3 as pilote


class TestDistributionRamses(unittest.TestCase):
    def test_taux_du_module(self):
        comptes = {"2026-10-13": 1000, "2026-10-14": 10, "2026-10-15": 40}  # le 13/10 : avant le module
        prix = {"2026-10-14": 0.5, "2026-10-15": 1.5, "2026-10-16": 2.5}  # prix moyens : 1 puis 2
        self.assertEqual(d.taux_module(comptes, prix, 15), (0.5, 30))
        self.assertEqual(d.taux_module(comptes, prix, 99)[0], 1)  # jamais plus que le montant compté

    def test_prix_du_jour(self):
        serie = {"2025-12-29": 5, "2025-12-31": 7}
        self.assertEqual([d.prix_du_jour(serie, j) for j in ("2025-12-20", "2025-12-30", "2025-12-31")], [5, 5, 7])

    def test_somme_depuis(self):
        jours = {"2026-10-01": 1, "2026-10-20": 2, "2026-12-15": 4, "2026-12-16": 8}
        self.assertEqual(d.somme(jours, date(2026, 12, 15), 365), 7)
        self.assertEqual(d.somme(jours, date(2026, 12, 15), 365, d.MODULE), 6)
        self.assertEqual(d.somme(jours, date(2026, 12, 15), 30, d.MODULE), 4)

    def test_montants_reportes_dans_la_regle(self):
        mesure = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["ramses"]
        for cle in ("date_fin", "retenu_365j", "retenu_90j", "retenu_30j"):
            self.assertEqual(regle[cle], mesure[cle], cle)
        self.assertNotIn("elysium", mesure["periodes"]["365j"])
        self.assertLessEqual(mesure["robinhood"]["ram_par_r33_necessaire"], d.RATIO_R33_MAX)

    def test_valeur_d_une_part_de_pool(self):
        # Pool hyperRAM/USDC : 100 hyperRAM (au prix d'un RAM) et 50 USDC (6 décimales) pour 10 parts.
        usdc = "0xb88339cb7199b77e23db6e890353e22632ba630f"
        mot = lambda n: f"{n:x}".rjust(64, "0")
        reponses = {"0x0902f1ac": "0x" + mot(100 * 10 ** 18) + mot(50 * 10 ** 6), "0x0dfe1681": "0x" + d.HYPERRAM[2:].rjust(64, "0"),
                    "0xd21220a7": "0x" + usdc[2:].rjust(64, "0")}
        with patch.object(d, "appel", lambda rpc, contrat, donnees, bloc="latest": reponses[donnees]), \
                patch.object(d.chaine, "nombre", return_value=10 * 10 ** 18):
            self.assertAlmostEqual(d.valeur_part("0xpool", 1, "2026-10-01", {d.RAM: {"2026-10-01": 0.5}}), 10)


if __name__ == "__main__":
    unittest.main()
