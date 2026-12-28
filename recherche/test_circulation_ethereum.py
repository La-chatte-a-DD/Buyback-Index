import json
import unittest

import circulation_ethereum as c
import pilote_v3 as pilote


def lecture(jour, total, gouvernance):
    return {"date": jour, "bloc": 1, "offre_totale": str(total * c.UNITE),
            "exclus": {"gouvernance": str(gouvernance * c.UNITE), "recompenses_des_stakers": "0"}}


DEBUT, FIN = lecture("2025-12-18", 1000, 700), lecture("2026-12-15", 1000, 400)


class TestCirculationEthereum(unittest.TestCase):
    def test_regle(self):
        objet = c.construire("tornado-cash", DEBUT, FIN, [(FIN, 600.3)], [(DEBUT, 100)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (300, 600, 0.5))
        self.assertAlmostEqual(objet["ecarts_connus"][0]["ecart_pct"], 200)  # publié, sans bloquer

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "CoinGecko"):
            c.construire("tornado-cash", DEBUT, FIN, [(FIN, 610)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("tornado-cash", DEBUT, FIN, [])
        with self.assertRaisesRegex(ValueError, "impossible"):
            c.construire("tornado-cash", lecture("2025-12-18", 1000, 1000), FIN, [(FIN, 600)])
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire("yield-basis", DEBUT, FIN, [(FIN, 600)])

    def test_fichiers_enregistres(self):
        projets = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))["projets"]
        for ident, token in c.TOKENS.items():
            objet = json.loads((c.ICI / f"circulation_{ident}.json").read_text(encoding="utf-8"))
            debut, fin = objet["lectures"]
            self.assertEqual((objet["debut"], objet["fin"]), (c.circulation(ident, debut), c.circulation(ident, fin)))
            self.assertEqual(objet["facteur_dilution"], pilote.dilution(objet["debut"], objet["fin"]))
            self.assertEqual({k: objet[k] for k in token}, token)
            self.assertEqual([x["date"] for x in objet["controles_coingecko"]], sorted(c.RELEVES[ident]))
            self.assertLessEqual(max(x["ecart_pct"] for x in objet["controles_coingecko"]), c.ECART_MAX * 100)
            self.assertEqual(projets[ident]["circulation_retenue"]["serie"], f"circulation_{ident}.json")


if __name__ == "__main__":
    unittest.main()
