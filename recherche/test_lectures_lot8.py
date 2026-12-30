import json
import unittest

import lectures_lot8 as l


class TestLecturesLot8(unittest.TestCase):
    """Les chiffres cités dans fiches.json et notes_e21_saisie.json, refaits depuis lectures_lot8.json."""
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(l.FICHIER.read_text(encoding="utf-8"))
        cls.notes = json.loads((l.pilote.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["notes"]

    def test_yearn_revenus(self):
        y = self.d["yearn"]
        closes = [b for b in y["periodes_budgetaires"] if b["revenus_usd"]]
        self.assertEqual((closes[0]["du"], closes[-1]["au"], len(closes)), ("2025-11-13", "2026-10-14", 4))
        total = lambda cle: sum(b[cle] for b in closes)
        self.assertEqual([round(total(c) / 1e6, 2) for c in ("revenus_usd", "revenus_defillama_usd", "couts_usd")],
                         [2.43, 0.60, 3.78])
        self.assertEqual(y["periodes_budgetaires"][4]["revenus_usd"], 0)
        self.assertEqual((l.date.fromisoformat(self.d["date_fin"]) - l.date(2026, 10, 14)).days, 62)

    def test_yearn_versements(self):
        y = self.d["yearn"]
        self.assertEqual(y["partage_pct"], {"stYFI": 80, "tresorerie": 10, "yETH": 10})
        self.assertEqual(l.part_versee(y["periodes_de_14_jours"], y["periodes_budgetaires"]), y["part_versee"])
        self.assertTrue(all(0.80 <= p <= 0.815 for p in y["part_versee"]), y["part_versee"])
        avant = y["periodes_de_14_jours"][:22]  # du 05/02 au 09/12/2026
        self.assertEqual((avant[0]["debut"], y["periodes_de_14_jours"][22]["debut"]), ("2026-02-05", "2026-12-10"))
        self.assertEqual(round(sum(e["usd"] for e in avant) / 1e6, 2), 1.82)

    def test_origin_versements(self):
        o = self.d["origin-protocol"]
        prix = {str(l.date(2025, 12, 16) + l.timedelta(i)): 1.0 for i in range(365)}
        self.assertEqual([x["ogn"] for x in l.versements(o["releves"], prix, {})], [x["ogn"] for x in o["versements"]])
        self.assertEqual((o["versements"][0]["du"], o["versements"][-1]["au"]), ("2025-12-16", self.d["date_fin"]))
        self.assertEqual((round(o["ogn_365j"] / 1e6, 1), round(o["usd_365j"] / 1e6, 2)), (75.2, 1.75))
        semaines = o["versements"][:52]  # le 365e jour est à part
        self.assertTrue(all(x["usd"] > x["revenus_defillama_usd"] for x in semaines))
        self.assertEqual(round(self.notes["origin-protocol"]["revenus_usd"]["365j"] / 1e6, 2), 0.69)

    def test_origin_part_du_projet(self):
        """88 % des versements vont aux coffres liés au projet ; note si seuls les autres stakers comptaient."""
        o = self.d["origin-protocol"]
        c = o["coffres_lies"]
        self.assertEqual({x["adresse"]: x["signataires_communs"] for x in c["coffres"]}, l.COFFRES_LIES)
        for x in c["coffres"]:
            self.assertEqual(l.recu(o["versements"], c["dates"], x["parts"]), (x["ogn"], x["usd"]))
        self.assertEqual((len(c["coffres"]), round(c["ogn_365j"] / o["ogn_365j"] * 100)), (10, 88))
        self.assertEqual(round(c["coffres"][0]["ogn"] / o["ogn_365j"] * 100), 32)
        autres, note = o["usd_365j"] - c["usd_365j"], self.notes["origin-protocol"]
        self.assertEqual(round(autres / 1e6, 2), 0.21)
        part = autres / note["revenus_usd"]["365j"]
        self.assertEqual((round(part * 100), round(part * note["facteur_dilution"] * 100)), (30, 26))

    def test_origin_octobre(self):
        o = self.d["origin-protocol"]["octobre_2026"]
        self.assertEqual(round(sum(x["ogn"] for x in o["sorties"]) / 1e6, 1), 61.5)
        self.assertEqual((len(o["sorties"]), len({x["de"] for x in o["sorties"]})), (8, 4))
        self.assertTrue({x["de"] for x in o["sorties"]} < set(l.COFFRES_LIES))
        self.assertEqual((o["sorties"][0]["date"], o["sorties"][-1]["date"]), ("2026-10-08", "2026-10-10"))
        self.assertTrue(all(x["date"] <= x["jour_coingecko"] for x in o["sorties"]))
        c = list(o["circulation_coingecko"].values())
        self.assertEqual(round((c[-1] - c[0]) / 1e6, 1), 63.8)
        for jour, avant, apres in zip(list(o["circulation_coingecko"])[1:], c, c[1:]):
            sorties = sum(x["ogn"] for x in o["sorties"] if x["jour_coingecko"] == jour)
            self.assertLess(abs(apres - avant - sorties), 2.5e6, jour)

    def test_metaplex(self):
        m = self.d["metaplex"]
        self.assertEqual(round(sum(m["sorties_mplx"].values()) / 1e6, 1), 9.1)
        self.assertEqual(sum(m["retour_mplx"].values()), 640000)
        self.assertEqual(m["conseil"]["jetons"] * m["conseil"]["seuil_pct"] / 100, 3)
        d = m["detenteurs"]
        self.assertEqual(1e9 * d["poids_maximal_pct_offre"] / 100 * d["seuil_pct"] / 100, 60e6)
        self.assertEqual((m["vote_secondes"] / 86400, m["delai_execution_secondes"]), (5, 0))

    def test_chainflip(self):
        """Frais du 21/11/2026 pas encore brûlés : offre inchangée jusqu'à la fin de la période."""
        o = self.d["chainflip"]["offre_flip"]
        self.assertEqual(o["2026-11-21"], o[self.d["date_fin"]])
        self.assertEqual([o["2026-09-14"] - o["2026-09-13"], o["2026-09-15"] - o["2026-09-14"]], [9430, 9434])
        self.assertEqual(self.notes["chainflip"]["exclu_usd"], 13136)

    def test_nexus_mutual(self):
        avant, apres = self.d["nexus-mutual"]["nxm_existants"].values()
        self.assertEqual((avant, apres, round((1 - apres / avant) * 100)), (1904813, 1497367, 21))


if __name__ == "__main__":
    unittest.main()
