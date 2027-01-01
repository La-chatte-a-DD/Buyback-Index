"""Les chiffres on-chain cités dans fiches.json (relecture du 01/01/2027, lot 4), refaits depuis relecture_lot4.json."""
import json
import unittest

import relecture_lot4 as r
import test_relecture_lot2 as lot2

REUTILISABLES = "Tokens réutilisables"


class Lot4(lot2.Relecture):
    SCRIPT = r

    def etiquette(self, projet):
        return any(isinstance(a, dict) and a["fr"] == REUTILISABLES for a in self.fiches[projet]["alertes"])

    def millions(self, projet, valeur, attendu):
        """Comme nombre(), pour un montant cité sans le nom du token."""
        self.assertEqual(f"{valeur / 1e6:,.1f}", attendu, projet)
        self.cite(projet, attendu.replace(",", " ").replace(".", ",") + " M", attendu + "M")

    def test_spark_partage_70_30(self):
        p = self.p["spark"]
        self.nombre("spark", p["burn_du_stock"]["spk"], "203.8", "M SPK")
        self.assertEqual(p["burn_du_stock"]["date"][:10], "2026-12-25")
        attendus = {"2026-12-10": ("8.4", "19.6"), "2026-12-31": ("21.9", "51.1")}
        for partage in p["partages_du_mois"]:
            verses = partage["vers_merkl"] + partage["frais_de_3_pour_cent"]
            self.assertAlmostEqual(partage["brules"] / (partage["brules"] + verses), 0.3, places=4)
            self.assertAlmostEqual(partage["frais_de_3_pour_cent"] / verses, 0.03, places=4)
            brules, stakers = attendus[partage["date"][:10]]
            self.assertEqual((f"{partage['brules'] / 1e6:.1f}", f"{verses / 1e6:.1f}"), (brules, stakers))
            self.cite("spark", brules.replace(".", ",") + " M", brules + "M", stakers.replace(".", ",") + " M", stakers + "M", partage["tx"])

    def test_spark_plus_de_stock_garde(self):
        """Tout ce qui a été racheté avant le dernier partage est brûlé ou versé : il ne reste que les achats du mois en cours."""
        p = self.p["spark"]
        avant, maintenant = p["multisig_des_rachats"][-2]["solde"], p["multisig_des_rachats"][-1]["solde"]
        dernier = p["partages_du_mois"][-1]
        verses = dernier["brules"] + dernier["vers_merkl"] + dernier["frais_de_3_pour_cent"]
        self.assertLess(avant - verses, 0.01 * avant)
        self.assertEqual({round(s["solde"]) for s in p["multisig_des_rachats"][:1]}, {0})  # vide après le dernier dépôt en trésorerie
        deposes = sum(d["spk"] for d in p["rachats_deposes_en_tresorerie"])
        self.assertAlmostEqual(deposes, p["burn_du_stock"]["spk"], delta=1)  # tous les rachats déposés en trésorerie ont été brûlés
        self.assertEqual([round(a["spk"]) for a in p["allocation_recue_par_la_tresorerie"]], [918760451, 281239549])
        self.cite("spark", "1 200 M", "1,200M")
        self.millions("spark", p["tresorerie"], "760.1")
        sorties = sum(m["brules"] + m["vers_merkl"] + m["frais_de_3_pour_cent"] for m in p["partages_du_mois"])
        self.assertEqual(round((sorties + maintenant - p["multisig_des_rachats"][1]["solde"]) / 1e6), 72)
        self.cite("spark", "72 M SPK", "72M SPK")
        self.assertEqual((p["signatures_du_multisig"], p["adresse_suivie_par_defillama"]), ([3, 5], 0))
        self.assertEqual(round(p["offre_totale"] / 1e9, 2), 9.77)
        self.cite("spark", "9,77 Md SPK", "9.77B SPK", "3 signatures sur 5", "3 of 5 signatures")
        garde, = json.loads((lot2.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["notes"]["spark"]["garde"]
        self.assertEqual(garde["adresse"], r.MULTISIG_SPK)
        self.assertIn(f"{round(maintenant):,}", garde["contrat"]["en"])
        self.assertEqual((self.fiches["spark"]["devenir"]["garde"], self.etiquette("spark")), ("non", False))

    def test_usual_tout_est_brule(self):
        p = self.p["usual"]
        for collecte, attendu in zip(p["collectes"], ("4.7", "4.3")):
            self.assertAlmostEqual(collecte["brules"], collecte["penalites_de_deblocage"], delta=1)
            self.assertEqual(collecte["frais_de_sortie_usualx"], 0)
            self.assertEqual(f"{collecte['brules'] / 1e6:.1f}", attendu)
            self.cite("usual", attendu.replace(".", ",") + " M", attendu + "M")
        self.assertEqual([c["date"][:10] for c in p["collectes"]], ["2026-12-31", "2027-01-01"])
        self.cite("usual", p["collectes"][0]["tx"])

    def test_hydrex(self):
        p = self.p["hydrex"]
        debut, _, fin = p["etats"]
        self.millions("hydrex", debut["offre_totale"], "103.4")
        self.nombre("hydrex", fin["offre_totale"], "101.4", "M HYDX")
        self.millions("hydrex", fin["bloques"], "16.4")
        self.assertEqual((debut["date"][:10], round(fin["usdc_de_la_reserve"])), ("2026-12-15", 28))
        self.cite("hydrex", "28 USDC")
        achats = p["achats_puis_burns"]
        for achat in achats:
            self.assertAlmostEqual(achat["achetes"], achat["brules"], delta=1)
        self.nombre("hydrex", sum(a["brules"] for a in achats), "1.16", "M HYDX", 2)
        self.assertEqual(round(sum(a["usdc"] for a in achats), -2), 9500)
        self.cite("hydrex", "9 500 USDC", "9,500 USDC")
        sortie = p["sortie_anticipee"]
        self.assertAlmostEqual(sortie["brules"] / (sortie["brules"] + sortie["rendus"]), 0.5, places=2)

    def test_maple(self):
        p = self.p["maple"]
        compte = [s for s in p["sorties"] if s["de"] == r.RACHAT_SYRUP]
        self.assertEqual(len({s["vers"] for s in compte}), 1)
        self.millions("maple", sum(s["syrup"] for s in compte), "5.0")
        self.millions("maple", p["entree"]["syrup"], "6.0")
        self.assertAlmostEqual(p["fonds"][0]["solde"] - p["fonds"][-1]["solde"], 6e6, delta=1)
        self.millions("maple", p["compte_des_rachats"] + p["fonds"][-1]["solde"] + p["dao"], "85.4")
        self.nombre("maple", p["offre_totale"], "1,267.9", "M SYRUP")

    def test_nexus_mutual(self):
        p = self.p["nexus-mutual"]
        self.assertEqual((sum(x["nxm_brules"] for x in p["retours"]), round(sum(x["eth_recus"] for x in p["retours"]))), (3890, 114))
        self.assertEqual((round(p["offre_totale"]), round(p["deposes_contre_wnxm"]), p["nxm_du_fonds"]), (1488902, 336056, 0))
        self.cite("nexus-mutual", "1 488 902 NXM", "1,488,902 NXM", "336 056", "336,056", "3 890 NXM", "3,890 NXM", "114 ETH")

    def test_blackhole(self):
        p = self.p["blackhole"]
        self.nombre("blackhole", p["offre_totale"], "361.5", "M BLACK")
        self.millions("blackhole", p["bloques"], "4.7")
        self.nombre("blackhole", p["crees"]["black"], "8.0", "M BLACK")
        self.millions("blackhole", p["detruits"]["black"], "1.9")
        depart = {}
        for position in p["votes_du_projet"].values():
            depart[position["part_publiee"]] = depart.get(position["part_publiee"], 0) + position["black_detruits_au_depart"]
        self.assertEqual({nom: round(m / 1e6) for nom, m in depart.items()}, {"fonds d'accélération": 50, "fondation": 65, "écosystème": 100})
        part = sum(v["votes"] for v in p["votes_du_projet"].values()) / p["votes_total"]
        self.assertEqual(round(part * 100, 1), 21.9)
        self.cite("blackhole", "21,9 %", "21.9%")

    def test_vvs_finance(self):
        p = self.p["vvs-finance"]
        passage, avant = p["passage"], json.loads((r.FICHIER.parent / "lectures_lot9.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(passage["vers_xvvs"] / (passage["vers_xvvs"] + passage["vers_tresorerie"]), 0.8, places=3)
        for valeur, attendu in ((p["offre_hors_adresse_de_burn"], "95,109"), (p["equipe"], "20,398"), (p["recompenses"], "15,261"), (p["xvvs"], "4,223")):
            self.assertEqual(f"{valeur / 1e9:,.0f}", attendu)
            self.cite("vvs-finance", attendu.replace(",", " ") + " Md", attendu + "B")
        constat = trouver(avant, "vvs-finance")
        self.assertEqual(f"{(constat['vvs_verses_xvvs'] + passage['vers_xvvs']) / 1e9:.1f}", "118.5")
        self.assertEqual(round(p["equipe"]), constat["contrat_equipe"]["vvs"])  # aucun mouvement
        self.assertEqual(round(p["vvs_par_xvvs"], 2), 1.53)
        self.cite("vvs-finance", "118,5 Md", "118.5B", "1,53 VVS", "1.53 VVS")

    def test_rachats_gardes_et_deplacables(self):
        """« Tokens réutilisables » : des tokens rachetés sont gardés à une adresse d'où le projet peut les sortir."""
        self.nombre("apex", self.p["apex"]["adresse_des_rachats"], "17.5", "M APEX")
        self.assertEqual(self.p["apex"]["signatures_du_signataire"], [2, 6])
        ekubo = self.p["ekubo"]
        self.assertEqual((round(ekubo["dao_starknet"]), round(ekubo["proxy_ethereum"])), (844733, 29742))
        self.cite("ekubo", "844 733", "844,733", "29 742", "29,742")
        mplx = self.p["metaplex"]
        self.millions("metaplex", mplx["adresse_des_rachats"], "146.8")
        self.millions("metaplex", sum(mplx.values()), "306.8")
        for projet in ("apex", "maple", "ekubo", "metaplex"):
            with self.subTest(projet):
                self.assertEqual((self.fiches[projet]["devenir"]["garde"], self.etiquette(projet)), ("oui", True))
        # Nexus Mutual garde des primes, pas des tokens : le fonds ne détient aucun NXM
        self.assertFalse(self.etiquette("nexus-mutual"))


def trouver(donnees, cle):
    """Le premier dictionnaire rangé sous cette clé, à n'importe quel niveau."""
    if isinstance(donnees, dict):
        if isinstance(donnees.get(cle), dict) and "vvs_verses_xvvs" in donnees[cle]:
            return donnees[cle]
        for valeur in donnees.values():
            if (trouve := trouver(valeur, cle)) is not None:
                return trouve
    return None


if __name__ == "__main__":
    unittest.main()
