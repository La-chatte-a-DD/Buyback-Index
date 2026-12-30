import copy
import json
import unittest

import circulation_blackhole as b
import circulation_lot3 as lot3
import circulation_lot9 as c
import pilote_v3 as pilote


def lecture(jour, total, bloque):
    return {"date": jour, "bloc": 1, "recul_secondes": 0, "offre_totale": str(total * lot3.UNITE),
            "exclus": {"contrat_veKITTEN": str(bloque * lot3.UNITE)}}


DEBUT, FIN = lecture("2025-12-15", 1000, 800), lecture("2026-12-15", 2000, 1600)


class TestCirculationLot9(unittest.TestCase):
    def test_regle(self):
        objet = c.construire("kittenswap", DEBUT, FIN, [(FIN, 400.3)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (200, 400, 0.5))

    def test_offre_totale_affichee(self):
        """CoinGecko affiche parfois l'offre totale : le jour est reconnu, mais ne vaut pas un contrôle de la règle."""
        jour = lecture("2026-02-10", 1500, 1100)
        objet = c.construire("kittenswap", DEBUT, FIN, [(jour, 1500), (FIN, 400)])
        self.assertEqual([x["offre_totale_affichee"] for x in objet["controles_coingecko"]], [True, False])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("kittenswap", DEBUT, FIN, [(jour, 1500)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("kittenswap", DEBUT, FIN, [(FIN, 2000)])

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "règle à revoir"):
            c.construire("kittenswap", DEBUT, FIN, [(FIN, 404)])
        incomplete = copy.deepcopy(DEBUT)
        incomplete["exclus"] = {}
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire("kittenswap", incomplete, FIN, [(FIN, 400)])

    def test_fichiers_enregistres(self):
        projets = pilote.lire(pilote.RESULTATS)["projets"]
        attendus = {"kittenswap": (133, 18), "shadow-exchange": (15, 4)}  # nombres cités dans notes_e21_saisie.json
        for ident, token in c.TOKENS.items():
            objet = json.loads((c.ICI / f"circulation_{ident}.json").read_text(encoding="utf-8"))
            debut, fin = objet["lectures"]
            self.assertEqual((objet["debut"], objet["fin"]), (lot3.circulation(debut), lot3.circulation(fin)), ident)
            self.assertEqual(objet["facteur_dilution"], pilote.dilution(objet["debut"], objet["fin"]))
            self.assertEqual((objet["contrat"], objet["exclus"]), (token["contrat"], token["exclus"]))
            lignes = objet["controles_coingecko"]
            self.assertFalse(any(x["exception"] for x in lignes))
            self.assertLess(max(x["ecart_pct"] for x in lignes), 0.05)
            self.assertEqual((len(lignes), sum(x["offre_totale_affichee"] for x in lignes)), attendus[ident])
            self.assertLessEqual({e["date"] for e in projets[ident]["coingecko"]["evenements"] if e["jours"] == 1},
                                 {x["date"] for x in lignes}, ident)
            self.assertEqual(projets[ident]["circulation_retenue"]["serie"], f"circulation_{ident}.json")
        shadow = json.loads((c.ICI / "circulation_shadow-exchange.json").read_text(encoding="utf-8"))
        self.assertEqual([x["date"] for x in shadow["controles_coingecko"] if x["offre_totale_affichee"]],
                         ["2026-02-10", "2026-02-11", "2026-03-12", "2026-06-27"])

    def test_chiffres_cites(self):
        """Offres totales et variations écrites dans fiches.json et notes_e21_saisie.json."""
        lu = {i: json.loads((c.ICI / f"circulation_{i}.json").read_text(encoding="utf-8")) for i in c.TOKENS}
        totales = {i: [int(x["offre_totale"]) / lot3.UNITE for x in o["lectures"]] for i, o in lu.items()}
        self.assertEqual([round(v / 1e6) for v in totales["kittenswap"]], [1379, 2221])
        self.assertEqual(round((totales["kittenswap"][1] / totales["kittenswap"][0] - 1) * 100), 61)
        self.assertEqual(round((1 - lu["kittenswap"]["fin"] / totales["kittenswap"][1]) * 100), 87)
        self.assertEqual([round(v / 1e6, 2) for v in totales["shadow-exchange"]], [4.18, 4.17])
        self.assertEqual(round((lu["shadow-exchange"]["fin"] / lu["shadow-exchange"]["debut"] - 1) * 100), 46)

    def test_jour_de_depart(self):
        """Chiffre de CoinGecko le 15/12/2025, cité dans la saisie : sans effet pour Kittenswap, 63,5 au lieu de 63,3 pour Blackhole."""
        points = pilote.lire(c.ICI / "circulation_points.json")["points"]
        affiche = {i: points[i]["jours"]["2025-12-15"] for i in ("kittenswap", "blackhole")}
        affiche = {i: p["market_cap"] / p["prix"] for i, p in affiche.items()}
        lu = {i: json.loads((c.ICI / f"circulation_{i}.json").read_text(encoding="utf-8")) for i in affiche}
        self.assertEqual({i: round(v / 1e6, 1) for i, v in affiche.items()}, {"kittenswap": 367.2, "blackhole": 215.2})
        self.assertEqual(round((affiche["kittenswap"] / lu["kittenswap"]["debut"] - 1) * 100, 1), 0.6)
        self.assertGreater(lu["kittenswap"]["debut"], lu["kittenswap"]["fin"])
        self.assertEqual(round(affiche["blackhole"] / lu["blackhole"]["fin"] * 100, 1), 63.5)


class TestCirculationBlackhole(unittest.TestCase):
    def test_remontee(self):
        """Bloc 5 : 20 créés ; bloc 7 : 4 bloqués ; bloc 9 : 3 détruits et 1 bloqué. Un bloc donné est lu avant ses événements."""
        suite = b.etats(100, 10, [(5, 20, 0), (7, 0, 4), (9, -3, 1)])
        blocs = [s[0] for s in suite]
        self.assertEqual([b.etat_au_bloc(suite, blocs, x)[1:] for x in (1, 5, 6, 8, 10)],
                         [(83, 5), (83, 5), (103, 5), (103, 9), (100, 10)])

    def test_heure_des_blocs(self):
        self.assertEqual(b.bloc_a([(0, 1000), (100, 1200)], 1100), 50)
        with self.assertRaisesRegex(ValueError, "hors"):
            b.bloc_a([(0, 1000), (100, 1200)], 1300)

    def test_trop_de_jours_ecartes(self):
        lignes = [{"date": f"2026-01-{j:02}", "circulation": 10, "ecart_pct": 1} for j in range(1, 8)]
        with self.assertRaisesRegex(ValueError, "événements manquants"):
            b.construire(lignes, "2026-01-01", "2026-01-07")

    def test_fichier_enregistre(self):
        objet = json.loads(b.FICHIER.read_text(encoding="utf-8"))
        jours = {x["date"]: x for x in objet["par_jour"]}
        for x in objet["par_jour"]:
            self.assertAlmostEqual(x["circulation"], x["offre_totale"] - x["bloques"], places=3)
        self.assertEqual((objet["debut"], objet["fin"]), (jours["2025-12-15"]["circulation"], jours["2026-12-15"]["circulation"]))
        self.assertEqual(objet["facteur_dilution"], pilote.dilution(objet["debut"], objet["fin"]))
        self.assertEqual((objet["jours_controles"], len(objet["par_jour"])), (352, 352))
        self.assertEqual(sum(x["ecart_pct"] <= 0.05 for x in objet["par_jour"]), 348)
        self.assertEqual(objet["jours_ecartes"], [d for d, x in jours.items() if x["ecart_pct"] > lot3.ECART_MAX * 100])
        self.assertEqual(sorted(d for d, x in jours.items() if x["ecart_pct"] > 0.2), ["2026-02-11"])
        self.assertEqual(round(jours["2026-02-11"]["ecart_pct"], 1), 2.4)
        self.assertEqual([round(v / 1e6, 1) for v in (jours["2026-12-15"]["offre_totale"], jours["2026-12-15"]["bloques"])], [343.7, 4.7])
        self.assertEqual(round((objet["fin"] / objet["debut"] - 1) * 100), 58)
        evenements = pilote.lire(pilote.RESULTATS)["projets"]["blackhole"]["coingecko"]["evenements"]
        self.assertTrue(all(jours[e["date"]]["ecart_pct"] <= 0.05 for e in evenements if e["jours"] == 1))


if __name__ == "__main__":
    unittest.main()
