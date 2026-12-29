import json
import unittest
from datetime import date
from pathlib import Path

ICI = Path(__file__).resolve().parent


def lire(nom):
    return json.loads((ICI / nom).read_text(encoding="utf-8"))


class TestLecturesLot7(unittest.TestCase):
    """Les chiffres cités dans fiches.json et notes_e21_saisie.json, refaits depuis lectures_lot7.json."""
    def test_strike_serie_plate(self):
        revenus = lire("lectures_lot7.json")["strike-finance"]["revenus_defillama_usd"]
        v1 = [v for j, v in revenus.items() if j <= "2026-03-19"]
        self.assertEqual((len(revenus), len(v1), set(v1), sum(v1)), (365, 94, {1419}, 133386))
        self.assertEqual(round(sum(v1) / sum(revenus.values()) * 100), 38)

    def test_strike_versements(self):
        s = lire("lectures_lot7.json")["strike-finance"]
        verses = [v for j, v in s["versements_usd"].items() if j <= "2026-12-13"]
        revenus = sum(v for j, v in s["revenus_defillama_usd"].items() if "2026-05-17" <= j <= "2026-12-12")
        self.assertEqual((len(verses), sum(verses), revenus), (14, 201249, 206586))
        self.assertEqual(round(sum(verses) / revenus * 100), 97)

    def test_stake_link_contrat_de_deblocage(self):
        """Part débloquée du contrat de 10 M SDL, et note si elle était comptée en circulation."""
        s, c = lire("lectures_lot7.json")["stake-link"], lire("circulation_stake-link.json")
        part = lambda j: (date.fromisoformat(j) - date.fromisoformat(s["debut"])).days / s["duree_jours"]
        self.assertEqual(round(part(c["date_fin"]) * 100), 81)
        note = json.loads((ICI.parent / "notes_e21.json").read_text(encoding="utf-8"))["notes"]["stake-link"]
        facteur = (c["debut"] + s["SDL"] * part(c["date_debut"])) / (c["fin"] + s["SDL"] * part(c["date_fin"]))
        self.assertEqual(round(note["taux"]["365j"] * facteur * 100, 1), 67.4)


if __name__ == "__main__":
    unittest.main()
