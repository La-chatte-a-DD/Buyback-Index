import unittest
from datetime import date
from unittest.mock import patch

import pilote_v3 as p


class TestPilote(unittest.TestCase):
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
