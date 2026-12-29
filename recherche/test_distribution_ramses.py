"""Tests de distribution_ramses.py, sans réseau."""
import json
import unittest
from datetime import date
from unittest.mock import patch

import distribution_ramses as d
import pilote_v3 as pilote


class TestDistributionRamses(unittest.TestCase):
    def test_valeur_des_burns(self):
        prix = {"2026-09-01": 1, "2026-09-02": 3, "2026-09-03": 5, "2026-10-20": 2, "2026-10-21": 2}
        burns = {"2026-09-01": {"r33": 10, "ram": 0, "ram_par_r33": 1.5},
                 "2026-09-02": {"r33": 1_000_010, "ram": 0, "ram_par_r33": 1},  # le million hors frais ne compte pas
                 "2026-10-20": {"r33": 0, "ram": 7, "ram_par_r33": 1.5}}
        r33, ram = d.valeur_burns(burns, prix)
        self.assertEqual(r33, {"2026-09-01": 30, "2026-09-02": 40, "2026-10-20": 0})
        self.assertEqual(ram["2026-10-20"], 14)
        burns["2026-09-02"]["r33"] = 5
        with self.assertRaises(ValueError):
            d.valeur_burns(burns, prix)

    def test_blocs_des_jours(self):
        # Chaîne fictive : le bloc n est daté de 1000 + n secondes après le 01/09/2026 moins un jour.
        debut = 1788134400  # 31/08/2026 à 0 h UTC
        with patch.object(d.chaine, "appel", return_value=hex(200_000)), \
                patch.object(d.chaine, "horodatage", lambda rpc, bloc: debut + bloc):
            self.assertAlmostEqual(d.blocs_des_jours("rpc", [date(2026, 9, 1)])["2026-09-01"], 86_400, delta=2)
            with self.assertRaises(ValueError):
                d.blocs_des_jours("rpc", [date(2026, 12, 1)])

    def test_prix_r33_pool_le_plus_liquide(self):
        mot = lambda n: "0x" + f"{n:x}".rjust(64, "0")
        reponses = {(d.POOLS_R33[0], "0x3850c7bd"): mot(2 ** 96), (d.POOLS_R33[0], "0x1a686502"): mot(1),
                    (d.POOLS_R33[1], "0x3850c7bd"): mot(2 * 2 ** 96), (d.POOLS_R33[1], "0x1a686502"): mot(9)}
        with patch.object(d, "appel", lambda rpc, contrat, donnees, bloc="latest": reponses[contrat, donnees]):
            self.assertEqual(d.prix_r33(5), 4)
        with patch.object(d, "appel", return_value="0x"):  # pools pas encore déployés
            self.assertIsNone(d.prix_r33(5))

    def test_prix_du_jour(self):
        serie = {"2025-12-29": 5, "2025-12-31": 7}
        self.assertEqual([d.prix_du_jour(serie, j) for j in ("2025-12-20", "2025-12-30", "2025-12-31")], [5, 5, 7])

    def test_somme(self):
        jours = {"2026-10-01": 1, "2026-10-20": 2, "2026-12-15": 4, "2026-12-16": 8}
        self.assertEqual(d.somme(jours, date(2026, 12, 15), 365), 7)
        self.assertEqual(d.somme(jours, date(2026, 12, 15), 30), 4)

    def test_montants_reportes_dans_la_regle(self):
        mesure = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["ramses"]
        for cle in ("date_fin", "retenu_365j", "retenu_90j", "retenu_30j"):
            self.assertEqual(regle[cle], mesure[cle], cle)
        self.assertNotIn("elysium", mesure["periodes"]["365j"])
        jours = mesure["robinhood_par_jour"]
        self.assertEqual((min(jours), max(jours), len(jours)), ("2026-08-16", "2026-12-15", 122))
        self.assertAlmostEqual(sum(j["usd"] for j in jours.values()),
                               mesure["periodes"]["365j"]["robinhood_r33"] + mesure["periodes"]["365j"]["robinhood_ram"], delta=1)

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
