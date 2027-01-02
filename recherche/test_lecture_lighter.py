"""Chiffres de la fiche Lighter (burn du 02/01/2027), refaits depuis lecture_lighter.json."""
import unittest

import lecture_lighter as r
import test_relecture_lot2 as lot2


class Lighter(lot2.Relecture):
    JOUR, SCRIPT = "2027-01-02", r

    def setUp(self):
        super().setUp()
        self.l = self.p["lighter"]

    def total(self, trimestre, de, vers):
        return sum(m["lit"] for m in self.l["mouvements"] if (m["trimestre"], m["de"], m["vers"]) == (trimestre, de, vers))

    def test_le_fichier_suit_la_liste(self):
        self.assertEqual([(m["trimestre"], m["de"], m["vers"], m["tx"]) for m in self.l["mouvements"]], list(r.MOUVEMENTS))
        self.assertEqual([m["date"] for m in self.l["mouvements"]], sorted(m["date"] for m in self.l["mouvements"]))

    def test_meme_montant_a_chaque_mouvement(self):
        for trimestre, montant in (("2026-T2", 15638702), ("2026-T3", 2452017), ("2026-T4", 5291257)):
            with self.subTest(trimestre):
                self.assertEqual(self.total(trimestre, r.NON_DISTRIBUES, r.BURNS), montant)
                self.assertEqual(self.total(trimestre, r.BURNS, r.MORT), montant)
                self.assertEqual(self.total(trimestre, r.CONTRAT, r.BURNS), montant)
                # Dernier trimestre : les LIT rachetés sont arrivés, et n'étaient pas encore repartis.
                self.assertEqual(self.total(trimestre, r.BURNS, r.RACHETES), 0 if trimestre == "2026-T4" else montant)
        self.assertEqual(self.l["portefeuille_des_burns"], 5291257)

    def test_chiffres_cites(self):
        self.assertEqual(self.fiches["lighter"]["devenir"]["garde"], "en_partie")
        self.assertIn("Tokens réutilisables", [a["fr"] for a in self.fiches["lighter"]["alertes"]])
        self.nombre("lighter", self.l["adresse_de_burn"], "23,381,977", "LIT", 0, 1)
        self.nombre("lighter", self.l["non_distribues"]["solde"], "226.5", "M LIT")
        self.nombre("lighter", self.l["rachetes"]["recus"], "18.1", "M LIT")
        self.nombre("lighter", self.l["rachetes"]["envoyes"], "17.9", "M LIT")
        self.assertEqual((round(self.l["non_distribues"]["recus"] / 1e6, 1), self.l["non_distribues"]["recus_le"][:10]), (250.0, "2026-01-07"))
        unique, retour = self.l["rachetes"]["suivies"]
        self.assertEqual((unique["vers"][:6], unique["vers"][-4:], retour["vers"]), ("0xcd53", "ca7b", r.CONTRAT))
        self.nombre("lighter", unique["lit"], "6.0", "M LIT")
        self.nombre("lighter", retour["lit"], "2.3", "M LIT")
        self.assertEqual(self.l["signatures_du_portefeuille_des_burns"], [2, 3])
        self.assertFalse(self.l["rachetes"]["contrat"])
        self.cite("lighter", "15,6 M LIT le 10 juil. 2026", "2,45 M le 9 oct. 2026", "5,29 M le 2 janv. 2027",
                  "15.6M LIT on July 10, 2026", "2.45M on Oct 9, 2026", "5.29M on Jan 2, 2027", r.NON_DISTRIBUES, r.BURNS, r.RACHETES)


if __name__ == "__main__":
    unittest.main()
