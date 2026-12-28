import json
import unittest
from unittest.mock import patch

import circulation_ethereum as c
import pilote_v3 as pilote


def lecture(jour, total, gouvernance):
    return {"date": jour, "bloc": 1, "offre_totale": str(total * c.UNITE),
            "exclus": {"gouvernance": str(gouvernance * c.UNITE), "recompenses_des_stakers": "0"}}


DEBUT, FIN = lecture("2025-12-18", 1000, 700), lecture("2026-12-15", 1000, 400)


class TestCirculationEthereum(unittest.TestCase):
    def test_regle(self):
        objet = c.construire("tornado-cash", DEBUT, FIN, [(FIN, 600.3)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (300, 600, 0.5))

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "CoinGecko"):
            c.construire("tornado-cash", DEBUT, FIN, [(FIN, 610)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("tornado-cash", DEBUT, FIN, [])
        with self.assertRaisesRegex(ValueError, "impossible"):
            c.construire("tornado-cash", lecture("2025-12-18", 1000, 1000), FIN, [(FIN, 600)])
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire("tornado-cash", dict(DEBUT, exclus={}), FIN, [(FIN, 600)])

    def test_yb_intransferables(self):
        """Avant le 17/03/2026 : tout le solde de l'équipe et des investisseurs est retiré, plus les bénéficiaires."""
        token = c.TOKENS["yield-basis"]
        liste = c.cliffs(token)
        self.assertEqual((len(liste["contrats"]), len(set(liste["contrats"]))), (92, 92))
        self.assertEqual([c.avant_cliff(token, j) for j in ("2026-03-17", "2026-03-18")], [True, False])
        self.assertFalse(c.avant_cliff(c.TOKENS["tornado-cash"], "2025-12-18"))

        def nombre(contrat, donnees, bloc):
            return 5 if donnees == c.LOCKED_SUPPLY else 7 if donnees.startswith(c.BALANCE_OF) else 10 ** 6
        with patch.object(c, "nombre", nombre), patch.object(c, "premier_bloc", lambda j, d: 1):
            avant, apres = c.lire(token, "2025-12-18", 1)["exclus"], c.lire(token, "2026-12-15", 1)["exclus"]
        self.assertEqual([avant[k] for k in ("deblocage_1_equipe", "deblocage_3", c.CLIFFS)], ["7", "5", str(92 * 7)])
        self.assertEqual(apres["deblocage_1_equipe"], "5")
        self.assertNotIn(c.CLIFFS, apres)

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
