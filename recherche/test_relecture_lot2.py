"""Les chiffres on-chain cités dans fiches.json (relecture du 01/01/2027, lot 2), refaits depuis relecture_lot2.json."""
import json
import unittest

import relecture_lot2 as r

RACINE = r.FICHIER.parent.parent


class Relecture(unittest.TestCase):
    JOUR, SCRIPT = "2027-01-01", r

    def setUp(self):
        self.p = json.loads(self.SCRIPT.FICHIER.read_text(encoding="utf-8"))["projets"]
        fiches = json.loads((RACINE / "fiches.json").read_text(encoding="utf-8"))["fiches"]
        self.fiches = {f["id"]: f for f in fiches}

    def cite(self, projet, *textes):
        """Tant que la fiche porte la date de cette relecture, elle cite ces chiffres en français et en anglais."""
        fiche = self.fiches[projet]
        if fiche["verifie_le"] != self.JOUR:
            self.skipTest("fiche relue depuis")
        contenu = json.dumps(fiche, ensure_ascii=False)
        for texte in textes:
            self.assertIn(texte, contenu, projet)

    def nombre(self, projet, valeur, attendu, unite, decimales=1, diviseur=1e6):
        """La valeur lue, arrondie, est bien celle que cite la fiche dans les deux langues."""
        texte = f"{valeur / diviseur:,.{decimales}f}"
        self.assertEqual(texte, attendu, projet)
        francais = texte.replace(",", " ").replace(".", ",")
        self.cite(projet, f"{francais} {unite}".strip(), f"{texte}{'' if unite[:2] in ('M ', 'B ') else ' '}{unite}".strip())


class Lot2(Relecture):
    def test_near(self):
        p = self.p["near"]
        self.nombre("near", p["multisig_des_rachats"], "3.13", "M NEAR", 2)
        self.assertEqual(round(p["multisig_avant"] / 1e6, 2), 2.94)
        self.assertEqual((round(p["ajoutes_au_multisig"] / 1e6, 2), round(p["offre_en_plus"] / 1e6, 2)), (0.19, 1.24))
        self.assertEqual(round(p["ajoutes_au_multisig"] / p["offre_en_plus"], 2), 0.15)
        self.cite("near", "~0,15", "~0.15", "0,19 M NEAR", "1.24M NEAR")

    def test_jupiter(self):
        p = self.p["jupiter"]
        self.nombre("jupiter", p["litterbox"], "206.6", "M JUP")
        self.assertEqual(round(p["litterbox"] / p["offre_totale"] * 100), 3)
        self.assertEqual(round(p["offre_totale"] / 1e9, 2), 6.86)
        self.assertEqual(self.fiches["jupiter"]["devenir"]["garde"], "oui")

    def test_ore(self):
        offre = self.p["ore"]["offre_totale"]
        self.assertEqual(round(offre, -2), 538300)
        self.cite("ore", "538 300 ORE", "538,300 ORE")
        archive = json.loads((RACINE / "archivage/jours/2026-12-15.json").read_text(encoding="utf-8"))["fiches"]
        avant = next(float(f["coingecko"]["total"]) for f in archive if f["id"] == "ore")
        self.assertEqual(round((offre / avant - 1) * 100, 1), 1.5)
        self.cite("ore", "1,5 %", "1.5%")

    def test_gmx(self):
        p = self.p["gmx"]
        self.assertEqual((round(p["multisig_gouvernance"], -2), round(p["timelock"], -2)), (523800, 142700))
        self.cite("gmx", "523 800 GMX", "523,800 GMX", "142 700 GMX", "142,700 GMX", r.SAFE_GMX[-4:].upper())

    def test_venice(self):
        burn = self.p["venice"]["burn"]
        self.assertEqual((burn["vvv"], burn["date"][:10]), (22127, "2026-12-07"))
        self.cite("venice", "22 127 VVV", "22,127 VVV", burn["tx"])

    def test_curve(self):
        p = self.p["curve"]
        frais = sum(p["frais_par_semaine_crvusd"].values())
        self.assertEqual((len(p["frais_par_semaine_crvusd"]), round(frais, -4)), (5, 570000))
        self.cite("curve", "570 000 crvUSD", "570,000 crvUSD")
        self.nombre("curve", p["crv_bloques"], "841", "M CRV", 0)
        self.assertEqual(round(p["crv_bloques"] / p["offre_totale"] * 100), 34)

    def test_reserves_et_portefeuilles(self):
        self.nombre("pyth", self.p["pyth"]["tresor"], "81.4", "M PYTH")
        self.assertEqual(self.p["pyth"]["conseil"], 0)
        self.nombre("debridge", self.p["debridge"]["reserve_fund"], "769.9", "M DBR")
        self.assertEqual(round(self.p["debridge"]["reserve_fund"] / self.p["debridge"]["offre_totale"] * 100, 1), 7.7)
        self.assertEqual(round(self.p["derive"]["portefeuille_de_rachat"], -2), 211800)
        self.cite("derive", "211 800 DRV", "211,800 DRV")

    def test_raydium_garde_tout(self):
        p = self.p["raydium"]
        self.nombre("raydium", p["adresse_de_rachat"], "90.0", "M RAY")
        self.assertLess(555_000_000 - p["offre_totale"], 2800)  # 555 M RAY créés au lancement
        self.assertLess(p["adresse_de_burn"], 1)
        self.assertEqual(round((p["adresse_de_rachat"] - 89773112) / 1e3), 252)  # notes_e21.json : solde du 18/12/2026
        self.assertEqual(self.fiches["raydium"]["devenir"]["garde"], "oui")

    def test_geodnet(self):
        p = self.p["geodnet"]
        self.assertAlmostEqual(p["total_brule"], p["polygon"] + p["solana"])
        self.nombre("geodnet", p["total_brule"], "79.3", "M GEOD")
        self.cite("geodnet", "41,7 M", "41.7M", "37,5 M", "37.5M")
        self.assertEqual((round(p["polygon"] / 1e6, 1), round(p["solana"] / 1e6, 1)), (41.7, 37.5))

    def test_meteora(self):
        p = self.p["meteora"]
        self.assertEqual([round(c / 1000) for c in p["cycles_usdc"]], [262, 703, 520, 370, 331])
        self.cite("meteora", "262 000, 703 000, 520 000, 370 000 puis 331 000", "262,000, 703,000, 520,000, 370,000, then 331,000")
        self.nombre("meteora", p["portefeuille_de_rachat"], "30.9", "M MET")


if __name__ == "__main__":
    unittest.main()
