"""Montants mesurés à part (montants_mesures.json) : calculs refaits et chiffres cités dans fiches.json."""
import json
import unittest
from datetime import date

import montants_30_jours as m

RACINE = m.ICI.parent


class Montants(unittest.TestCase):
    def setUp(self):
        objet = json.loads(m.FICHIER.read_text(encoding="utf-8"))
        self.p, self.controles = objet["projets"], objet["controles"]
        self.fiches = {f["gecko_id"]: f for f in json.loads((RACINE / "fiches.json").read_text(encoding="utf-8"))["fiches"]}

    def cite(self, gecko, *textes):
        """Tant que la mesure est celle du 01/01/2027, la fiche cite ses chiffres dans les deux langues."""
        if gecko in self.p and self.p[gecko]["au"] != "2027-01-01":
            self.skipTest("mesure refaite depuis")
        contenu = json.dumps(self.fiches[gecko], ensure_ascii=False)
        for texte in textes:
            self.assertIn(texte, contenu, gecko)

    def test_apex(self):
        aout = sum(v for j, v in m.DEPOTS_APEX.items() if j.startswith("2026-08"))
        self.assertEqual(aout, 200000)  # rachat annoncé par le projet pour août 2026
        au = date.fromisoformat(self.p["apex-token-2"]["au"])
        recents = sum(v for j, v in m.DEPOTS_APEX.items() if (au - date.fromisoformat(j)).days < 30)
        self.assertEqual((recents, round(self.p["apex-token-2"]["r30"], -2)), (171000, 22700))
        self.cite("apex-token-2", "171 000 APEX", "171,000 APEX", "22 700 $", "$22,700")

    def test_quickswap(self):
        jours = self.p["quickswap"]["quick_par_jour"]
        self.assertEqual(len(jours), 60)
        for j, v in jours.items():
            for n, x in v["retenus"].items():
                if j not in m.HORS_RACHATS:
                    self.assertEqual(x, max(0, v["recus"][n]))
                    self.assertLess(x, 2_000_000, f"{j} : gros mouvement à vérifier, puis à ranger dans HORS_RACHATS")
        self.assertEqual(round(self.p["quickswap"]["r30"], -2), 8700)
        self.cite("quickswap", "environ 8 700 $", "about $8,700")

    def test_maple(self):
        p = self.p["syrup"]
        self.assertEqual((p["r30"], p["rp"]), (132832, 146535))
        self.cite("syrup", "132 832 $", "$132,832", "1,84 M SYRUP", "1.84M SYRUP")

    def test_o1_confirme_defillama(self):
        o1 = self.controles["o1-exchange"]
        self.assertEqual(round(o1["o_gagnes"] / 1e6, 2), 0.57)
        self.assertLess(abs(o1["usd_30j"] / 237000 - 1), 0.02)
        self.cite("o1-exchange", "0,57 M O", "0.57M O")


if __name__ == "__main__":
    unittest.main()
