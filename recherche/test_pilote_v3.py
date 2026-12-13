import unittest
from datetime import date
from unittest.mock import patch

import pilote_v3 as p


class TestPilote(unittest.TestCase):
    def test_evenements(self):
        debut = date(2026, 1, 1)
        offre = {debut + i * p.JOUR: v for i, v in
                 [(0, 100), (1, 110), (30, 110), (31, 55)]}
        brutes = p.alertes(offre)
        sauts, derives = p.evenements(brutes)
        self.assertEqual([(a["date"], a["variation_pct"], a["alertes_30j"]) for a in sauts],
                         [("2026-01-02", 10, 1), ("2026-02-01", -50, 1)])
        self.assertEqual(derives, [])
        self.assertEqual(len(brutes), 3)

    def test_derive_lente(self):
        brutes = [{"date": jour, "jours": n, "variation_pct": v} for jour, n, v in [
            ("2026-01-10", 7, 6), ("2026-01-17", 7, 8),
            ("2026-02-01", 30, -12), ("2026-02-09", 7, 7)]]
        sauts, derives = p.evenements(brutes)
        self.assertEqual(sauts, [])
        self.assertEqual(len(derives), 2)
        self.assertEqual(derives[0], {
            "premiere_alerte": "2026-01-10", "derniere_alerte": "2026-02-01",
            "variation_pct": -12, "nombre_alertes": 3,
        })
        self.assertEqual(derives[1]["nombre_alertes"], 1)

    def test_dilution(self):
        self.assertEqual(p.dilution(1000, 1250), 0.8)

    def test_baisse(self):
        self.assertEqual(p.dilution(1000, 900), 1)

    def test_plafond_avant_dilution(self):
        self.assertEqual(p.score(p.taux(150, 100), 0.8), 80)

    def test_revenu_nul_ou_absent(self):
        for revenu in (0, None):
            self.assertEqual(p.taux(5, revenu), "non calculable")

    def test_retenu_absent(self):
        self.assertEqual(p.score(p.taux(None, 100, True), 1), "à compléter")

    def test_jour_manquant(self):
        fin = date(2026, 1, 3)
        anomalies = []
        points = {fin: 4, fin - 2 * p.JOUR: 0, fin - 3 * p.JOUR: 7}
        self.assertEqual(p.fenetre(points, fin, 3, "HR", anomalies),
                         {"somme": 4, "jours_manquants": 1})
        self.assertEqual(len(anomalies), 1)
        self.assertIsNone(p.fenetre({}, fin, 1, "HR", anomalies)["somme"])

    def test_rangs(self):
        projets = {i: {"score_v2": i, "score_E2_brut": 6-i, "score_E21": p.ATTENTE}
                   for i in range(1, 6)}
        rangs, changements = p.classement(projets)
        self.assertEqual(rangs["score_v2"][5], 1)
        self.assertEqual(list(changements.values()), [4, p.NC])

    @patch("pilote_v3.time.sleep")
    @patch("pilote_v3.urlopen")
    def test_limite_gecko(self, ouvrir, pause):
        ouvrir.side_effect = p.HTTPError("https://example.org", 429, "limite", {}, None)
        self.assertEqual(p.obtenir("https://example.org", "test", [], True), {})
        self.assertEqual(ouvrir.call_count, 4)
        self.assertEqual(pause.call_count, 3)
        pause.assert_called_with(60)

    def test_alerte_jour(self):
        debut = date(2026, 1, 1)
        for valeur in (104, 96):
            alertes = p.alertes({debut: 100, debut + p.JOUR: valeur})
            self.assertEqual([a["jours"] for a in alertes], [1])
            self.assertEqual(alertes[0]["variation_pct"], valeur - 100)

    def test_alerte_mois(self):
        offre = {date(2026, 1, 1) + i * p.JOUR: 100 * 1.004 ** i for i in range(31)}
        self.assertEqual([a["jours"] for a in p.alertes(offre)], [30])

    @patch("pilote_v3.obtenir")
    def test_remplacement(self, obtenir):
        fin = date(2026, 1, 1)
        for decalage in (1, 2, 3, 4):
            debut = fin - (365 - decalage) * p.JOUR
            jours = [debut, debut + p.JOUR, fin]
            ts = [(j - date(1970, 1, 1)).days * 86400000 for j in jours]
            obtenir.return_value = {"prices": [(t, 1) for t in ts],
                                    "market_caps": list(zip(ts, (100, 110, 125)))}
            c = p.circulation("test", fin, [])
            self.assertEqual(c["date_debut_utilisee"], str(debut) if decalage <= 3 else "introuvable")
            self.assertEqual(c["facteur_dilution"], 0.8 if decalage <= 3 else p.NC)
