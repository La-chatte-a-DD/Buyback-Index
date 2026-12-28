import copy
import json
import unittest
from unittest.mock import patch

import circulation_lot3 as c
import distribution_thorswap as d
import pilote_v3 as pilote


def lecture(jour, total, exclu):
    return {"date": jour, "bloc": 1, "recul_secondes": 0, "offre_totale": str(total * c.UNITE),
            "exclus": {"contrat_xRAM": str(exclu * c.UNITE)}}


DEBUT, FIN = lecture("2025-12-15", 1000, 700), lecture("2026-12-15", 1000, 400)


class TestCirculationLot3(unittest.TestCase):
    def test_regle(self):
        objet = c.construire("ramses", DEBUT, FIN, [(FIN, 600.3)])
        self.assertEqual((objet["debut"], objet["fin"], objet["facteur_dilution"]), (300, 600, 0.5))

    def test_refus(self):
        with self.assertRaisesRegex(ValueError, "CoinGecko"):
            c.construire("ramses", DEBUT, FIN, [(FIN, 610)])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):
            c.construire("ramses", DEBUT, FIN, [])
        with self.assertRaisesRegex(ValueError, "non vérifiée"):  # une exception ne vaut pas un contrôle
            c.construire("ramses", DEBUT, FIN, [(lecture("2026-09-01", 1000, 400), 900)])
        with self.assertRaisesRegex(ValueError, "impossible"):
            c.construire("ramses", lecture("2025-12-15", 1000, 1000), FIN, [(FIN, 600)])
        incomplete = copy.deepcopy(DEBUT)
        incomplete["exclus"] = {}
        with self.assertRaisesRegex(ValueError, "incomplète"):
            c.construire("ramses", incomplete, FIN, [(FIN, 600)])

    def test_controle_plus_tot(self):
        with patch.object(c, "lire", side_effect=lambda t, j, dernier, recul=0: dict(
                lecture(j, 1000, 400 if recul < 3600 else 500), recul_secondes=recul)):
            self.assertEqual(c.lire_controle({}, "2026-12-15", 1, 500)["recul_secondes"], 3600)

    def test_fichiers_enregistres(self):
        projets = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))["projets"]
        for ident, token in c.TOKENS.items():
            objet = json.loads((c.ICI / f"circulation_{ident}.json").read_text(encoding="utf-8"))
            debut, fin = objet["lectures"]
            self.assertEqual((objet["debut"], objet["fin"]), (c.circulation(debut), c.circulation(fin)), ident)
            self.assertEqual(objet["facteur_dilution"], pilote.dilution(objet["debut"], objet["fin"]))
            self.assertEqual((objet["contrat"], objet["exclus"]), (token["contrat"], token["exclus"]))
            for x in objet["controles_coingecko"]:
                self.assertTrue(x["exception"] or x["ecart_pct"] <= c.ECART_MAX * 100, (ident, x["date"]))
                self.assertEqual(x["exception"], x["date"] in c.EXCEPTIONS.get(ident, ()))
            self.assertEqual(projets[ident]["circulation_retenue"]["serie"], f"circulation_{ident}.json")
        ramses = json.loads((c.ICI / "circulation_ramses.json").read_text(encoding="utf-8"))
        controles = {x["date"] for x in ramses["controles_coingecko"]}
        self.assertLessEqual({e["date"] for e in projets["ramses"]["coingecko"]["evenements"] if e["jours"] == 1}, controles)


class TestDistributionThorswap(unittest.TestCase):
    def test_un_pas(self):
        """Exemple rond : 100 parts, 0,10 USDC par part ; 100 vTHOR passant de 1 à 1,2 THOR ; 50 THOR brûlés à 2 $."""
        u = c.UNITE
        avant = {"date": "2026-01-01", "uTHOR": [0, 100 * u], "yTHOR": [0, 100 * u], "vTHOR": [100 * u, 100 * u], "burn": 0}
        apres = {"date": "2026-01-06", "uTHOR": [10 ** 11, 100 * u], "yTHOR": [0, 100 * u],
                 "vTHOR": [120 * u, 100 * u], "burn": 50 * u}
        prix = {f"2026-01-0{j}": 2 for j in range(1, 6)}
        x = d.pas(avant, apres, prix)
        self.assertAlmostEqual(x["uTHOR"], 10)
        self.assertEqual(x["yTHOR"], 0)
        self.assertAlmostEqual(x["vTHOR"], 40)
        self.assertAlmostEqual(x["burn"], 100)
        self.assertAlmostEqual(d.total([x, x], 5), 150)
        with self.assertRaisesRegex(ValueError, "aucun prix"):
            d.pas(avant, apres, {})
        with self.assertRaisesRegex(ValueError, "négatif"):
            d.pas(dict(avant, burn=100 * u), apres, prix)

    def test_montants_reportes(self):
        """Les montants saisis dans pilote_v3_retenu.json sont ceux du fichier mesuré, sur la même fenêtre."""
        objet = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = json.loads((c.ICI / "pilote_v3_retenu.json").read_text(encoding="utf-8"))["projets"]["thorswap"]
        self.assertEqual((regle["regle"], regle["date_fin"]), ("manuel", objet["date_fin"]))
        for n in pilote.DUREES:
            self.assertEqual(regle[f"retenu_{n}j"], objet[f"retenu_{n}j"])
            self.assertAlmostEqual(objet[f"retenu_{n}j"], d.total(objet["etapes"], n), 2)
        self.assertEqual(len(objet["etapes"]) * d.PAS, 365)


if __name__ == "__main__":
    unittest.main()
