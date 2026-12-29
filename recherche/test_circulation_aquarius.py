import json
import unittest
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from unittest import mock

import circulation_aquarius as c
import pilote_v3 as pilote

J = lambda jour, heure=0: datetime(2026, 1, jour, heure, tzinfo=timezone.utc)


def effet(quand, montant, sens="account_credited", emetteur=c.EMETTEUR):
    return {"created_at": quand.isoformat().replace("+00:00", "Z"), "type": sens, "asset_code": "AQUA",
            "asset_issuer": emetteur, "amount": str(montant)}


class TestCirculationAquarius(unittest.TestCase):
    def test_mouvements(self):
        """Seuls les AQUA de l'émetteur comptent, à partir de la date voulue ; compte sans historique : rien."""
        page = {"_embedded": {"records": [effet(J(5), 10), effet(J(4), 3, "account_debited"),
                                          effet(J(4), 99, emetteur="FAUX"), effet(J(1), 50)]}}
        with mock.patch.object(c, "lire", return_value=page):
            self.assertEqual(c.mouvements("G", J(2)), [(J(5), 10), (J(4), -3)])
        with mock.patch.object(c, "lire", side_effect=HTTPError("u", 404, "", None, None)):
            self.assertEqual(c.mouvements("G", J(2)), [])

    def test_sorties(self):
        """Rythme relevé une fois par semaine, relié par une droite entre deux relevés."""
        rythme = [(J(2), 10), (J(3), 20)]
        self.assertAlmostEqual(c.sorties(rythme, J(2), J(3)), 24 * 15)
        self.assertAlmostEqual(c.sorties(rythme, J(1), J(4)), 24 * (10 + 15 + 20))

    def test_registre(self):
        heure = lambda chemin: {"closed_at": (J(1) + timedelta(seconds=5 * int(chemin.split("/")[-1]))).isoformat()}
        with mock.patch.object(c, "lire", side_effect=heure):
            trouve = c.registre_a(J(1, 10), ((0, J(1)), (20000, J(1) + timedelta(seconds=100000))))
        self.assertLessEqual(abs(trouve * 5 - 36000), 10)

    def test_lecture(self):
        """Soldes d'aujourd'hui, moins ce qui est entré depuis, plus ce qui est sorti depuis."""
        soldes = dict.fromkeys(c.COMPTES, 0) | {"votes": 100, c.DISTRIBUTEUR: 50}
        mouvements = {n: [] for n in c.COMPTES} | {"votes": [(J(3), -30), (J(1), -5)], c.DISTRIBUTEUR: [(J(3), 20)]}
        etat = {"lu": J(4), "soldes": soldes, "existants": 1000, "mouvements": mouvements, "detruits": [(J(3), 7)],
                "rythme": [(J(1), 1)]}
        lue = c.lecture("2026-01-02", etat)
        self.assertEqual((lue["soldes"]["votes"], lue["soldes"][c.DISTRIBUTEUR]), (130, 50 - 20 + 48))
        self.assertEqual((lue["aqua_existants"], lue["circulation"]), (1007, 1007 - 130 - 78))

    def test_controle_coingecko(self):
        debut, fin = {"date": "a", "circulation": 800}, {"date": "b", "circulation": 1000}
        objet = c.construire(debut, fin, [(fin, 1000.5)], 100)
        self.assertEqual((objet["facteur_dilution"], objet["facteur_sans_ce_compte"]), (0.8, 800 / 900))
        for controles in ([], [(fin, 1010)]):
            with self.assertRaises(ValueError):
                c.construire(debut, fin, controles, 100)

    def test_fichier_enregistre(self):
        """Le fichier publié est cohérent, et ses chiffres sont ceux cités dans la fiche."""
        o = json.loads((c.ICI / "circulation_aquarius.json").read_text(encoding="utf-8"))
        self.assertEqual({x["date"]: x["coingecko"] for x in o["controles_coingecko"]}, c.RELEVES)
        self.assertLess(max(x["ecart_pct"] for x in o["controles_coingecko"]), 0.06)
        for lue, valeur in zip(o["lectures"], (o["debut"], o["fin"])):
            self.assertEqual(set(lue["soldes"]), set(c.COMPTES))
            self.assertLessEqual(abs(lue["aqua_existants"] - sum(lue["soldes"].values()) - valeur), len(c.COMPTES))
        self.assertEqual((round(o["debut"] / 1e9, 1), round(o["fin"] / 1e9, 1)), (37.6, 44.7))
        sortis = [m["aqua"] for m in o["mouvements"]["investisseurs"] if m["aqua"] < -1e6]
        self.assertEqual(sorted(sortis), [-4105360000, -1000000000])
        self.assertEqual((round(o["nouveau_compte"]["solde"] / 1e9, 1), len(o["nouveau_compte"]["signataires_communs"])), (4.1, 3))
        taux = pilote.lire(pilote.RESULTATS)["projets"]["aquarius"]["taux_retenu_365j"]
        self.assertEqual(round(taux * o["facteur_sans_ce_compte"] * 100, 1), 92.3)


if __name__ == "__main__":
    unittest.main()
