"""Tests de simulation_regles.py (sans réseau)."""
import json
import subprocess
import sys
import unittest

import pilote_v3 as pilote
import simulation_regles as sim


def actuelle(revenus=100.0, retenu=60.0, facteur=0.9):
    return {"score": 54.0, "revenus_usd": {"365j": revenus}, "retenu_usd": {"365j": retenu}, "facteur_dilution": facteur}


def lecture(**types):
    return {"libelles": types}


class Calcul(unittest.TestCase):
    def test_exemple_de_l_en_tete(self):
        entree = {"primes_revenus": ["Primes"], "primes_reverse": ["Primes"], "part_projet": {"valeur": 0.5, "fiabilite": "estime"},
                  "remarque": ""}
        r = sim.simuler(entree, actuelle(), lecture(Revenue={"Primes": 20}, HoldersRevenue={"Primes": 20}), (90, 100))
        self.assertAlmostEqual(r["simulee"], 22.5)
        self.assertEqual(r["fiabilite"], "estime")

    def test_plafond_avant_la_part_du_projet(self):
        self.assertAlmostEqual(sim.note(69, 175, 0.88, 1), 12)  # Origin : 12 % de 69 $, et non 21 $ sur 69 $

    def test_un_burn_paye_par_les_revenus_ne_compte_pas_deux_fois(self):
        brule = sim.simuler({"offre": {"sortis": 10}}, actuelle(100, 100), lecture(), (100, 100))
        verse = sim.simuler({}, actuelle(100, 100), lecture(), (100, 110))
        self.assertAlmostEqual(brule["simulee"], verse["simulee"])

    def test_offre_en_baisse_sans_emission(self):
        self.assertEqual(sim.simuler({}, actuelle(), lecture(), (100, 80))["facteur"], 1)

    def test_paie_d_un_travail_et_autre_token(self):
        entree = {"travail": ["Operateurs"], "autre_token": ["TCY"], "intermediaires": ["Parrains"]}
        r = sim.simuler(entree, actuelle(100, 60), lecture(SupplySideRevenue={"Operateurs": 50, "TCY": 50, "Parrains": 100}), (1, 1))
        self.assertAlmostEqual(r["simulee"], 30)
        self.assertAlmostEqual(r["avec_intermediaires"], 20)

    def test_hors_notation(self):
        r = sim.simuler({"hors_notation": "motif"}, actuelle(), lecture(), (1, 1))
        self.assertIsNone(r["simulee"])

    def test_libelle_absent_refuse(self):
        with self.assertRaises(ValueError):
            sim.simuler({"travail": ["Inconnu"]}, actuelle(), lecture(SupplySideRevenue={"Operateurs": 50}), (1, 1))

    def test_tokens_sortis(self):
        montants, prix = {"2026-01-01": 10, "2026-01-02": 10, "2026-01-04": 10}, {"2026-01-02": 2, "2026-01-03": 5}
        self.assertEqual(sim.tokens_sortis(montants, prix), (12, 1))  # 10/2 (premier prix), 10/2, 10/5 (dernier prix connu)
        self.assertEqual(sim.tokens_sortis(montants, prix, 0.5)[0], 6)

    def test_tokens_sortis_jamais_vides(self):
        with self.assertRaises(ValueError):
            sim.simuler({"offre": {"sortis_usd": {}}}, actuelle(), lecture() | {"sortis_par_jour": {"2026-01-01": 0}, "prix": {"2026-01-01": 1}}, (1, 1))

    def test_corrections_et_montants_saisis(self):
        entree = {"primes_usd": {"revenus": 20, "reverse": 20}, "travail_usd": 20, "offre": {"debut": 50, "entres": 50},
                  "corrections_reverse": [{"montant": 10, "fiabilite": "estime"}]}
        r = sim.simuler(entree, actuelle(100, 60), lecture(), (1, 1))
        self.assertAlmostEqual(r["simulee"], 25)  # (60 - 20 + 10) / (100 - 20 + 20) x 0,5
        self.assertEqual(r["fiabilite"], "estime")

    def test_fenetres_differentes_refusees(self):
        notes = {"date_fin": "2026-12-15", "date_debut": "2025-12-16", "notes": {"x": {"score": 1}}}
        with self.assertRaises(ValueError):
            sim.calculer({"projets": {"x": {}}}, notes, {"date_fin": "2026-12-14"}, {"date_fin": "2026-12-15"})

    def test_valeurs_impossibles(self):
        for valeurs in ((0, 1, 0, 1), (1, -1, 0, 1), (1, 1, 1.1, 1), (1, 1, 0, 0), (1, 1, 0, 1.1)):
            with self.assertRaises(ValueError):
                sim.note(*valeurs)
        with self.assertRaises(ValueError):
            sim.facteur(0, 1)


class Fichiers(unittest.TestCase):
    def setUp(self):
        self.entrees, self.rapport = pilote.lire(sim.ENTREES), pilote.lire(sim.SORTIE)

    def test_fiabilites_connues(self):
        for ident, e in self.entrees["projets"].items():
            for x in (e.get("part_projet"), e.get("offre")):
                if x and "fiabilite" in x:
                    self.assertIn(x["fiabilite"], sim.FIABILITES, ident)

    def test_aucune_cle_inconnue(self):
        cles = {*sim.FAMILLES, "primes_usd", "travail_usd", "fiabilite_revenus", "corrections_reverse", "part_projet", "offre", "hors_notation", "remarque"}
        offre = {"debut", "fin", "entres", "sortis", "sortis_usd", "fiabilite"}
        for ident, e in self.entrees["projets"].items():
            self.assertLessEqual(set(e), cles, ident)
            self.assertLessEqual(set(e.get("offre", {})), offre, ident)

    def test_note_refaite_a_la_main(self):
        for ident, p in self.rapport["projets"].items():
            if p["simulee"] is not None:
                attendu = min(p["reverse_usd"], p["revenus_usd"]) / p["revenus_usd"] * (1 - p["part_projet"]) * p["offre_debut"] / (p["offre_debut"] + p["tokens_entres"]) * 100
                self.assertAlmostEqual(p["simulee"], attendu, msg=ident)

    def test_a_jour(self):
        r = subprocess.run([sys.executable, "-B", str(sim.ICI / "simulation_regles.py"), "--verifier"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
