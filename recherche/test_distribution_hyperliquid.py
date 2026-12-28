"""Tests de distribution_hyperliquid.py, sans réseau."""
import json
import unittest
from datetime import date

import distribution_hyperliquid as d
import pilote_v3 as pilote


def envoi(jour, montant, payeur=d.PAYEUR, token="USDC"):
    return {"time": d.millisecondes(date.fromisoformat(jour)), "delta": {
        "type": "send", "token": token, "user": payeur, "destination": d.FONDS, "amount": str(montant)}}


class TestDistributionHyperliquid(unittest.TestCase):
    def test_seuls_les_versements_de_l_adresse_systeme(self):
        liste = [envoi("2026-12-03", 10), envoi("2026-11-03", 5), envoi("2026-12-04", 7, payeur="0x01"),
                 envoi("2026-12-05", 9, token="KNTQ")]
        self.assertEqual([(v["jour"], v["usdc"]) for v in d.versements(liste)], [("2026-11-03", 5.0), ("2026-12-03", 10.0)])

    def test_interets_comptes_quand_ils_sont_verses(self):
        fin = date(2026, 12, 15)
        interets = {"2026-10-31": 40.0, "2026-12-01": 20.0, "2026-12-16": 99.0}
        recus = [{"jour": "2026-11-03", "usdc": 30.0}, {"jour": "2026-12-16", "usdc": 50.0}]
        r = d.calculer({"365j": 1000, "90j": 500, "30j": 100}, interets, recus, fin)
        self.assertEqual([r[k]["retenu"] for k in ("365j", "90j", "30j")], [970, 470, 80])

    def test_montants_reportes_dans_la_regle(self):
        mesure = json.loads(d.SORTIE.read_text(encoding="utf-8"))
        regle = pilote.lire(pilote.ICI / "pilote_v3_retenu.json")["projets"]["hyperliquid"]
        for cle in ("date_fin", "retenu_365j", "retenu_90j", "retenu_30j"):
            self.assertEqual(regle[cle], mesure[cle], cle)
        p = mesure["periodes"]["365j"]
        self.assertAlmostEqual(regle["exclu_365j"], p["interets_comptes"] - p["interets_verses"], 2)


if __name__ == "__main__":
    unittest.main()
