import copy
import json
import unittest
from datetime import datetime, timezone
from unittest import mock

import circulation_lot3 as lot3
import circulation_veranta as c

LECTURES = [{"date": "2026-10-01", "solde_deblocage": 600e6, "coingecko": 400e6},
            {"date": "2026-10-28", "solde_deblocage": 600e6 - 24511972, "coingecko": 400e6},
            {"date": "2026-10-29", "solde_deblocage": 575e6, "coingecko": 425e6}]


class TestCirculationVeranta(unittest.TestCase):
    def test_bloc_a(self):
        """Bloc calculé si Base fait un bloc toutes les 2 secondes, sinon cherché par moitiés."""
        change = 1000  # à partir de ce bloc, un bloc par seconde
        heures = lambda b: c.GENESE + 2 * min(b, change) + max(0, b - change)
        with mock.patch.object(c, "heure", side_effect=heures):
            for bloc in (500, 1700):
                moment = datetime.fromtimestamp(heures(bloc), timezone.utc).isoformat()
                self.assertEqual(c.bloc_a(moment, 5000), bloc)

    def test_regle(self):
        self.assertEqual(c.verifier(LECTURES, 24511972), {"2026-10-01": 0, "2026-10-28": 24511972, "2026-10-29": 0})

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "n'expliquent pas"):
            c.verifier(LECTURES, 24e6)
        faux = copy.deepcopy(LECTURES)
        faux[2]["coingecko"] = 424e6
        with self.assertRaisesRegex(ValueError, "2026-10-29"):
            c.verifier(faux, 24511972)

    def test_fichier_enregistre(self):
        objet = json.loads((lot3.ICI / "circulation_veranta.json").read_text(encoding="utf-8"))
        self.assertEqual({x["date"]: x["coingecko"] for x in objet["lectures"]}, c.RELEVES)
        ecarts = c.verifier(objet["lectures"], objet["sorties_du_27_octobre"]["avnt"])
        self.assertEqual({x["date"]: x["ecart"] for x in objet["lectures"]}, ecarts)
        self.assertEqual(round(objet["sorties_du_27_octobre"]["avnt"]), 24511972)  # chiffre écrit dans la note
        depart = objet["depart"]
        self.assertLess(abs(depart["circulation"] / depart["coingecko"] - 1), 0.001)
        self.assertEqual(round(depart["circulation"] / 1e6, 1), 258.2)


if __name__ == "__main__":
    unittest.main()
