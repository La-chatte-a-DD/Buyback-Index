"""Tests de distribution_pulsex.py, sans réseau."""
import json
import unittest
from datetime import date

import distribution_pulsex as d
import pilote_v3 as pilote

V1 = d.CONTRATS["PulseX v1"]
UNITE = 10 ** 18


class TestDistributionPulsex(unittest.TestCase):
    def test_burns_par_jour_au_prix_du_jour(self):
        heure = lambda j, h: d.secondes(date.fromisoformat(j)) + h * 3600
        burns = [(V1, 10 * UNITE, heure("2026-03-01", 5)), (V1, 5 * UNITE, heure("2026-03-01", 23)),
                 (V1, UNITE, heure("2026-03-02", 1)), ("0xautre", 7 * UNITE, heure("2026-03-01", 6))]
        jours, autres = d.par_jour(burns, {"2026-03-01": 1, "2026-03-02": 3})
        self.assertEqual(jours, {"2026-03-01": {"plsx": 15, "usd": 30}, "2026-03-02": {"plsx": 1, "usd": 3}})
        self.assertEqual(autres, {"0xautre": 7})  # pas un contrat de PulseX : écrit à part, pas compté
        self.assertEqual([d.total(jours, date(2026, 3, 31), n) for n in (365, 30)], [33, 3])

    def test_prix_avant_l_api(self):
        self.assertEqual(d.prix_du_jour({"2025-12-22": 2.0}, date(2025, 12, 23)), 2.0)
        with self.assertRaises(ValueError):
            d.prix_du_jour({"2025-12-22": 2.0}, date(2025, 12, 28))

    def test_montants_reportes_dans_la_regle(self):
        mesure = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["pulsex"]
        for cle in ("date_fin", "retenu_365j", "retenu_90j", "retenu_30j"):
            self.assertEqual(regle[cle], mesure[cle], cle)
        fin = date.fromisoformat(mesure["date_fin"])
        self.assertEqual(d.total(mesure["par_jour"], fin, 365), mesure["retenu_365j"])


if __name__ == "__main__":
    unittest.main()
