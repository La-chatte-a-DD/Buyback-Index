"""Champ « devenir » de fiches.json : ce que deviennent les tokens, même règle pour tous les projets."""
import json
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CODES = {"non", "attente", "en_partie", "oui"}  # gardés par le projet ?
# Projets dont tous les rachats gardés pendant la mesure (fin : 15/12/2026) ont été brûlés ou versés depuis, avec le test qui le prouve.
# À vider au prochain calcul des notes, qui comptera ces burns.
SORTIS_DEPUIS = {"spark": "test_relecture_lot4.py, test_spark_plus_de_stock_garde"}


def lire(nom):
    return json.loads((RACINE / nom).read_text(encoding="utf-8"))


class Devenir(unittest.TestCase):
    def setUp(self):
        self.fiches = {f["id"]: f for f in lire("fiches.json")["fiches"]}

    def test_toutes_les_fiches(self):
        for ident, fiche in self.fiches.items():
            with self.subTest(ident):
                devenir = fiche["devenir"]
                self.assertEqual(set(devenir), {"garde", "texte"})
                self.assertIn(devenir["garde"], CODES)
                self.assertEqual(set(devenir["texte"]), {"fr", "en"})
                for texte in devenir["texte"].values():
                    self.assertTrue(texte)
                    self.assertFalse(texte.endswith("."), "la page ajoute le point")

    def test_meme_texte_meme_code(self):
        codes = {}
        for ident, fiche in self.fiches.items():
            devenir = fiche["devenir"]
            premier = codes.setdefault(devenir["texte"]["fr"], (devenir["garde"], devenir["texte"]["en"], ident))
            self.assertEqual(premier[:2], (devenir["garde"], devenir["texte"]["en"]), f"{ident} et {premier[2]}")

    def test_accord_avec_les_rachats_gardes_mesures(self):
        """Un projet dont tous les rachats mesurés sur 365 jours sont gardés n'a jamais une barre pleine."""
        for ident, note in lire("notes_e21.json")["notes"].items():
            if note["statut"] == "rachats_gardes" and ident not in SORTIS_DEPUIS:
                with self.subTest(ident):
                    self.assertNotEqual(self.fiches[ident]["devenir"]["garde"], "non")


if __name__ == "__main__":
    unittest.main()
