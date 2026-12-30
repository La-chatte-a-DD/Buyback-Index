import unittest

import circulation_lot10 as c
import circulation_lot3 as lot3
import pilote_v3 as pilote


def lecture(jour, total):
    return {"date": jour, "bloc": 1, "recul_secondes": 0, "offre_totale": str(total * lot3.UNITE), "exclus": {}}


DEBUT, FIN = lecture("2025-12-15", 950), lecture("2026-12-15", 1000)


class TestCirculationLot10(unittest.TestCase):
    def test_regle(self):
        objet = c.construire("rocket-pool", DEBUT, FIN, [(FIN, 1000.5)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"], objet["regle"]), (950, 1000, 0.95, "coingecko"))

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "règle à revoir"):
            c.construire("rocket-pool", DEBUT, FIN, [(FIN, 1002)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("rocket-pool", DEBUT, FIN, [(DEBUT, 950)])

    def test_topaz(self):
        """Départ lu on-chain au lancement, fin de CoinGecko ; refus si la règle ne redonne pas ses chiffres."""
        resultats, lectures = pilote.lire(pilote.RESULTATS), pilote.lire(pilote.ICI / "lectures_lot10.json")["topaz"]
        cg, enregistre = resultats["projets"]["topaz"]["coingecko"], pilote.lire(pilote.ICI / "circulation_topaz.json")
        refait = c.topaz(lectures, cg, "2026-05-18", resultats["date_fin"])
        self.assertEqual({**refait, "calcule_le": 0}, {**enregistre, "calcule_le": 0})
        self.assertEqual((refait["debut"], refait["fin"], round(refait["facteur_dilution"], 4)), (5e7, cg["circulation_fin"], 0.3723))
        self.assertLess(max(x["ecart_pct"] for x in refait["controles_coingecko"]), 0.02)
        faux = dict(lectures, offre_aujourdhui=dict(lectures["offre_aujourdhui"], coingecko=150000000))
        with self.assertRaisesRegex(ValueError, "règle à revoir"):
            c.topaz(faux, cg, "2026-05-18", resultats["date_fin"])

    def test_fichiers_enregistres(self):
        fin = pilote.lire(pilote.RESULTATS)["date_fin"]
        for ident, facteur, millions in (("rocket-pool", 0.9525, [21.95, 23.05]), ("beefy", 1, [0.08, 0.08])):
            objet = pilote.lire(pilote.ICI / f"circulation_{ident}.json")
            controles = [(l, x["coingecko"]) for x in objet["controles_coingecko"]
                         for l in [{"date": x["date"], "bloc": x["bloc"], "recul_secondes": x["recul_secondes"], "exclus": {},
                                    "offre_totale": str(round(x["lue"] * lot3.UNITE))}]]
            refait = c.construire(ident, *objet["lectures"], controles)
            self.assertEqual((refait["debut"], refait["fin"], refait["facteur_dilution"]), (objet["debut"], objet["fin"], objet["facteur_dilution"]))
            self.assertEqual((objet["date_fin"], round(objet["facteur_dilution"], 4)), (fin, facteur))
            self.assertEqual([round(objet[k] / 1e6, 2) for k in ("debut", "fin")], millions)
        self.assertEqual(len(pilote.lire(pilote.ICI / "circulation_rocket-pool.json")["controles_coingecko"]), 4)


if __name__ == "__main__":
    unittest.main()
