import copy
import json
import unittest

import circulation_chainflip as c


def lecture(jour, offre):
    return {"date": jour, "bloc": 1, "recul_secondes": 0, "offre_totale": str(offre * 10 ** 18), "exclus": {}}


class TestCirculationChainflip(unittest.TestCase):
    def setUp(self):
        self.debut, self.fin = lecture("2025-12-15", 93_662_494), lecture("2026-12-15", 86_082_190)
        self.controles = [(lecture("2026-03-05", 92_516_146), 90_890_177, 1_625_969)]

    def test_offre_en_baisse(self):
        """L'offre baisse (burns supérieurs aux émissions) : facteur 1, pas de bonus."""
        r = c.construire(self.debut, self.fin, self.controles)
        self.assertEqual((round(r["debut"]), round(r["fin"]), r["facteur_dilution"]), (91_120_204, 86_082_190, 1))
        self.assertLess(r["controles_coingecko"][0]["ecart_pct"], 1e-6)

    def test_regle_controlee(self):
        """Avec l'ancienne règle de CoinGecko (25 M de trésorerie retirés), le contrôle échoue."""
        with self.assertRaises(ValueError):
            c.construire(self.debut, self.fin, [])
        lue, publiee, equipe = self.controles[0]
        with self.assertRaises(ValueError):
            c.construire(self.debut, self.fin, [(lue, publiee, equipe + c.TRESORERIE)])

    def test_offre_en_hausse(self):
        hausse = copy.deepcopy(self.fin) | {"offre_totale": str(100_000_000 * 10 ** 18)}
        r = c.construire(self.debut, hausse, self.controles)
        self.assertAlmostEqual(r["facteur_dilution"], 91_120_204 / 100_000_000)

    def test_fichier_publie(self):
        """Le fichier publié redonne ses propres chiffres, et l'écart de mars est bien la trésorerie."""
        r = json.loads(c.SORTIE.read_text(encoding="utf-8"))
        refait = c.construire(*r["lectures"], [(x, x["coingecko"], x["equipe_bloquee"]) for x in
                                               (dict(y, exclus={}) for y in r["controles_coingecko"])])
        self.assertEqual({k: refait[k] for k in ("debut", "fin", "facteur_dilution")},
                         {k: r[k] for k in ("debut", "fin", "facteur_dilution")})
        self.assertEqual({x["date"] for x in r["controles_coingecko"]}, set(c.RELEVES))
        saut = next(e for e in c.pilote.lire(c.pilote.RESULTATS)["projets"]["chainflip"]["coingecko"]["evenements"]
                    if e["date"] == "2026-03-04")
        self.assertAlmostEqual(saut["apres"] - saut["avant"], c.TRESORERIE, delta=50_000)


if __name__ == "__main__":
    unittest.main()
