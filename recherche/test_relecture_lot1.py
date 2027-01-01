"""Les chiffres on-chain cités dans fiches.json (relecture du 31/12/2026), refaits depuis relecture_lot1.json."""
import json
import unittest

import relecture_lot1 as r

RACINE = r.FICHIER.parent.parent


class Relecture(unittest.TestCase):
    def setUp(self):
        self.p = json.loads(r.FICHIER.read_text(encoding="utf-8"))["projets"]
        fiches = json.loads((RACINE / "fiches.json").read_text(encoding="utf-8"))["fiches"]
        self.fiches = {f["id"]: f for f in fiches}

    def cite(self, projet, *textes):
        """Tant que la fiche porte la date de cette relecture, elle cite ces chiffres en français et en anglais."""
        fiche = self.fiches[projet]
        if fiche["verifie_le"] != "2026-12-31":
            self.skipTest("fiche relue depuis")
        contenu = json.dumps(fiche, ensure_ascii=False)
        for texte in textes:
            self.assertIn(texte, contenu, projet)

    def test_pendle(self):
        p = self.p["pendle"]
        self.assertEqual(p["creation"]["nombre"], 93)
        self.assertAlmostEqual(p["creation"]["pendle"], p["envoyes_au_multisig_de_gouvernance"], delta=1)
        avant = p["offre_totale"] - p["creation"]["pendle"]
        self.assertEqual(f"{p['creation']['pendle'] / avant:.1%}", "3.9%")
        self.assertEqual((round(p["creation"]["pendle"] / 1e6, 2), round(p["solde_multisig_de_gouvernance"] / 1e6, 1)), (11.06, 30.8))
        self.assertEqual(p["signatures_requises"], 3)
        self.cite("pendle", "11,06 M PENDLE", "11.06M PENDLE", "30,8 M PENDLE", "30.8M PENDLE", "3 signatures sur 5", p["creation"]["tx"])

    def test_usual(self):
        """Pénalités : tout est brûlé. Frais de sortie : un tiers brûlé, un tiers aux USUALx, un tiers aux USUAL Star."""
        for c in self.p["usual"]["collectes"]:
            tiers = c["frais_de_sortie_usualx"] / 3
            self.assertAlmostEqual(c["brules"], c["penalites_de_deblocage"] + tiers, delta=30)
            self.assertAlmostEqual(c["vers_usualx"], tiers, delta=30)
            self.assertAlmostEqual(c["vers_usual_star"], tiers, delta=30)
        self.assertEqual(round(sum(c["penalites_de_deblocage"] for c in self.p["usual"]["collectes"]) / 1e6), 12)
        self.cite("usual", "12 M USUAL", "12M USUAL")

    def test_layerzero(self):
        self.assertTrue(self.p["layerzero"]["est_un_transfert_oft"])
        self.assertEqual(round(self.p["layerzero"]["zro"] / 1e6, 2), 0.98)
        self.cite("layerzero", "0,98 M ZRO", "0.98M ZRO")

    def test_kinetiq(self):
        p = self.p["kinetiq"]
        self.assertEqual([s["kntq"] for s in p["sorties"]], [40e6, 31.5e6])
        self.assertEqual(p["portefeuilles_du_projet"]["equipe"], 235e6)
        self.assertEqual((round(p["total_portefeuilles"] / 1e6), round(p["assistance_fund"] / 1e6, 2)), (528, 7.73))
        self.assertEqual((p["investisseurs_avant"]["kntq"], round(p["portefeuilles_du_projet"]["investisseurs"] / 1e6, 1)), (75e6, 0.4))
        self.assertEqual(round((40e6 - p["sorties"][0]["solde_du_destinataire"]) / 1e6, 1), 3.3)
        self.cite("kinetiq", "75 M à 0,4 M KNTQ", "75M to 0.4M KNTQ", "528 M KNTQ", "528M KNTQ", "71,5 M", "71.5M", "7,73 M", "7.73M")

    def test_extended(self):
        p = self.p["extended"]
        self.assertEqual([b["xten"] for b in p["burns"]], [4.2e6, 3.4e6, 2.2e6])
        self.assertAlmostEqual(p["total_brule"], 9.8e6)
        self.cite("extended", "9,8 M XTEN", "9.8M XTEN", *(b["tx"] for b in p["burns"]))

    def test_render_et_uniswap_sur_un_an(self):
        an, mois = self.p["render"]["365_jours"], self.p["render"]["30_jours"]
        self.assertGreaterEqual(an["jours"], 364)
        self.assertEqual((round(an["render"] / 1e6, 1), round(an["render"] / 5.9e6, 1)), (2.2, 0.4))
        self.assertEqual(round(mois["render"] / 1e6, 2), 0.84)
        self.cite("render", "2,2 M RENDER", "2.2M RENDER", "0,84 M RENDER", "0.84M RENDER")
        u = self.p["uniswap"]
        brules = u["adresse_de_burn"] - u["depart_un_an"]["adresse_de_burn"]
        self.assertEqual((round(brules / 1e6, 1), round(brules / 20e6, 1)), (16.5, 0.8))
        self.cite("uniswap", "16,5 M UNI", "16.5M UNI")

    def test_offres_burns_et_reserves(self):
        def millions(projet, cle, decimales=1):
            return round(self.p[projet][cle] / 1e6, decimales)
        self.assertEqual(millions("pancakeswap", "adresse_de_burn", 0), 5882)
        self.cite("pancakeswap", "5 882 M CAKE", "5,882M CAKE")
        self.assertEqual(millions("hyperliquid", "assistance_fund", 2), 50.68)
        self.cite("hyperliquid", "50,68 M HYPE", "50.68M HYPE")
        self.assertEqual(round(self.p["pump-fun"]["brules"] / 1e9, 1), 185.6)
        self.cite("pump-fun", "185,6 Md PUMP", "185.6B PUMP", "18,6 %", "18.6%")
        self.assertEqual(millions("aero", "offre_totale", 0), 2187)
        self.cite("aero", "2 187 M AERO", "2,187M AERO")
        self.assertEqual((millions("uniswap", "adresse_de_burn"), millions("uniswap", "tresorerie")), (116.5, 262.3))
        self.assertEqual({v["etat"] for v in self.p["uniswap"]["votes"].values()}, {"exécutée"})
        self.cite("uniswap", "116,5 M UNI", "116.5M UNI", "262,3 M UNI", "262.3M UNI")
        self.assertEqual(millions("chainlink", "reserve", 2), 7.65)
        self.cite("chainlink", "7,65 M LINK", "7.65M LINK")
        self.assertEqual(millions("aster", "adresse_de_burn"), 277.7)
        self.cite("aster", "277,7 M ASTER", "277.7M ASTER")
        # Lighter en dernier : sa fiche a été relue depuis, le test s'arrête là.
        self.assertEqual(self.p["lighter"]["adresse_de_burn"], 18090720)
        self.cite("lighter", "18 090 720 LIT", "18,090,720 LIT")

    def test_portefeuilles_kinetiq_identiques_a_la_mesure_de_circulation(self):
        import circulation_kinetiq
        self.assertEqual(r.KINETIQ, circulation_kinetiq.EXCLUS)


if __name__ == "__main__":
    unittest.main()
