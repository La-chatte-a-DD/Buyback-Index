"""Les chiffres on-chain cités dans fiches.json (relecture du 01/01/2027, lot 3), refaits depuis relecture_lot3.json."""
import unittest

import relecture_lot3 as r
import test_relecture_lot2 as lot2


class Lot3(lot2.Relecture):
    SCRIPT = r

    def test_o1_exchange(self):
        p = self.p["o1-exchange"]
        total = p["base"]["o_dans_le_coffre"] + p["robinhood_chain"]["o_dans_le_coffre"]
        self.nombre("o1-exchange", total, "0.87", "M O", 2)
        self.assertEqual(round(total / 1e9 * 100, 2), 0.09)
        self.assertEqual((round(p["base"]["o_par_wsto"], 2), round(p["robinhood_chain"]["o_par_wsto"], 2)), (1.18, 1.04))
        self.cite("o1-exchange", "1,18 O", "1.18 O", "1,04 O", "1.04 O")

    def test_collector_crypt(self):
        p = self.p["collector-crypt"]
        self.nombre("collector-crypt", p["tresorerie"], "1,074.7", "M CARDS")
        self.nombre("collector-crypt", p["robot_de_rachat"], "1.22", "M CARDS", 2)
        self.assertEqual(round(p["offre_totale"] / 1e6, 1), 1971.2)
        self.cite("collector-crypt", "1 971,2 M", "1,971.2M")

    def test_sun(self):
        p = self.p["sun"]
        self.nombre("sun", p["adresse_de_burn"], "685.8", "M SUN")
        self.assertEqual(p["dernier_burn"]["date"][:10], "2026-10-27")
        self.nombre("sun", p["dernier_burn"]["sun"], "7.23", "M SUN", 2)
        self.cite("sun", p["dernier_burn"]["tx"])

    def test_thorchain(self):
        p = self.p["thorchain"]
        self.nombre("thorchain", p["offre_totale"], "353.7", "M RUNE")
        self.assertEqual(round(p["reserve"] / 1e6, 1), 25.2)
        self.assertEqual((p["part_des_revenus_brulee"], p["part_vers_la_liquidite"]), (0.01, 0.2))
        self.cite("thorchain", "25,2 M", "25.2M", "ramené à 1 %", "cut to 1%")

    def test_aethir(self):
        brules = self.p["aethir"]["adresse_de_burn"]
        self.nombre("aethir", brules, "30.5", "M ATH")
        self.assertEqual(round(brules / 42e9 * 100, 2), 0.07)

    def test_reserve_protocol(self):
        p = self.p["reserve-protocol"]
        premier, second = (b["rsr"] for b in p["burns_du_3_decembre"])
        self.assertEqual({b["date"][:10] for b in p["burns_du_3_decembre"]}, {"2026-12-03"})
        self.nombre("reserve-protocol", premier + second, "86.9", "M RSR")
        debut, fin_octobre, avant, maintenant = (s["solde"] for s in p["adresse_de_burn"])
        self.assertAlmostEqual(premier / (fin_octobre - debut), 4, places=3)  # quatre RSR de la trésorerie pour un RSR brûlé
        self.assertEqual(fin_octobre, avant)  # aucun burn en novembre
        self.nombre("reserve-protocol", maintenant, "249.6", "M RSR")
        self.assertEqual(p["offre_totale"], 100e9)

    def test_aave_la_reserve_baisse(self):
        soldes = [s["solde"] for s in self.p["aave"]["ecosystem_reserve"]]
        self.assertEqual(soldes, sorted(soldes, reverse=True))
        self.assertEqual((round(soldes[0], -2), round(soldes[-1], -2)), (592100, 548100))
        self.assertEqual(self.p["aave"]["ecosystem_reserve"][0]["date"][:10], "2026-06-04")
        self.cite("aave", "592 100 AAVE", "592,100 AAVE", "548 100", "548,100")

    def test_wlfi(self):
        p = self.p["world-liberty-financial"]
        self.nombre("world-liberty-financial", p["total_pas_brule"], "118.3", "M WLFI")
        self.cite("world-liberty-financial", "90,4 M", "90.4M", "27,8 M", "27.8M")
        self.assertEqual((round(p["bnb_chain"] / 1e6, 1), round(p["ethereum"] / 1e6, 1)), (90.4, 27.8))

    def test_lido(self):
        p = self.p["lido"]
        self.assertEqual(p["livraison"]["date"][:10], "2026-11-16")
        self.nombre("lido", p["livraison"]["ldo"], "6.59", "M LDO", 2)
        self.nombre("lido", p["tresorerie"][-1]["solde"], "128.1", "M LDO")
        self.assertEqual((p["tresorerie"][0]["date"][:10], round(p["tresorerie"][0]["solde"] / 1e6, 1)), ("2026-05-15", 102.0))
        self.cite("lido", "102,0 M", "102.0M", p["livraison"]["tx"])

    def test_pulsex_aucun_burn_de_ses_contrats(self):
        p = self.p["pulsex"]
        self.assertEqual(p["par_les_contrats_de_pulsex"], 0)
        self.assertEqual(p["du"][:10], "2026-12-15")  # le jour où s'arrête la mesure précédente
        self.nombre("pulsex", sum(p["par_d_autres_adresses"].values()), "373", "M PLSX", 0)

    def test_edgex(self):
        p = self.p["edgex"]
        self.assertEqual(p["dernier_burn"]["date"][:10], "2026-11-12")
        soldes = [s["solde"] for s in p["adresse_de_burn"]]
        self.assertEqual(soldes[1], soldes[2])  # rien depuis la mi-novembre
        self.nombre("edgex", soldes[-1], "51.4", "M EDGE")
        self.assertEqual(round(soldes[-1] / 1e9 * 100, 1), 5.1)
        self.cite("edgex", p["dernier_burn"]["tx"])


if __name__ == "__main__":
    unittest.main()
