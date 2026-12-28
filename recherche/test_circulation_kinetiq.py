import copy
import json
import unittest

import circulation_kinetiq as c
import pilote_v3 as pilote


def lecture(jour, total, exclu):
    soldes = dict.fromkeys(c.EXCLUS, "0")
    soldes["equipe"] = str(exclu * c.UNITE)
    return {"date": jour, "bloc": 1, "horodatage": 0, "offre_totale": str(total * c.UNITE), "exclus": soldes}


DEBUT, FIN = lecture("2025-12-18", 1000, 800), lecture("2026-12-15", 1000, 600)


class TestCirculationKinetiq(unittest.TestCase):
    def test_regle(self):
        objet = c.construire(DEBUT, FIN, [(DEBUT, 200.05)], [(FIN, 390)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (200, 400, 0.5))
        self.assertEqual(objet["retards_coingecko"][0]["lue"], 400)  # retard affiché, non bloquant

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "CoinGecko"):
            c.construire(DEBUT, FIN, [(DEBUT, 210)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire(DEBUT, FIN, [])
        with self.assertRaisesRegex(ValueError, "impossible"):
            c.construire(lecture("2025-12-18", 1000, 1000), FIN, [(FIN, 400)])
        incomplete = copy.deepcopy(DEBUT)
        del incomplete["exclus"]["fondation"]
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire(incomplete, FIN, [(FIN, 400)])

    def test_fichier_enregistre(self):
        objet = json.loads(c.SORTIE.read_text(encoding="utf-8"))
        debut, fin = objet["lectures"]
        self.assertEqual((objet["debut"], objet["fin"]), (c.circulation(debut), c.circulation(fin)))
        self.assertEqual(objet["facteur_dilution"], pilote.dilution(objet["debut"], objet["fin"]))
        self.assertEqual(objet["exclus"], c.EXCLUS)
        resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))["projets"]["kinetiq"]
        controles = {x["date"]: x["ecart_pct"] for x in objet["controles_coingecko"]}
        for jour in [*c.RELEVES, *(e["date"] for e in resultats["coingecko"]["evenements"] if e["jours"] == 1)]:
            self.assertLessEqual(controles[jour], c.ECART_MAX * 100, jour)
        self.assertEqual(resultats["circulation_retenue"]["serie"], c.SORTIE.name)


if __name__ == "__main__":
    unittest.main()
