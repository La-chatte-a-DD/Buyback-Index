"""Les chiffres on-chain cités dans fiches.json (relecture du 01/01/2027, lot 5), refaits depuis relecture_lot5.json."""
import json
import unittest

import relecture_lot5 as r
import test_relecture_lot2 as lot2
from test_relecture_lot4 import REUTILISABLES

# Projets qui gardent quelque chose, mais pas des tokens rachetés : pas d'étiquette, avec la raison.
SANS_RACHAT_GARDE = {
    "nexus-mutual": "primes d'assurance gardées, aucun NXM dans le fonds",
    "thena": "part des frais d'échange versée à la trésorerie, sans rachat",
    "pancakeswap": "frais du marché de prédiction versés à la trésorerie, sans rachat",
    "usual": "part des frais de sortie versée à l'équipe et aux investisseurs, sans rachat",
}


class Lot5(lot2.Relecture):
    SCRIPT = r

    def etiquette(self, projet):
        return any(isinstance(a, dict) and a["fr"] == REUTILISABLES for a in self.fiches[projet]["alertes"])

    def test_meme_regle_pour_toutes_les_fiches(self):
        """Étiquette si, et seulement si, le projet garde des tokens rachetés (« oui » ou « en partie »), hors exceptions nommées."""
        for projet, fiche in self.fiches.items():
            with self.subTest(projet):
                garde = fiche["devenir"]["garde"] in ("oui", "en_partie")
                self.assertEqual(self.etiquette(projet), garde and projet not in SANS_RACHAT_GARDE)
        for projet in SANS_RACHAT_GARDE:
            self.assertIn(self.fiches[projet]["devenir"]["garde"], ("oui", "en_partie"), f"{projet} : exception à retirer")

    def test_dydx(self):
        p = self.p["dydx"]
        self.nombre("dydx", p["stakes"] + p["pas_stakes"], "31.1", "M DYDX")
        self.assertEqual((f"{p['stakes'] / 1e6:.1f}", p["jours_pour_destaker"]), ("30.7", 21))
        self.cite("dydx", "30,7 M stakés", "30.7M is staked", "21 jours", "21 days")
        fermes, ouverts = p["marches"]["STATUS_FINAL_SETTLEMENT"], p["marches"]["STATUS_ACTIVE"]
        self.assertEqual((fermes, fermes + ouverts), (276, 296))
        self.cite("dydx", "276 des 296 marchés", "276 of the 296 markets", "27 fermés le 18/12/2026", "27 closed on 18 Dec 2026")
        votes = {v["numero"]: v for v in p["votes"]}
        self.assertEqual({v["statut"] for v in votes.values()}, {"PROPOSAL_STATUS_PASSED"})
        self.assertEqual({votes[n]["fin"] for n in (406, 409, 410)}, {"2026-12-18"})
        self.assertEqual(sum(votes[n]["titre"].count("-USD") for n in (409, 410)), 27)
        self.assertIn("3M USDC", votes[406]["resume"])
        self.assertIn("4.5% of any future Arcus token", votes[406]["resume"])
        self.cite("dydx", "3 M USDC", "3M USDC", "4,5 %", "4.5%")

    def test_quickswap(self):
        p = self.p["quickswap"]
        self.nombre("quickswap", p["vers_la_tresorerie"], "0.40", "M QUICK", 2)
        self.assertEqual(f"{p['vers_l_autre_portefeuille'] / 1e6:.2f}", "0.28")
        self.cite("quickswap", "0,28 M", "0.28M", r.AUTRE_QUICK)
        self.assertEqual((round(p["tresorerie"] / 1e6), round(p["adresse_de_burn"] / 1e6)), (245, 155))
        self.cite("quickswap", "245 M", "245M", "155 M", "155M", "3 signatures sur 5", "3 of 5 signatures")
        self.assertEqual((p["signatures_de_la_tresorerie"], p["sorties_de_la_tresorerie"]), ([3, 5], 0))
        self.assertFalse(p["autre_portefeuille_est_un_contrat"])
        self.nombre("quickswap", p["autres_entrees_de_l_autre_portefeuille"], "1.00", "M QUICK", 2)
        self.cite("quickswap", "Du 03/12/2026 au 01/01/2027", "From 3 Dec 2026 to 1 Jan 2027")

    def test_vvs_finance(self):
        p = self.p["vvs-finance"]
        self.assertEqual((round(p["solde"] / 1e9), f"{p['rachetes_recus'] / 1e9:.1f}"), (595, "12.3"))
        self.assertEqual((p["sorties"], p["est_un_contrat"], p["du"][:10]), (0, False, "2026-11-26"))
        self.cite("vvs-finance", "aucune sortie", "no outflow", "80 % versés à ceux qui stakent, 20 % gardés", "80% paid to stakers, 20% held")
        self.cite("vvs-finance", "595 Md VVS", "595B VVS", "12,3 Md", "12.3B", "26/11/2026", "26 Nov 2026", r.TRESORERIE_VVS)

    def test_extended(self):
        """Achats publiés par l'émetteur contre burns lus on-chain : les achats publiés depuis le 09/12/2026 sont brûlés."""
        dossier = r.FICHIER.parent
        rapports = json.loads((dossier / "rapports_extended.json").read_text(encoding="utf-8"))
        burns = json.loads((dossier / "relecture_lot1.json").read_text(encoding="utf-8"))["projets"]["extended"]["burns"]
        achetes, dollars = (sum(p[cle] for p in rapports["programme_de_burn"]) for cle in ("xten", "usd"))
        self.assertEqual((achetes, round(dollars, 2)), (rapports["cumul_publie"]["xten"], 1323248.58))  # 1 centime d'arrondi avec le cumul publié
        brules = [round(b["xten"]) for b in burns]
        self.assertEqual(brules, [4200000, 3400000, 2200000])
        self.assertAlmostEqual(sum(brules[:2]), rapports["cumul_publie"]["brules_avant_le_31_12"], delta=1)
        self.assertEqual(brules[2], rapports["burn_annonce_du_31_12"]["xten"])
        self.assertGreater(sum(brules), achetes)
        self.cite("extended", "8,48 M XTEN", "8.48M XTEN", "1,32 M$", "$1.32M", "9,8 M XTEN", "9.8M XTEN", "1,25 M$", "$1.25M", "en 7 jours", "in 7 days", *(b["tx"] for b in burns))
        self.assertEqual(rapports["regles"]["jours_pour_destaker"], 7)

    def test_qui_peut_retirer(self):
        """Les adresses qui gardent des rachats sont affichées avec les mêmes chiffres."""
        notes = json.loads((lot2.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["notes"]
        attendus = {"sky": (r.TRESORERIE_SKY, "89,5 M SKY", "89.5M SKY"), "quickswap": (r.TRESORERIE_QUICK, "245 M QUICK", "245M QUICK"),
                    "vvs-finance": (r.TRESORERIE_VVS, "595 Md VVS", "595B VVS")}
        for projet, (adresse, fr, en) in attendus.items():
            with self.subTest(projet):
                garde, = notes[projet]["garde"]
                self.assertEqual(garde["adresse"].lower(), adresse)
                self.assertIn(fr, garde["contrat"]["fr"])
                self.assertIn(en, garde["contrat"]["en"])
        p = self.p["sky"]
        self.assertEqual((f"{p['tresorerie'] / 1e6:.1f}", p["delai_en_secondes"]), ("89.5", 48 * 3600))
        self.assertEqual(f"{p['autorisation_du_contrat_de_versement'] / 1e6:.1f}", "135.0")
        self.assertGreater(p["autorisation_du_contrat_de_versement"], p["tresorerie"])
        contournement = notes["sky"]["garde"][0]["contournement"]
        self.assertIn("135,0 M", contournement["fr"])
        self.assertIn(r.VERSEMENT_SKY, contournement["en"].lower())
        self.assertIn(p["contrat_qui_la_commande"], notes["sky"]["garde"][0]["qui_peut_retirer"]["fr"].lower())


if __name__ == "__main__":
    unittest.main()
