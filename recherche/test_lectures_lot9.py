import json
import unittest

import lectures_lot9 as l


class TestLecturesLot9(unittest.TestCase):
    """Les chiffres cités dans fiches.json et notes_e21_saisie.json, refaits depuis lectures_lot9.json."""
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(l.FICHIER.read_text(encoding="utf-8"))
        cls.notes = json.loads((l.pilote.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["notes"]
        cls.regles = l.pilote.lire(l.pilote.ICI / "pilote_v3_retenu.json")

    def test_constats_recopies(self):
        for ident, constat in l.CONSTATS.items():
            self.assertLessEqual(json.loads(json.dumps(constat)).items(), self.d[ident].items(), ident)

    def test_metronome(self):
        m, note = self.d["metronome"], self.notes["metronome"]
        self.assertEqual((len(m["met_verses"]), round(sum(m["met_verses"].values()) / 1e6, 2)), (12, 1.45))
        self.assertAlmostEqual(sum(m["defillama_reverse_par_mois"].values()), note["retenu_usd"]["365j"], delta=10)
        self.assertAlmostEqual(sum(m["defillama_revenus_par_mois"].values()), note["revenus_usd"]["365j"], delta=50)
        reverse, echange = m["defillama_reverse_par_mois"], m["defillama_commissions_echange_par_mois"]
        self.assertEqual([round(reverse[f"2026-{x}"] / 1e6, 2) for x in ("05", "06", "07", "12")], [0.11, 0.11, 0.11, 0.03])
        self.assertEqual((round(sum(echange.values()) / 1e6, 2), round(sum(echange.values()) / note["revenus_usd"]["365j"] * 100)), (6.66, 85))
        self.assertEqual((round(echange["2026-07"] / 1e6, 2), round(sum(echange[f"2026-{x}"] for x in ("08", "09", "10", "11")) / 1e6, 2)), (0.29, 0.06))
        self.assertEqual(round(echange["2026-12"] / 1e6, 2), 0.08)
        soldes = m["soldes_met"]["2026-12-15"]
        self.assertEqual([round(v / 1e6, 2) for v in soldes.values()], [5.05, 0.39, 2.48])
        avant, apres = m["decembre"]["circulation_coingecko"].values()
        self.assertEqual(avant - apres, m["decembre"]["met_vers_tresorerie"])

    def test_kittenswap(self):
        k, note = self.d["kittenswap"], self.notes["kittenswap"]
        self.assertEqual(k["usd_365j"], sum(k["usd_par_mois"].values()))
        self.assertAlmostEqual(k["usd_365j"], sum(k["usd_par_token"].values()), delta=10)
        toutes, algebra = (sum(k["defillama_reverse_par_mois"][s].values()) for s in ("kittenswap-finance", "kittenswap-algebra"))
        self.assertAlmostEqual(toutes, note["retenu_usd"]["365j"], delta=10)
        self.assertEqual([round(v / 1e6, 2) for v in (k["usd_365j"], algebra, toutes, toutes - algebra)], [0.65, 0.66, 0.69, 0.03])
        self.assertEqual(round((note["revenus_usd"]["365j"] - toutes) / 1e6, 2), 0.01)
        mois = k["defillama_reverse_par_mois"]["kittenswap-finance"]
        self.assertEqual((round(mois["2026-06"] / 1e6, 2), round(mois["2026-11"] / 1e6, 2)), (0.17, 0.02))
        self.assertEqual(round((l.pilote.lire(l.pilote.RESULTATS)["projets"]["kittenswap"]["defillama"]["kittenswap-finance"]["Fees"]["365j"]["somme"]
                                - note["revenus_usd"]["365j"]) / 1e6, 1), 0.2)
        self.votes_du_projet("kittenswap", [11, 26], (10, 29), 76)

    def votes_du_projet(self, ident, aux_deux_dates, bornes, note_sans_le_projet):
        """Votes de la trésorerie cités, et note si sa part (estimée d'après ses votes, mois par mois) était déduite."""
        o = self.d[ident]
        parts = {d: v["part"] for d, v in o["votes_de_la_tresorerie"].items()}
        for v in o["votes_de_la_tresorerie"].values():
            self.assertAlmostEqual((v.get("votes") or v["direct"] + v["par_AutoVault"]) / v["votes_total"], v["part"], places=3)
        jours = sorted(parts)
        self.assertEqual((jours[0], jours[-1], len(jours)), ("2025-12-16", self.d["date_fin"], 14))
        self.assertEqual([round(parts[j] * 100) for j in (jours[0], jours[-1])], aux_deux_dates)
        self.assertEqual((round(min(parts.values()) * 100), round(max(parts.values()) * 100)), bornes)
        self.assertEqual(o["part_du_projet"], l.part_du_projet(o["usd_par_mois"], parts))
        self.assertEqual(round(self.notes[ident]["score"] * (1 - o["part_du_projet"])), note_sans_le_projet)

    def test_part_du_projet(self):
        self.assertEqual(l.part_du_projet({"2026-01": 100, "2026-02": 300}, {"2026-01-10": 0, "2026-02-01": 0.2, "2026-02-20": 0.4}), 0.25)
        with self.assertRaisesRegex(ValueError, "début et à la fin"):
            l.part_du_projet({"2026-01": 100}, {"2026-01-10": 0})

    def test_blackhole(self):
        b, note = self.d["blackhole"], self.notes["blackhole"]
        self.assertEqual((sum(b["versements_usd"].values()), len(b["versements_usd"]), len(b["par_token_usd"])), (40271, 4, 6))
        self.assertAlmostEqual(sum(b["par_token_usd"].values()), 40271, delta=3)
        mois = b["defillama_reverse_par_mois"]
        self.assertAlmostEqual(sum(mois.values()), note["retenu_usd"]["365j"], delta=10)
        self.assertEqual((round(mois["2026-01"] / 1e6, 2), round(mois["2026-11"] / 1e6, 2)), (1.16, 0.06))
        self.assertEqual(round(b["black_detruits_supermassive"] / 1e6), 1014)

    def test_shadow_double_compte(self):
        """La règle « manuel » vient de montants_retenus() ; le double s'arrête au 11/08/2026."""
        s, note, regle = self.d["shadow-exchange"], self.notes["shadow-exchange"], self.regles["projets"]["shadow-exchange"]
        r = s["montants_retenus"]
        for periode in ("365j", "90j", "30j"):
            self.assertAlmostEqual(regle[f"retenu_{periode}"], r[periode]["retenu"], delta=1)
        self.assertAlmostEqual(regle["exclu_365j"], r["365j"]["double"], delta=1)
        self.assertEqual((r["dernier_jour_double"], r["90j"]["double"], r["30j"]["double"]), ("2026-08-11", 0, 0))
        self.assertEqual([round(v / 1e6, 2) for v in (s["usd_365j"], note["exclu_usd"])], [0.56, 0.44])
        # pools concentrées, du 16/12/2025 au 31/07/2026 : lu on-chain, frais puis « incitations » de DefiLlama
        clmm = s["defillama_pools_concentrees"]
        jusque_juillet = lambda mois: round(sum(v for m, v in mois.items() if m <= "2026-07") / 1e6, 2)
        self.assertEqual([jusque_juillet(x) for x in (s["usd_par_mois"], clmm["Token Swap Fees To Holders"], clmm[l.DOUBLE])], [0.41, 0.38, 0.40])

    def test_shadow_votes(self):
        self.votes_du_projet("shadow-exchange", [44, 40], (40, 44), 39)

    def test_montants_retenus(self):
        jours = {"2026-12-14": {"a": 1, l.DOUBLE: 5}, "2026-12-15": {"a": 2}, "2026-10-01": {"a": 4, l.DOUBLE: 1}}
        r = l.montants_retenus(jours, l.date(2026, 12, 15))
        self.assertEqual((r["30j"], r["365j"], r["dernier_jour_double"]),
                         ({"retenu": 3, "double": 5}, {"retenu": 7, "double": 6}, "2026-12-14"))

    def test_vvs(self):
        v = self.d["vvs-finance"]
        lu, theorie = sum(v["usd_par_mois"].values()), sum(v["defillama_usd_par_mois"].values())
        self.assertAlmostEqual(lu, 85114, delta=2)
        self.assertEqual((theorie, round((1 - lu / theorie) * 100)), (117227, 27))
        self.assertEqual((round(v["vvs_verses_xvvs"] / 1e9, 1), [round(x, 2) for x in v["vvs_par_xvvs"].values()]), (115.8, [1.49, 1.53]))
        self.assertEqual([round(x / 1e9) for x in (v["contrat_equipe"]["vvs"], v["contrat_recompenses"]["vvs"], v["xvvs"]["vvs"])], [20398, 15261, 4229])
        points = l.pilote.lire(l.pilote.RESULTATS)["projets"]["vvs-finance"]
        self.assertEqual(round((1 - points["circulation_retenue"]["fin"] / v["offre_hors_adresse_de_burn"]) * 100), 54)
        self.assertEqual((round(points["score_E21"], 1), round(points["score_E21"] * lu / theorie)), (68.5, 50))
        self.assertEqual(int(v["offre_hors_adresse_de_burn"] / 1e9), 95109)
        self.assertEqual((self.notes["vvs-finance"]["statut"], self.notes["vvs-finance"]["score"]), ("hors_notation", None))

    def test_stake_dao(self):
        s = self.d["stake-dao"]
        total = lambda cle: sum(m[cle] for m in s["rapports_milliers_usd"].values()) / 1000
        defillama = lambda cle: sum(s[cle][m] for m in s["rapports_milliers_usd"]) / 1e6
        self.assertEqual((len(s["rapports_milliers_usd"]), [round(total(c), 2) for c in ("commissions", "votemarket", "versements")]), (6, [0.52, 0.26, 0.19]))
        self.assertEqual((round(total("commissions") + total("versements"), 2), round(defillama("defillama_revenus_par_mois"), 2)), (0.71, 0.47))
        self.assertEqual(round(defillama("defillama_versements_par_mois"), 2), 0.19)
        self.assertEqual(round(total("versements") / (total("commissions") + total("versements")) * 100), 27)
        self.assertEqual(round(sum(s["defillama_incitations_par_mois"].values()) / 1e6, 2), 0.12)
        self.assertEqual(min(m for m, v in s["defillama_incitations_par_mois"].items() if v), "2026-01")
        self.assertEqual([m for m, x in s["rapports_milliers_usd"].items() if x["rachats"]], ["2026-06", "2026-07", "2026-08"])
        self.assertEqual([round(v / 1e6, 1) for v in s["soldes_sdt_2026-12-15"].values()], [70.6, 42.5, 5.1])
        self.assertEqual((self.notes["stake-dao"]["statut"], self.notes["stake-dao"]["score"]), ("hors_notation", None))


if __name__ == "__main__":
    unittest.main()
