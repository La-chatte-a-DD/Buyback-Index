import copy
import json
import unittest
from unittest.mock import patch

import circulation_nest as c
import pilote_v3 as pilote


def lecture(jour, total, bloque, poches):
    soldes = dict.fromkeys(c.POCHES, "0")
    soldes["tresorerie_croissance"] = str(poches * c.UNITE)
    return {"date": jour, "bloc": 1, "horodatage": 0, "offre_totale": str(total * c.UNITE),
            "bloque_venest": str(bloque * c.UNITE), "poches": soldes}


DEBUT, FIN = lecture("2025-12-15", 1000, 800, 150), lecture("2026-12-15", 2000, 1700, 100)


class TestCirculationNest(unittest.TestCase):
    def test_regle(self):
        objet = c.construire(DEBUT, FIN, [(FIN, 301)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (50, 200, 0.25))
        self.assertEqual(objet["regle_coingecko"], {"debut": 200, "fin": 300, "facteur_dilution": 200 / 300})

    def test_ecart_avec_coingecko(self):
        with self.assertRaisesRegex(ValueError, "CoinGecko"):
            c.construire(DEBUT, FIN, [(FIN, 310)])

    def test_circulation_impossible_ou_lecture_incomplete(self):
        with self.assertRaisesRegex(ValueError, "impossible"):
            c.construire(lecture("2025-12-15", 1000, 900, 150), FIN, [])
        incomplete = copy.deepcopy(DEBUT)
        del incomplete["poches"]["equipe"]
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire(incomplete, FIN, [])

    def test_premier_bloc_du_jour(self):
        minuit = 1765756800  # 15/12/2025, 0 h UTC
        with patch.object(c, "horodatage", side_effect=lambda bloc: minuit + (bloc - 500) * 7):
            self.assertEqual(c.premier_bloc("2025-12-15", 1000), 500)
            with self.assertRaises(ValueError):
                c.premier_bloc("2026-12-15", 1000)

    def test_reponse_vide_refusee(self):
        with patch.object(c, "appel", return_value="0x"), self.assertRaises(ValueError):
            c.lire_nombre(c.TOTAL_SUPPLY, 1)

    def test_fichier_enregistre(self):
        objet = json.loads(c.SORTIE.read_text(encoding="utf-8"))
        debut, fin = objet["lectures"]
        refait = c.construire(debut, fin, [])
        for cle in ("date_debut", "date_fin", "debut", "fin", "facteur_dilution", "regle_coingecko"):
            self.assertEqual(refait[cle], objet[cle], cle)
        self.assertEqual(len(objet["controles_coingecko"]), 2)
        resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
        self.assertEqual(resultats["projets"]["nest"]["circulation_retenue"]["serie"], c.SORTIE.name)


if __name__ == "__main__":
    unittest.main()
