import json
import unittest

import circulation_hyperliquid as c

J = c.JOUR_MS


class TestCirculationHyperliquid(unittest.TestCase):
    def test_solde_de_l_equipe(self):
        moi, autre = "0xaaa", "0xbbb"
        ops = [
            {"time": 1, "delta": {"type": "spotGenesis", "token": "HYPE", "amount": "100"}},
            {"time": 2, "delta": {"type": "spotTransfer", "token": "HYPE", "amount": "10", "user": moi,
                                  "destination": autre, "fee": "1", "feeToken": "HYPE"}},
            {"time": 3, "delta": {"type": "send", "token": "HYPE", "amount": "5", "user": autre, "destination": moi}},
            {"time": 4, "delta": {"type": "spotTransfer", "token": "PURR", "amount": "50", "user": moi,
                                  "destination": autre}},
            {"time": 5, "delta": {"type": "cStakingTransfer", "token": "HYPE", "amount": "80", "isDeposit": True}},
        ]
        mouvements = c.mouvements_equipe(ops, [{"time": 6, "totalAmount": "2"}], moi)
        self.assertEqual(c.solde(mouvements, 6), 94)
        self.assertEqual(c.solde(mouvements, 7), 96)

    def test_hype_du_fonds(self):
        points = [(0, "100"), (10, "300")]
        bougies = [[{"t": 0, "T": 10, "o": "1", "c": "3", "l": "1", "h": "3"}]]
        estimation, minimum, maximum = c.hype_du_fonds(points, bougies, 5)
        self.assertAlmostEqual(estimation, 100)
        self.assertLess(minimum, estimation)
        self.assertGreater(maximum, estimation)
        with self.assertRaises(ValueError):
            c.hype_du_fonds(points, bougies, 11)

    def test_emissions_entre_deux_instants(self):
        jours = [(J, 10.0), (2 * J, 20.0)]
        self.assertAlmostEqual(c.emis_entre(jours, 0, 2 * J)[0], 30)
        self.assertAlmostEqual(c.emis_entre(jours, J // 2, J)[0], 5)

    def test_valeur_ramenee_a_une_date(self):
        releves = [{"instant": 10, "x": 100.0}, {"instant": 20, "x": 90.0}]
        self.assertEqual(c.a_la_date(releves, "x", 0), (110.0, 10.0))

    def test_fichier_coherent(self):
        r = json.loads(c.SORTIE.read_text(encoding="utf-8"))
        v = r["variation_fenetre"]
        self.assertAlmostEqual(r["debut"], r["fin"] - v["estimation"], places=3)
        self.assertEqual(r["facteur_dilution"], min(1, r["debut"] / r["fin"]))
        self.assertLessEqual(v["estimation"], v["maximum"])
        regle = r["controles"]["regle_api"]
        self.assertAlmostEqual(regle["circulation_api"], regle["offre_moins_exclus_moins_emissions"], places=3)


if __name__ == "__main__":
    unittest.main()
