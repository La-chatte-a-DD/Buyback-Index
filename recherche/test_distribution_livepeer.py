import json
import unittest
from datetime import date

import distribution_livepeer as d

pilote = d.pilote


class TestDistributionLivepeer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = pilote.lire(d.SORTIE)
        cls.jours = pilote.lire(d.ECHANTILLON)["jours"]
        cls.note = json.loads((pilote.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["notes"]["livepeer"]

    def test_partages(self):
        """Compteur de frais : +0,02 pour 1 ETH partagé entre 100 LPT quand le compteur de récompenses vaut 2 ; 0 = round sans mise à jour."""
        un, eth = d.UN, 10 ** 18
        lus = {10: (100 * eth, un * 2, un // 100), 11: (0, 0, 0), 12: (100 * eth, un * 3, un // 100 * 3), 13: (100 * eth, un * 3, un // 100 * 6)}
        partages = d.partages(lus)
        self.assertEqual(sorted(partages), [10, 12, 13])
        self.assertAlmostEqual(partages[12], 1)      # 0,02 × 100 ÷ 2
        self.assertAlmostEqual(partages[13], 1)      # 0,03 × 100 ÷ 3

    def test_montants_de_la_regle(self):
        """Montants recopiés dans pilote_v3_retenu.json, refaits depuis le détail par jour."""
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["livepeer"]
        self.assertEqual(self.o["date_fin"], regle["date_fin"])
        sommes = d.sommes(self.o["partage_usd_par_jour"], date.fromisoformat(regle["date_fin"]))
        for cle, montant in self.o["partage_usd"].items():
            self.assertAlmostEqual(sommes[cle], montant, delta=2)
            self.assertEqual(regle[f"retenu_{cle}"], montant)
        self.assertAlmostEqual(sum(self.o["partage_eth_par_operateur"].values()), self.o["partage_eth_365j"], delta=0.01)

    def test_revenus_de_defillama(self):
        """Les 37 jours lus on-chain donnent le même total que DefiLlama (59 544 $ le 30/12/2026)."""
        self.assertEqual(len(self.jours), 37)
        for j, v in self.o["echantillon"].items():
            self.assertAlmostEqual(v["eth"], sum(self.jours[j]["eth_par_operateur"].values()), delta=0.001)
        total = sum(v["usd"] for v in self.o["echantillon"].values())
        self.assertLess(abs(total / 59544 - 1), 0.01)
        self.assertGreater(self.o["part_des_operateurs_actifs"], 0.95)

    def test_chiffres_cites(self):
        self.assertEqual((round(self.o["partage_eth_365j"], 1), round(self.o["partage_usd"]["365j"])), (40.5, 94130))
        self.assertEqual((round(self.note["taux"]["365j"] * 100, 1), round(self.note["revenus_usd"]["365j"] / 1e6, 2)), (15.6, 0.6))
        self.assertEqual(round(self.note["facteur_dilution"] * 100, 1), 79.4)
        mois = {m: sum(v for j, v in self.o["partage_usd_par_jour"].items() if j[:7] == m) for m in ("2026-01", "2026-11")}
        self.assertEqual([round(v, -2) for v in mois.values()], [24000, 2200])


if __name__ == "__main__":
    unittest.main()
