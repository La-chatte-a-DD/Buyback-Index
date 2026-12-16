import copy
import json
import unittest

import notes_e21 as n


def donnees():
    return (n.lire(n.ICI / "pilote_v3_resultats.json"), n.lire(n.ICI / "pilote_v3_retenu.json")["projets"],
            n.lire(n.ICI / "notes_e21_saisie.json"), n.lire(n.RACINE / "fiches.json"))


class TestNotesE21(unittest.TestCase):
    def test_fichier_a_jour(self):
        self.assertEqual((n.RACINE / "notes_e21.json").read_text(encoding="utf-8"),
                         n.texte_json(n.generer()))

    def test_site_inchange_tant_que_non_publie(self):
        self.assertIs(json.loads((n.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["publie"], False)

    def test_format_du_fichier(self):
        n.valider(json.loads((n.RACINE / "notes_e21.json").read_text(encoding="utf-8")))

    def test_pilotes(self):
        notes = n.generer()["notes"]
        attendu = {"hyperliquid": ("note", "100.0"), "uniswap": ("en_verification", "99.0"),
                   "thorchain": ("note", "10.3"), "meteora": ("en_verification", "2.9")}
        for ident, (statut, valeur) in attendu.items():
            self.assertEqual(notes[ident]["statut"], statut, ident)
            self.assertEqual(str(n.affiche(notes[ident]["score"])), valeur, ident)
        for ident, (bas, haut) in {"pump-fun": ("48.9", "56.8")}.items():
            self.assertEqual(notes[ident]["statut"], "hors_notation", ident)
            self.assertIsNone(notes[ident]["score"])
            self.assertEqual([str(n.affiche(v)) for v in notes[ident]["fourchette"]], [bas, haut], ident)

    def test_score_repris_du_pilote(self):
        resultats = donnees()[0]
        notes = n.generer()["notes"]
        for ident in ("hyperliquid", "uniswap", "thorchain", "meteora"):
            self.assertEqual(notes[ident]["score"], resultats["projets"][ident]["score_E21"])

    def test_circulation_officielle_hyperliquid(self):
        officielle = n.lire(n.ICI / "circulation_hyperliquid.json")
        c = n.generer()["notes"]["hyperliquid"]["circulation"]
        self.assertEqual((c["source"], c["debut"], c["fin"], c["sauts"]),
                         ("api_officielle", officielle["debut"], officielle["fin"], []))
        # Le pilote calcule lui-même avec la circulation reconstituée (CoinGecko ne sert que de contrôle).
        retenue = donnees()[0]["projets"]["hyperliquid"]["circulation_retenue"]
        self.assertEqual((retenue["serie"], retenue["facteur_dilution"]),
                         ("circulation_hyperliquid.json", officielle["facteur_dilution"]))
        # Baisse estimée ; dans le cas le moins favorable, la note doit rester la même au dixième.
        self.assertLessEqual(officielle["variation_fenetre"]["estimation"], 0)
        taux = n.lire(n.ICI / "pilote_v3_resultats.json")["projets"]["hyperliquid"]["taux_retenu_365j"]
        self.assertEqual(n.affiche(n.pilote.score(taux, officielle["facteur_dilution_prudent"])),
                         n.affiche(n.pilote.score(taux, officielle["facteur_dilution"])))

    def reconstitution_refusee(self, changer_saisie=None, changer_fichier=None):
        resultats, retenus, saisie, fiches = donnees()
        if changer_saisie:
            changer_saisie(saisie["projets"]["hyperliquid"])
        fichier = n.lire(n.ICI / "circulation_hyperliquid.json")
        if changer_fichier:
            changer_fichier(fichier)
        original = n.pilote.lire  # notes_e21 relit le fichier avec pilote_v3.lire_reconstitution
        n.pilote.lire = lambda chemin: fichier if chemin.name == "circulation_hyperliquid.json" else original(chemin)
        try:
            with self.assertRaises(n.ErreurNotes):
                n.construire(resultats, retenus, saisie, fiches)
        finally:
            n.pilote.lire = original

    def test_reconstitution_controlee(self):
        self.reconstitution_refusee(changer_fichier=lambda f: f.update(date_debut="2025-12-01"))
        self.reconstitution_refusee(changer_fichier=lambda f: f.update(facteur_dilution=0.9))
        # fichier régénéré après le calcul du pilote (ici, facteur prudent différent)
        self.reconstitution_refusee(changer_fichier=lambda f: f.update(facteur_dilution_prudent=0.98))
        self.reconstitution_refusee(changer_saisie=lambda s: s["circulation"].update(source="coingecko"))
        self.reconstitution_refusee(changer_saisie=lambda s: s.update(
            sauts=[{"dates": ["2026-05-27"], "explique": False}]))
        # la circulation reconstituée se règle dans pilote_v3_projets.json, plus dans la saisie
        self.reconstitution_refusee(changer_saisie=lambda s: s["circulation"].update(
            reconstitution="circulation_hyperliquid.json"))

    def refuse(self, changer):
        resultats, retenus, saisie, fiches = donnees()
        changer(resultats, saisie)
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches)

    def test_exclusions_et_texte_coherents(self):
        def texte_sans_exclusion(resultats, saisie):
            # règle sans exclusion pour Uniswap, mais texte d'exclusion resté dans la saisie
            retenu = resultats["projets"]["uniswap"]["retenu"]
            retenu["regle"]["exclusions"], retenu["exclusions_365j"], retenu["exclu_365j"] = [], [], 0.0

        def exclusion_sans_texte(resultats, saisie):
            saisie["projets"]["thorchain"]["exclusion"] = None  # exclusions datées, montant encore inconnu

        def retenu_en_erreur(resultats, saisie):
            resultats["projets"]["meteora"]["retenu"]["erreur"] = "Holders Revenue incomplet sur 30 j"

        def manuel(exclu, garder_texte):
            # Uniswap passé en règle manuelle (montants écrits à la main), sans exclusion datée
            def changer(resultats, saisie):
                retenu = resultats["projets"]["uniswap"]["retenu"]
                retenu["regle"] = {"regle": "manuel", "date_fin": resultats["date_fin"], "exclu_365j": exclu,
                                   **{k: retenu[k] for k in ("retenu_365j", "retenu_90j", "retenu_30j")}}
                retenu["exclu_365j"] = exclu
                del retenu["exclusions_365j"]
                if not garder_texte:
                    saisie["projets"]["uniswap"]["exclusion"] = None
            changer.__name__ = f"manuel_{exclu}_{garder_texte}"
            return changer

        def essai(changer):
            resultats, retenus, saisie, fiches = donnees()
            changer(resultats, saisie)
            retenus["uniswap"] = resultats["projets"]["uniswap"]["retenu"]["regle"]
            return lambda: n.construire(resultats, retenus, saisie, fiches)

        for changer in (texte_sans_exclusion, exclusion_sans_texte, retenu_en_erreur,
                        manuel(0.0, True),      # texte d'exclusion, mais rien d'exclu
                        manuel(None, False)):   # montant exclu pas encore chiffré, sans texte
            with self.assertRaises(n.ErreurNotes, msg=changer.__name__):
                essai(changer)()
        essai(manuel(596000000.0, True))()  # règle manuelle cohérente : acceptée
        essai(manuel(0.0, False))()

    def test_saut_coingecko_non_declare_refuse(self):
        def oublier(resultats, saisie):
            jour = resultats["projets"]["pump-fun"]["coingecko"]["evenements"][0]["date"]
            projet = saisie["projets"]["pump-fun"]
            projet["sauts"] = [s for s in projet["sauts"] if jour not in s["dates"]]
        self.refuse(oublier)

    def test_circulation_du_pilote_controlee(self):
        def erreur(resultats, saisie):
            resultats["projets"]["hyperliquid"]["circulation_retenue"] = {
                "serie": "circulation_hyperliquid.json", "erreur": "autre fenêtre", "facteur_dilution": n.pilote.NC}

        def autre_serie(resultats, saisie):
            # même facteur, mais ce n'est plus la série CoinGecko du pilote
            c = resultats["projets"]["uniswap"]["circulation_retenue"]
            c["debut"], c["fin"] = 2 * c["debut"], 2 * c["fin"]

        self.refuse(erreur)
        self.refuse(autre_serie)

    def test_sans_saut_non_explique(self):
        self.assertIsNone(n.regle_transition(100, 125, 0.5, [{"variation": 20, "explique": True}]))
        self.assertEqual(n.statut_et_score("coingecko", 40, None), ("en_verification", 40, None))

    def test_hausse_non_expliquee_change_la_note(self):
        # +25 % de circulation, dont 25 non expliqués : 40 avec le saut, 50 sans.
        regle = n.regle_transition(100, 125, 0.5, [{"variation": 25, "explique": False}])
        self.assertEqual((regle["score_sans_hausses"], regle["score_sans_baisses"]), (50, 40))
        self.assertEqual(n.statut_et_score("outil", 40, regle), ("hors_notation", None, [40, 50]))

    def test_notes_identiques_au_dixieme(self):
        # La baisse non expliquée ne change la note qu'au centième : le statut normal reste.
        regle = n.regle_transition(1000, 1000, 0.5, [{"variation": -0.4, "explique": False}])
        self.assertEqual(str(n.affiche(regle["score_sans_baisses"])), "50.0")
        self.assertEqual(n.statut_et_score("api_officielle", 50, regle), ("note", 50, None))

    def test_statut_selon_la_source(self):
        self.assertEqual(n.statut_et_score("outil", 10, None)[0], "note")
        self.assertEqual(n.statut_et_score("api_officielle", 10, None)[0], "note")
        self.assertEqual(n.statut_et_score("coingecko", 10, None)[0], "en_verification")
        with self.assertRaises(n.ErreurNotes):
            n.statut_et_score("coinmarketcap", 10, None)

    def test_publication_exige_toutes_les_fiches(self):
        resultats, retenus, saisie, fiches = donnees()
        saisie["publie"] = True
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches)

    def test_taux_incoherent_refuse(self):
        resultats, retenus, saisie, fiches = donnees()
        resultats["projets"]["uniswap"]["taux_retenu_90j"] = 0.5
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches)

    def test_retenu_modifie_sans_recalcul_refuse(self):
        resultats, retenus, saisie, fiches = donnees()
        retenus["meteora"]["exclusions"][0]["montant"] = 1
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches)

    def test_saut_inconnu_sans_variation_refuse(self):
        resultats, retenus, saisie, fiches = donnees()
        saisie["projets"]["uniswap"]["sauts"] = [{"dates": ["2026-01-01"], "explique": False}]
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches)

    def test_saut_explique_sans_explication_refuse(self):
        resultats, retenus, saisie, fiches = donnees()
        saisie["projets"]["thorchain"]["sauts"][0].pop("explication")
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches)

    def test_format_refuse_les_erreurs(self):
        bon = n.generer()
        for modifier in (lambda o: o.update(grille="v2"),
                         lambda o: o["notes"]["uniswap"].update(score=101),
                         lambda o: o["notes"]["meteora"].update(fourchette=[3, 2]),
                         lambda o: o["notes"]["thorchain"]["circulation"].update(source="cmc"),
                         lambda o: o["notes"]["hyperliquid"]["sources"][0].update(url="javascript:alert(1)")):
            objet = copy.deepcopy(bon)
            modifier(objet)
            with self.assertRaises(n.ErreurNotes):
                n.valider(objet)


if __name__ == "__main__":
    unittest.main()
