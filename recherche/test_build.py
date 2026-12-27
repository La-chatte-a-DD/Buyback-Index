import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import build  # noqa: E402

REGLAGES = {"cvx": {"slug": "convex", "parts": [{"libelle": "CRV", "part": 10, "sur": 14.5}], "secours": 0.8}}
# Totaux de DefiLlama pour 60 jours complets : 7 jours tout en CRV, 23 moitié CRV moitié primes, 30 de primes.
R7, R30, RP = 7 * 145, 7 * 145 + 23 * 290, 30 * 100


def ligne(**changements):
    return dict({"n": "Convex", "sl": "convex", "id": "cvx", "r30": R30, "r7": R7, "rp": RP}, **changements)


def detail(jour_en_cours=False):
    minuit = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    jours = [[int((minuit - timedelta(days=age + 1)).timestamp()),
              {"CRV": 145} if age < 7 else {"CRV": 145, "P": 145} if age < 30 else {"P": 100}] for age in range(60)]
    jours += [[int((minuit - timedelta(days=age + 1)).timestamp()), {"CRV": 9}] for age in range(60, 70)]
    if jour_en_cours:
        jours.insert(0, [int(minuit.timestamp()), {"CRV": 500, "P": 3000}])
    return jours[::-1]


class TestAutresTokens(unittest.TestCase):
    def corriger(self, reponse, r):
        with patch("build.get", side_effect=[reponse]) as get, redirect_stdout(io.StringIO()) as sortie:
            build.retirer_autres_tokens([r], REGLAGES)
        return get, sortie.getvalue()

    def test_part_retiree_sur_chaque_periode(self):
        """Avec ou sans le jour en cours dans le détail : la fenêtre des totaux de DefiLlama est retrouvée."""
        for en_cours in (False, True):
            r = ligne()
            _, sortie = self.corriger(detail(en_cours), r)
            self.assertEqual(sortie, "")
            self.assertAlmostEqual(r["r7"], R7 - 7 * 100)
            self.assertAlmostEqual(r["r30"], R30 - 30 * 100)
            self.assertAlmostEqual(r["rp"], RP)

    def test_autres_tokens_inchanges_sans_requete(self):
        for r in (ligne(id="autre"), ligne(sl="autre-protocole")):
            avant = dict(r)
            get, _ = self.corriger(detail(), r)
            self.assertEqual(r, avant)
            get.assert_not_called()

    def test_detail_inutilisable_part_moyenne(self):
        renomme = [[ts, {("CRV2" if k == "CRV" and rang >= 10 else k): v for k, v in m.items()}]
                   for rang, (ts, m) in enumerate(detail())]  # ancien nom encore présent dans l'historique
        for reponse in (OSError("panne"), [], {"erreur": 1}, renomme, detail()[-10:], detail()[:-4],
                        [j for rang, j in enumerate(detail()) if rang != 50]):
            r = ligne()
            _, sortie = self.corriger(reponse, r)
            for cle, total in (("r30", R30), ("r7", R7), ("rp", RP)):
                self.assertAlmostEqual(r[cle], total * 0.8)
            self.assertIn("::warning::", sortie)

    def test_periode_sans_versement(self):
        jours = [(datetime(2026, 1, 1).date(), {"CRV": 0})]
        totaux = {"r30": 0, "r7": 0, "rp": 0}
        self.assertEqual(build.fractions_gardees(jours, REGLAGES["cvx"]["parts"], totaux), {"r30": 1, "r7": 1, "rp": 1})

    def test_reglages_du_depot(self):
        lire = build.lire
        with patch("build.lire", side_effect=lambda chemin: lire(RACINE / chemin)):
            convex = build.parts_autres_tokens()["convex-finance"]
        self.assertEqual((convex["slug"], [p["libelle"] for p in convex["parts"]]), ("convex-finance", ["CRV Revenue"]))
        self.assertTrue(0.5 < convex["secours"] < 1)

    def test_reglages_illisibles_ne_bloquent_pas_le_site(self):
        protocole = {"defillamaId": "1", "name": "Convex", "slug": "convex", "category": "Yield", "total30d": 50000,
                     "total7d": 9000, "total60dto30d": 40000}
        reponses = {build.OVERVIEW: {"protocols": [protocole]},
                    build.PROTOCOLS: {"parentProtocols": [], "protocols": [{"defillamaId": "1", "geckoId": "cvx"}]},
                    build.MARKETS + "cvx": [{"id": "cvx", "symbol": "cvx", "current_price": 1, "market_cap": 5}]}
        with tempfile.TemporaryDirectory() as dossier:
            sortie = Path(dossier) / "data.json"
            ouvrir = open
            with patch("build.get", side_effect=lambda url, tries=4: reponses[url]), patch("build.time.sleep"), \
                    patch("build.parts_autres_tokens", side_effect=KeyError("x")), \
                    patch("builtins.open", side_effect=lambda f, *a, **k: ouvrir(sortie if f == "data.json" else f, *a, **k)), \
                    redirect_stdout(io.StringIO()) as texte:
                build.main()
            items = json.loads(sortie.read_text(encoding="utf-8"))["items"]
        self.assertEqual((len(items), len(items[0]), items[0][12:15]), (1, 17, [50000, 9000, 40000]))
        self.assertIn("::warning::", texte.getvalue())


if __name__ == "__main__":
    unittest.main()
