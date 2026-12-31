"""Tests de mesures_regles.py (sans réseau)."""
import unittest

import mesures_regles as m
import pilote_v3 as pilote


class Calculs(unittest.TestCase):
    def test_bornes_de_la_fenetre(self):
        jours = m.bornes("2026-12-15")
        self.assertEqual((jours[0], jours[1], jours[-2], jours[-1], len(jours)), ("2025-12-16", "2026-01-01", "2026-12-01", "2026-12-16", 14))

    def test_commission_rocket(self):
        # 100 ETH confiés rapportent 3 ETH : 0,36 à l'opérateur, 2,64 aux rETH
        com, rpl = m.commission_rocket({"gain_reth_eth": 2.64, "anciens_eth": 100, "commission_anciens": 0.12, "nouveaux_eth": 0})
        self.assertAlmostEqual(com, 0.36)
        self.assertEqual(rpl, 0)
        com, rpl = m.commission_rocket({"gain_reth_eth": 2.58, "anciens_eth": 0, "commission_anciens": 0, "nouveaux_eth": 100})
        self.assertAlmostEqual((com, rpl)[0], 0.15)
        self.assertAlmostEqual(rpl, 0.27)

    def test_partage_noeuds(self):
        noeud = {"node_operator_address": "a", "bond_providers": {"node_operator_fee": "2000", "providers": [
            {"bond_address": "a", "bond": str(20 * 10 ** 8)}, {"bond_address": "b", "bond": str(80 * 10 ** 8)}]}}
        r = m.partage_noeuds([noeud])
        self.assertAlmostEqual(r["part_detenteurs"], 0.84)
        self.assertAlmostEqual(r["part_commission"], 0.16)
        self.assertAlmostEqual(r["dont_rune_des_operateurs"], 0.2)
        with self.assertRaises(ValueError):
            m.partage_noeuds([])

    def test_part_ponderee(self):
        releves = [{"date": "2026-01-01", "part_du_projet": 1.0}, {"date": "2026-02-01", "part_du_projet": 0.0}]
        self.assertAlmostEqual(m.part_ponderee(releves, {"2026-01-15": 30, "2026-02-01": 70}), 0.3)

    def test_jeudis(self):
        jours = m.jeudis("2026-12-15")
        self.assertEqual((jours[0], jours[-1], len(jours)), ("2025-12-18", "2026-12-10", 52))

    def test_creations_sans_doublon(self):
        e = {"transactionHash": "0x1", "logIndex": "0x0", "topics": ["", "", "0x" + "0" * 24 + "ab" * 20], "data": hex(5 * 10 ** 18)}
        self.assertEqual(m.resumer_creations([e, e]), {"0x" + "ab" * 20: 5})

    def test_appel_groupe(self):
        donnees = m.coder([("0x" + "11" * 20, "0x12345678" + "00" * 32), ("0x" + "22" * 20, "0x87654321")])
        self.assertEqual((len(donnees) - 10) % 64, 0)
        mots = [donnees[10 + 64 * i:74 + 64 * i] for i in range((len(donnees) - 10) // 64)]
        self.assertEqual([int(x, 16) for x in mots[:4]], [32, 2, 64, 64 + 32 * 6])
        reponse = "0x" + "".join(m.mot(v) for v in (32, 2, 64, 64 + 128, 1, 64, 32, 7, 0, 64, 0))
        self.assertEqual(m.decoder(reponse), [7, None])


class Resultats(unittest.TestCase):
    def setUp(self):
        self.objet = pilote.lire(m.FICHIER)

    def test_fenetre(self):
        self.assertEqual(self.objet["date_fin"], pilote.lire(pilote.RESULTATS)["date_fin"])

    def test_rocket_pool_refait(self):
        r = self.objet["mesures"]["rocket-pool"]
        self.assertAlmostEqual(sum(m.commission_rocket(x)[0] for x in r["mois"]), r["commission_operateurs_eth"])
        self.assertEqual(len(r["mois"]), 13)

    def test_nest_refait(self):
        for x in self.objet["mesures"]["nest"]["releves"]:
            projet = sum(x["veNEST_du_projet"].values())
            self.assertAlmostEqual(x["aux_detenteurs"], x["offre_totale"] - x["NEST_libres_du_projet"] - projet, places=0)
            self.assertAlmostEqual(x["part_du_projet"], projet / x["veNEST"])

    def test_nest_verrou_depose_dans_le_coffre(self):
        fonds = [x["veNEST_du_projet"]["fonds_assistance"] for x in self.objet["mesures"]["nest"]["releves"]]
        self.assertGreater(fonds[-1], 130e6)  # déposé le 08/09/2026 dans le HYPE Engine Vault, toujours au projet

    def test_nest_retrouve_la_circulation_du_depot(self):
        ancienne = pilote.lire(pilote.ICI / "circulation_nest.json")["lectures"][0]
        premier = self.objet["mesures"]["nest"]["releves"][0]
        self.assertLess(abs(premier["offre_totale"] / (int(ancienne["offre_totale"]) / 1e18) - 1), 0.01)

    def test_parts_thorchain(self):
        t = self.objet["mesures"]["thorchain"]
        self.assertAlmostEqual(t["part_detenteurs"] + t["part_commission"], 1)


if __name__ == "__main__":
    unittest.main()
