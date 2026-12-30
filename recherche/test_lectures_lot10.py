import json
import unittest

import lectures_lot10 as l

pilote = l.pilote


class TestLecturesLot10(unittest.TestCase):
    """Les chiffres cités dans fiches.json et notes_e21_saisie.json, refaits depuis lectures_lot10.json."""
    @classmethod
    def setUpClass(cls):
        cls.d = pilote.lire(l.FICHIER)
        cls.notes = json.loads((pilote.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["notes"]
        cls.regles = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]

    def test_constats_recopies(self):
        for ident, constat in l.CONSTATS.items():
            self.assertEqual(json.loads(json.dumps(constat)), self.d[ident], ident)

    def test_quickswap(self):
        q = self.d["quickswap"]
        usd = q["defillama_usd"]
        self.assertEqual((round(usd["reverses"] / usd["revenus"] * 100), round(q["usd_brules"] / usd["revenus"] * 100)), (70, 21))
        annee = pilote.lire(pilote.RESULTATS)["projets"]["quickswap"]["defillama"]["quickswap"]
        part = {n: annee["HoldersRevenue"][n]["somme"] / annee["Revenue"][n]["somme"] for n in ("365j", "90j")}
        self.assertEqual((round(part["90j"] * 100), round(part["365j"] * 100)), (70, 77))  # 80 % jusqu'au 06/07/2026, 70 % depuis
        rachetes = [q["quick_brules"], q["quick_vers_la_tresorerie"], q["quick_vers_un_autre_portefeuille"]]
        self.assertEqual([round(v / sum(rachetes) * 100) for v in rachetes], [80, 13, 8])
        self.assertEqual(round(q["adresse_de_burn_quick"]["2026-12-30"] / 1e6), 155)
        self.assertEqual((l.date.fromisoformat(q["au"]) - l.date.fromisoformat(q["du"])).days + 1, 39)

    def test_minswap(self):
        """Note indicative avec les 16 jours manquants, à 0,363 $ l'ADA (moyenne du 16 au 31/12/2025, bougies Hyperliquid)."""
        m, p = self.d["minswap"]["manquant"], pilote.lire(pilote.RESULTATS)["projets"]["minswap"]
        revenus, reverses = (p["defillama"]["minswap"][k]["365j"]["somme"] for k in ("Revenue", "HoldersRevenue"))
        self.assertEqual((round(revenus / 1e6, 2), round(reverses / 1e6, 2)), (0.85, 0.46))
        self.assertEqual(round((reverses + m["reverses_ada"] * 0.363) / (revenus + m["revenus_ada"] * 0.363) * 100), 56)

    def test_rocket_pool(self):
        r, note = self.d["rocket-pool"], self.notes["rocket-pool"]
        dans = [v for v in r["versements"] if v["date"] <= self.d["date_fin"]]
        self.assertEqual((len(dans), dans[0]["date"], dans[-1]["date"], round(r["eth_verses"], 1)), (6, "2026-07-02", "2026-11-19", 52.8))
        self.assertEqual({v["date"]: round(v["eth"], 1) for v in dans if v["date"] in ("2026-09-24", "2026-10-22")}, {"2026-09-24": 22.2, "2026-10-22": 8.4})
        self.assertEqual((r["versements"][-1]["date"], round(r["versements"][-1]["eth"], 2), round(r["eth_en_attente_a_la_fin"], 2)), ("2026-12-17", 11.15, 11.15))
        # un seul jour oublié par DefiLlama : ajouté aux revenus et, pas encore versé, au montant exclu
        regle, (trou,) = self.regles["rocket-pool"], r["trous"]
        oublie = round(trou["usd"] - trou["defillama"], 2)
        self.assertEqual([(e["date"], e["montant"]) for e in regle["revenus_oublies"]], [(trou["date"], oublie)])
        self.assertEqual([(e["montant"], e["dans_holders_revenue"]) for e in regle["exclusions"]], [(r["a_verser_usd"], True), (oublie, False)])
        self.assertAlmostEqual(note["exclu_usd"], r["a_verser_usd"] + oublie, places=2)
        self.assertAlmostEqual(note["revenus_usd"]["365j"], r["defillama_usd"] + oublie, delta=1)
        self.assertLess(abs(note["revenus_usd"]["365j"] / r["lu_usd"] - 1), 0.001)
        # 11,15 ETH valent bien le montant exclu (ETH entre 1 360 et 1 770 $ du 19/11 au 15/12/2026)
        self.assertTrue(1500 < note["exclu_usd"] / r["eth_en_attente_a_la_fin"] < 1600)
        self.assertEqual(round((1 - r["a_verser_usd"] / r["defillama_usd"]) * note["facteur_dilution"] * 100, 1), 85.4)  # sans le jour oublié
        self.assertEqual(str(l.livepeer.pilote.score(1, note["facteur_dilution"]))[:5], "95.25")
        self.assertEqual({k: round(v / 1e6, 2) for k, v in r["rpl_stakes"].items()}, {"megapools": 3.67, "ancien_modele": 4.60})

    def test_trous(self):
        jours = [{"usd": 1000, "defillama": 1045}, {"usd": 1000, "defillama": 930}, {"usd": 50, "defillama": 0}, {"usd": 3618, "defillama": 3}]
        self.assertEqual(l.trous(jours), [jours[1], jours[3]])

    def test_a_verser(self):
        self.assertEqual(l.a_verser({"2026-11-18": 5, "2026-11-19": 7, "2026-11-20": 10, "2026-12-15": 2.5}, "2026-11-19", 0.01, 2000), 32.5)

    def test_beefy(self):
        b, note = self.d["beefy"], self.notes["beefy"]
        jours = sorted(b["versements_eth"])
        self.assertEqual((len(jours), jours[0], jours[-1], round(sum(b["versements_eth"].values()))), (52, "2025-12-19", "2026-12-11", 199))
        self.assertEqual((round(b["usd_365j"] / 1e6, 2), round(note["retenu_usd"]["365j"] / 1e6, 2)), (0.43, 0.38))
        self.assertEqual(b["part_tresorerie_pour_mille"], {"debut": 640, "fin": 640})
        self.assertEqual(b["soldes_bifi"], {"stakes": 68712, "tresorerie": 1512})

    def test_versements(self):
        """Débit × durée − ce qui restait à distribuer du versement d'avant."""
        semaine, eth = l.SEMAINE, l.UNITE
        debit = eth // semaine
        lectures = [(0, 10 * semaine, semaine, 0, debit), (0, 10 * semaine, semaine, 0, debit), (0, 10 * semaine + semaine // 2, semaine, 0, 2 * debit)]
        (jour, montant), = l.versements(lectures)
        self.assertAlmostEqual(montant, 2 - 0.5, places=6)

    def test_topaz(self):
        t, note = self.d["topaz"], self.notes["topaz"]
        par_mois = t["defillama_par_mois"]
        frais, incitations = (sum(par_mois[k].values()) for k in ("Swap Fees To veTOPAZ voters", "Bribes To veTOPAZ voters"))
        self.assertAlmostEqual(frais + incitations, note["retenu_usd"]["365j"], delta=10)
        self.assertEqual((round(note["retenu_usd"]["365j"] / 1e6, 2), round(incitations / 1e6, 2)), (0.43, 0.07))
        self.assertEqual(round((t["verse_usd"]["frais"] + t["verse_usd"]["estime"]) / 1e6, 2), 0.33)
        self.assertGreater(t["incitations_en_TOPAZ_usd"] / t["verse_usd"]["incitations"], 0.95)
        self.assertEqual([round(par_mois["Swap Fees To veTOPAZ voters"][m] / 1e6, 2) for m in ("2026-09", "2026-11")], [0.09, 0.04])
        lignes = {x["date"]: x for x in t["circulation"]}
        depart, fin = lignes["2026-05-18"], lignes[self.d["date_fin"]]
        self.assertEqual((depart["circulation"], round(fin["offre"] / 1e6), round(fin["bloques"] / 1e6), round(fin["bloques"] / fin["offre"] * 100)), (50000000, 1067, 943, 88))
        self.assertEqual((round(depart["part_du_projet"] * 100), round(fin["part_du_projet"] * 100)), (22, 13))
        self.assertEqual((note["circulation"]["date_debut"], note["circulation"]["debut"]), ("2026-05-18", depart["circulation"]))
        self.assertEqual(round(note["taux"]["365j"] * lignes["2026-06-19"]["coingecko"] / note["circulation"]["fin"] * 100, 1), 52.8)
        self.assertEqual(round(note["score"] * (1 - t["part_du_projet"])), 31)
        # tokens bloqués dans deux autres contrats, comptés en circulation par CoinGecko
        self.assertEqual(round((note["circulation"]["fin"] - fin["circulation"]) / 1e6), 11)
        self.assertEqual(round(depart["circulation"] / fin["circulation"] * 100), 40)
        for j in ("2026-06-19", "2026-06-25", "2026-07-02"):  # avant que des tokens bloqués soient aussi comptés en circulation
            self.assertLess(abs(lignes[j]["circulation"] / lignes[j]["coingecko"] - 1), 0.0005, j)
        aujourdhui = t["offre_aujourdhui"]
        self.assertLess(abs(aujourdhui["calculee"] / aujourdhui["lue"] - 1), 0.0005)

    def test_sauts_de_topaz(self):
        """Chaque saut CoinGecko est retrouvé on-chain, dans le même sens et à 3,5 M près. Deux exceptions de date : celui du
        19/11/2026 est publié un jour trop tôt, celui du 06/07 deux jours trop tard (blocage du 04/07)."""
        sauts = {x["date"]: x for x in self.d["topaz"]["sauts_coingecko"]}
        self.assertEqual(len(sauts), 53)
        for j, x in sauts.items():
            if j not in ("2026-07-06", "2026-11-19"):
                self.assertGreater(x["coingecko"] * x["lu"], 0, j)
                self.assertLess(abs(x["coingecko"] - x["lu"]), 3.5e6, j)

    def test_creations_de_topaz(self):
        """10 M la première semaine, +3 % par semaine jusqu'à la 15e, puis −1 % ; l'équipe reçoit 5 % du total créé."""
        cree = list(l.creations({k: 0 for k in range(17)}).values())
        self.assertAlmostEqual(cree[0] * 0.95, 1e7)
        self.assertAlmostEqual(cree[14] / cree[13], 1.03)
        self.assertAlmostEqual(cree[15] / cree[14], 0.99)

    def test_offre_de_livepeer(self):
        o = {x["date"]: x for x in self.d["livepeer"]["offre"]}
        for j in ("2025-12-15", "2026-02-12", "2026-12-06", "2026-12-15"):
            self.assertLess(abs(o[j]["offre"] / o[j]["coingecko"] - 1), 0.001, j)
        self.assertEqual({o[j]["coingecko"] for j in ("2026-02-12", "2026-06-01", "2026-10-01")}, {49688955})
        self.assertEqual([round(o[j]["offre"] / 1e6, 1) for j in ("2025-12-15", "2026-12-06", "2026-12-15")], [47.6, 59.7, 60.0])
        self.assertEqual(round((o["2026-12-15"]["offre"] / o["2025-12-15"]["offre"] - 1) * 100), 26)
        self.assertEqual(round(self.d["livepeer"]["stakes"]["lpt"] / 1e6, 1), 30.1)


if __name__ == "__main__":
    unittest.main()
