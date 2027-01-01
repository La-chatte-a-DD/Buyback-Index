"""Bloc « Où vont 100 $ de frais » : champ « frais » des fiches et chiffres de build.py."""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import build  # noqa: E402

# Projets sans partage, décidés d'après leur fiche : DefiLlama ne connaît qu'une partie de ce que paient les clients, ou sa répartition est fausse.
SANS_PARTAGE = {"venice", "chainlink", "tree-news", "thena", "aster", "layerzero", "geodnet"}
AUTRE_TOKEN = {"curve", "convex", "ramses", "gmx", "ekubo"}  # part que build.py retire parce qu'elle va aux détenteurs d'un autre token


class Frais(unittest.TestCase):
    def setUp(self):
        self.fiches = {f["id"]: f for f in json.loads((RACINE / "fiches.json").read_text(encoding="utf-8"))["fiches"]}

    def test_toutes_les_fiches(self):
        for ident, fiche in self.fiches.items():
            with self.subTest(ident):
                frais = fiche["frais"]
                self.assertLessEqual(set(frais), {"sans", "service", "autre_token", "ecart", "reste", "note", "detail"})
                self.assertEqual("sans" in frais, ident in SANS_PARTAGE)
                self.assertEqual("autre_token" in frais, ident in AUTRE_TOKEN)
                self.assertEqual(frais.get("ecart"), {"livepeer": "service", "thorwallet": "service", "nexus-mutual": "reste"}.get(ident))
                for cle, texte in frais.items():
                    if cle not in ("ecart", "detail") and texte is not None:
                        self.assertEqual(set(texte), {"fr", "en"})
                        for t in texte.values():
                            self.assertTrue(t)
                            self.assertEqual(t.endswith("."), cle == "sans", "la page ajoute le point des notes, pas celui de « sans »")

    def test_ceux_qui_fournissent_le_service_ont_un_nom(self):
        """Dès que les frais dépassent les revenus, la fiche dit qui touche la différence."""
        publies = json.loads((RACINE / "data.json").read_text(encoding="utf-8")).get("frais") or {}
        for ident, fiche in self.fiches.items():
            frais, revenus, _ = publies.get(fiche["gecko_id"], (0, 0, 0))
            if frais - revenus > 0.005 * frais and "sans" not in fiche["frais"] and fiche["frais"].get("ecart") != "reste":
                self.assertIsNotNone(fiche["frais"]["service"], ident)

    def test_detail_du_service(self):
        """Au moins deux groupes nommés en FR et EN, et un libellé de DefiLlama n'est compté que dans un seul groupe."""
        detailles = {i: f["frais"]["detail"] for i, f in self.fiches.items() if "detail" in f["frais"]}
        self.assertEqual(len(detailles), 20)
        for ident, detail in detailles.items():
            with self.subTest(ident):
                self.assertEqual(set(detail), {"sources", "parts"})
                self.assertTrue(detail["sources"] and self.fiches[ident]["frais"]["service"])
                self.assertGreaterEqual(len(detail["parts"]), 2)
                libelles = [x for part in detail["parts"] for x in part["libelles"]]
                self.assertEqual(len(libelles), len(set(libelles)))
                for part in detail["parts"]:
                    self.assertTrue(part["libelles"] and part["nom"]["fr"] and part["nom"]["en"])

    def test_lecture_du_detail(self):
        fiches = {"fiches": [{"gecko_id": "x", "frais": {"detail": {"sources": ["a", "b"]}}}, {"gecko_id": "y", "frais": {"detail": {"sources": ["c"]}}},
                             {"gecko_id": "v", "frais": {"detail": {"sources": ["d"]}}}, {"gecko_id": "z", "frais": {"service": None}}]}
        jour = 86_400
        reponses = {"a": [[0, {"LP": 1000}], [30 * jour, {"LP": 5, "Zéro": 0}]], "b": [[31 * jour, {"LP": 2.6, "Parrains": 4}]], "d": []}

        def get(url, tries):
            source = url.split("/protocol/")[1].split("/")[0]
            if source == "c":
                raise OSError("panne")
            return reponses[source]
        for publie, y in (({"detail": {"x": {"LP": 1}, "y": {"Ancien": 9}}}, {"y": {"Ancien": 9}}), ({}, {})):
            with patch("build.get", side_effect=get), patch("build.lire", side_effect=[fiches, publie]), redirect_stdout(io.StringIO()) as texte:
                self.assertEqual(build.detail_du_service(), {"x": {"LP": 8, "Parrains": 4}, **y})
            self.assertIn("::warning::détail du service illisible pour v, y", texte.getvalue())
            self.assertEqual(build.FIN_LECTURE[0], float("inf"))
        self.assertIn("dailySupplySideRevenue", build.LIBELLES_SERVICE)

    def test_sommes_par_projet(self):
        def p(numero, montant, parent=None):
            return {"defillamaId": numero, "parentProtocol": parent, "total30d": montant}
        reponses = {build.FRAIS.format("dailyFees"): {"protocols": [p(1, 60, "parent#x"), p(2, 40, "parent#x"), p(3, 7)]},
                    build.FRAIS.format("dailyRevenue"): {"protocols": [p(1, 30, "parent#x"), p(3, None)]}}
        with patch("build.get", side_effect=reponses.__getitem__):
            self.assertEqual(build.frais_sur_30_jours({"x": (["parent#x"], 20), "y": (["p#3"], 0), "z": (["p#4"], 5)}),
                             {"x": [100, 30, 20], "y": [7, 0, 0]})
        self.assertIn("dailyFees", build.FRAIS.format("dailyFees"))

    def test_produit_compte_deux_fois(self):
        produits = {"protocols": [{"defillamaId": i, "parentProtocol": "parent#lighter", "name": n, "total30d": v} for i, n, v in ((1, "Lighter Perps", 50), (2, "Lighter LLP", 9))]}
        with patch("build.get", return_value=produits):
            self.assertEqual(build.frais_sur_30_jours({"lighter": (["parent#lighter"], 5)}), {"lighter": [50, 50, 5]})

    def test_panne(self):
        for publie, attendu in (({"frais": {"x": [3, 2, 1], "sorti": [1, 1, 1]}}, {"x": [3, 2, 1]}), ({}, {})):
            with patch("build.get", side_effect=OSError("panne")), patch("build.lire", return_value=publie), redirect_stdout(io.StringIO()) as texte:
                self.assertEqual(build.frais_sur_30_jours({"x": (["parent#x"], 0)}), attendu)
            self.assertIn("::warning::", texte.getvalue())


if __name__ == "__main__":
    unittest.main()
