import copy
import json
import unittest

import circulation_lot3 as lot3
import circulation_lot5 as c
import pilote_v3 as pilote
import votes_up


def lecture(jour, total, voter):
    return {"date": jour, "bloc": 1, "recul_secondes": 0, "offre_totale": str(total * lot3.UNITE),
            "exclus": {"contrat_veUP": str(400 * lot3.UNITE), "multisig_du_projet": "0",
                       "contrat_Voter": str(voter * lot3.UNITE), "adresse_de_burn": "0"}}


DEBUT, FIN = lecture("2026-07-13", 500, 20), lecture("2026-12-15", 600, 100)


class TestCirculationLot5(unittest.TestCase):
    def test_regle(self):
        objet = c.construire("up", DEBUT, FIN, [(FIN, 100.05)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (80, 100, 0.8))

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "règle à revoir"):
            c.construire("up", DEBUT, FIN, [(FIN, 101)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("up", DEBUT, FIN, [])
        incomplete = copy.deepcopy(DEBUT)
        incomplete["exclus"].pop("contrat_Voter")
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire("up", incomplete, FIN, [(FIN, 100)])

    def test_fichiers_enregistres(self):
        projets = pilote.lire(pilote.RESULTATS)["projets"]
        for ident, token in c.TOKENS.items():
            objet = json.loads((c.ICI / f"circulation_{ident}.json").read_text(encoding="utf-8"))
            debut, fin = objet["lectures"]
            self.assertEqual((objet["debut"], objet["fin"]), (lot3.circulation(debut), lot3.circulation(fin)), ident)
            self.assertEqual(objet["facteur_dilution"], pilote.dilution(objet["debut"], objet["fin"]))
            self.assertEqual((objet["contrat"], objet["exclus"]), (token["contrat"], token["exclus"]))
            self.assertEqual({x["date"]: x["coingecko"] for x in objet["controles_coingecko"]}, c.RELEVES[ident])
            for x in objet["controles_coingecko"]:
                self.assertLessEqual(x["ecart_pct"], lot3.ECART_MAX * 100, (ident, x["date"]))
            self.assertEqual(projets[ident]["circulation_retenue"]["serie"], f"circulation_{ident}.json")


class TestVotesUp(unittest.TestCase):
    def test_part_ponderee(self):
        self.assertEqual(votes_up.part_ponderee([{"part_projet": 0.5, "frais_usd": 300}, {"part_projet": 0.1, "frais_usd": 100}]), 0.4)

    def test_fichier_enregistre(self):
        objet = json.loads((c.ICI / "votes_up.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(objet["part_ponderee_par_les_frais"], votes_up.part_ponderee(objet["semaines"]))
        self.assertEqual(round(objet["part_ponderee_par_les_frais"], 2), 0.49)  # chiffre écrit dans la fiche
        for s in objet["semaines"]:
            self.assertAlmostEqual(s["part_projet"], s["votes_projet"] / s["votes_total"])


if __name__ == "__main__":
    unittest.main()
