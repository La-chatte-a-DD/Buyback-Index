import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import build  # noqa: E402

PARTS = [{"libelle": "CRV", "part": 10, "sur": 14.5}]
REGLAGES = {"cvx": ("convex", PARTS)}


def ligne(**changements):
    return dict({"n": "Convex", "sl": "convex", "id": "cvx", "r30": 1000, "r7": 100, "rp": 500}, **changements)


def detail(age_max=60, retard=0):
    """Un jour sur deux familles de libellés : 7 derniers jours tout en CRV, puis moitié-moitié, puis primes seules."""
    minuit = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    jours = []
    for age in range(age_max):
        montants = {"CRV": 145} if age < 7 else {"CRV": 145, "P": 145} if age < 30 else {"P": 10}
        jours.append([int((minuit - timedelta(days=age + retard)).timestamp()), montants])
    return jours


class TestAutresTokens(unittest.TestCase):
    def corriger(self, reponse, rows, precedents=None):
        with patch("build.get", side_effect=reponse if isinstance(reponse, Exception) else [reponse] * len(rows)) as get, \
                redirect_stdout(io.StringIO()) as sortie:
            build.retirer_autres_tokens(rows, REGLAGES, precedents or {})
        return get, sortie.getvalue()

    def test_part_retiree_sur_chaque_periode(self):
        r = ligne()
        self.corriger(detail(), [r])
        self.assertAlmostEqual(r["r7"], 100 * 4.5 / 14.5)  # tout en CRV
        self.assertAlmostEqual(r["r30"], 1000 * (1 - 30 * 100 / (30 * 145 + 23 * 145)))
        self.assertEqual(r["rp"], 500)  # primes seulement

    def test_autres_tokens_inchanges_sans_requete(self):
        for r in (ligne(id="autre"), ligne(sl="autre-protocole")):
            avant = dict(r)
            get, _ = self.corriger(detail(), [r])
            self.assertEqual(r, avant)
            get.assert_not_called()

    def test_panne_derniers_montants_gardes(self):
        absent = [[ts, {"P": 1}] for ts, _ in detail()]
        for reponse in (OSError("panne"), [], absent, detail(retard=10), {"erreur": 1}):
            r = ligne()
            _, sortie = self.corriger(reponse, [r], {"cvx": [800, 80, 400]})
            self.assertEqual((r["r30"], r["r7"], r["rp"]), (800, 80, 400))
            self.assertIn("::warning::", sortie)
        with self.assertRaises(OSError):
            self.corriger(OSError("panne"), [ligne()])

    def test_periode_sans_versement(self):
        self.assertEqual(build.fraction_gardee([], PARTS, datetime.now().date(), datetime.now().date()), 1)

    def test_reglages_du_depot(self):
        lire = build.lire
        with patch("build.lire", side_effect=lambda chemin: lire(RACINE / chemin)):
            reglages = build.parts_autres_tokens()
            self.assertEqual(reglages["convex-finance"][0], "convex-finance")
            self.assertEqual([p["libelle"] for p in reglages["convex-finance"][1]], ["CRV Revenue"])
            self.assertEqual(len(build.montants_precedents()["convex-finance"]), 3)


if __name__ == "__main__":
    unittest.main()
