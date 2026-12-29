import json
import unittest
from datetime import date

import distribution_resupply as d
import lectures_lot6 as lectures
import pilote_v3 as pilote


class TestDistributionResupply(unittest.TestCase):
    def test_prix_du_jour(self):
        prix = {"2026-01-01": 0.9}
        self.assertEqual(d.prix_du_jour(prix, date(2026, 1, 5)), 0.9)
        with self.assertRaisesRegex(ValueError, "aucun prix"):
            d.prix_du_jour(prix, date(2026, 1, 6))

    def test_jours(self):
        """Un reUSD par seconde pendant la semaine qui finit le 03/01/2026 à midi, payé 0,5 $ puis 1 $."""
        fin = 1767441600  # 03/01/2026 12 h UTC
        releves = [{"fin_de_periode": fin, "rythme_par_seconde": 1}]
        prix = {str(date(2026, 1, 4) - pilote.JOUR * i): 1 for i in range(400)} | {"2026-01-03": 0.5}
        lignes = d.jours(releves, prix, date(2026, 1, 4))
        self.assertEqual((len(lignes), lignes[0]["date"], lignes[-1]["reusd"]), (365, "2025-01-05", 0))
        self.assertEqual((lignes[-2]["reusd"], lignes[-3]["reusd"]), (43200, 86400))
        self.assertAlmostEqual(d.total(lignes, 2), 21600)
        self.assertAlmostEqual(d.total(lignes, 365), 7 * 86400 - 21600)

    def test_montants_reportes(self):
        """Les montants saisis pour la note sont ceux du fichier, recalculables à partir des relevés."""
        o = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["resupply"]
        for n in pilote.DUREES:
            self.assertEqual(round(d.total(o["jours"], n), 2), o[f"retenu_{n}j"])
            self.assertEqual(regle[f"retenu_{n}j"], o[f"retenu_{n}j"])
        self.assertEqual((regle["date_fin"], o["jours"][-1]["date"], len(o["jours"])), (o["date_fin"], o["date_fin"], 365))
        releves = json.loads(lectures.FICHIER.read_text(encoding="utf-8"))["resupply"]["releves"]
        self.assertAlmostEqual(sum(x["reusd"] for x in o["jours"]), lectures.versements_entre(releves, *lectures.FENETRE), delta=2)
        self.assertEqual(round(o["retenu_365j"] / o["reusd_365j"], 2), 0.96)


if __name__ == "__main__":
    unittest.main()
