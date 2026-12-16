import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pilote_v3 as p


class TestPilote(unittest.TestCase):
    def test_evenements(self):
        debut = date(2026, 1, 1)
        offre = {debut + i * p.JOUR: v for i, v in
                 [(0, 100), (1, 110), (30, 110), (31, 55)]}
        brutes = p.alertes(offre)
        sauts, derives = p.evenements(brutes)
        self.assertEqual([(a["date"], a["variation_pct"], a["alertes_30j"]) for a in sauts],
                         [("2026-01-02", 10, 1), ("2026-02-01", -50, 1)])
        self.assertEqual(derives, [])
        self.assertEqual(len(brutes), 3)

    def test_derive_lente(self):
        brutes = [{"date": jour, "jours": n, "variation_pct": v} for jour, n, v in [
            ("2026-01-10", 7, 6), ("2026-01-17", 7, 8),
            ("2026-02-01", 30, -12), ("2026-02-09", 7, 7)]]
        sauts, derives = p.evenements(brutes)
        self.assertEqual(sauts, [])
        self.assertEqual(len(derives), 2)
        self.assertEqual(derives[0], {
            "premiere_alerte": "2026-01-10", "derniere_alerte": "2026-02-01",
            "variation_pct": -12, "nombre_alertes": 3,
        })
        self.assertEqual(derives[1]["nombre_alertes"], 1)

    def test_dilution(self):
        self.assertEqual(p.dilution(1000, 1250), 0.8)

    def test_baisse(self):
        self.assertEqual(p.dilution(1000, 900), 1)

    def test_plafond_avant_dilution(self):
        self.assertEqual(p.score(p.taux(150, 100), 0.8), 80)

    def test_revenu_nul_ou_absent(self):
        for revenu in (0, None, 1e-320):  # 1e-320 : la division déborde (infini)
            self.assertEqual(p.taux(5e10, revenu), "non calculable")

    def test_retenu_absent(self):
        self.assertEqual(p.score(p.taux(None, 100, True), 1), "à compléter")

    def test_jour_manquant(self):
        fin = date(2026, 1, 3)
        anomalies = []
        points = {fin: 4, fin - 2 * p.JOUR: 0, fin - 3 * p.JOUR: 7}
        self.assertEqual(p.fenetre(points, fin, 3, "HR", anomalies),
                         {"somme": 4, "jours_manquants": 1})
        self.assertEqual(len(anomalies), 1)
        self.assertIsNone(p.fenetre({}, fin, 1, "HR", anomalies)["somme"])

    def test_rangs(self):
        projets = {i: {"score_v2": i, "score_E2_brut": 6-i, "score_E21": p.ATTENTE}
                   for i in range(1, 6)}
        rangs, changements = p.classement(projets)
        self.assertEqual(rangs["score_v2"][5], 1)
        self.assertEqual(rangs["score_E21"][5], p.ATTENTE)
        self.assertEqual(list(changements.values()), [{"projets_compares": 5, "changements": 4},
                                                      {"projets_compares": 0, "changements": 0}])

    def test_rangs_parmi_les_projets_chiffres(self):
        # un projet non calculable n'efface plus les rangs des autres
        projets = {"a": {"score_v2": 50, "score_E2_brut": 30, "score_E21": 30},
                   "b": {"score_v2": 60, "score_E2_brut": p.NC, "score_E21": p.ATTENTE},
                   "c": {"score_v2": 40, "score_E2_brut": 70, "score_E21": 20}}
        rangs, changements = p.classement(projets)
        self.assertEqual(rangs["score_E2_brut"], {"a": 2, "b": p.NC, "c": 1})
        self.assertEqual(rangs["score_E21"], {"a": 1, "b": p.ATTENTE, "c": 2})
        self.assertEqual(changements["score_v2 → score_E2_brut"], {"projets_compares": 2, "changements": 2})
        self.assertEqual(changements["score_E2_brut → score_E21"], {"projets_compares": 2, "changements": 2})

    @patch("pilote_v3.time.sleep")
    @patch("pilote_v3.urlopen")
    def test_limite_gecko(self, ouvrir, pause):
        ouvrir.side_effect = p.HTTPError("https://example.org", 429, "limite", {}, None)
        self.assertEqual(p.obtenir("https://example.org", "test", [], True), {})
        self.assertEqual(ouvrir.call_count, 6)
        self.assertEqual(pause.call_count, 5)
        pause.assert_called_with(60)

    def test_alerte_jour(self):
        debut = date(2026, 1, 1)
        for valeur in (104, 96):
            alertes = p.alertes({debut: 100, debut + p.JOUR: valeur})
            self.assertEqual([a["jours"] for a in alertes], [1])
            self.assertEqual(alertes[0]["variation_pct"], valeur - 100)

    def test_alerte_mois(self):
        offre = {date(2026, 1, 1) + i * p.JOUR: 100 * 1.004 ** i for i in range(31)}
        self.assertEqual([a["jours"] for a in p.alertes(offre)], [30])

    @patch("pilote_v3.obtenir")
    def test_remplacement(self, obtenir):
        fin = date(2026, 1, 1)
        for decalage in (1, 2, 3, 4):
            debut = fin - (365 - decalage) * p.JOUR
            jours = [debut, debut + p.JOUR, fin]
            ts = [(j - date(1970, 1, 1)).days * 86400000 for j in jours]
            obtenir.return_value = {"prices": [(t, 1) for t in ts],
                                    "market_caps": list(zip(ts, (100, 110, 125)))}
            c = p.circulation("test", fin, [])
            self.assertEqual(c["date_debut_utilisee"], str(debut) if decalage <= 3 else "introuvable")
            self.assertEqual(c["facteur_dilution"], 0.8 if decalage <= 3 else p.NC)

    @patch("pilote_v3.time.sleep")
    @patch("pilote_v3.urlopen")
    def test_nouvel_essai_seulement_sur_erreur_passagere(self, ouvrir, pause):
        ouvrir.side_effect = p.HTTPError("https://example.org", 503, "panne", {}, None)
        self.assertEqual(p.obtenir("https://example.org", "test", []), {})
        self.assertEqual(ouvrir.call_count, 4)
        pause.assert_called_with(10)
        ouvrir.reset_mock()
        pause.reset_mock()
        for code in (400, 600):  # ni une limite de débit, ni une panne 5xx : pas de nouvel essai
            ouvrir.reset_mock()
            ouvrir.side_effect = p.HTTPError("https://example.org", code, "refus", {}, None)
            anomalies = []
            self.assertEqual(p.obtenir("https://example.org", "test", anomalies), {})
            self.assertEqual((ouvrir.call_count, pause.call_count, len(anomalies)), (1, 0, 1), code)

    @patch("pilote_v3.urlopen")
    def test_reponse_d_erreur_fermee(self, ouvrir):
        corps = io.BytesIO(b"limite")
        ouvrir.side_effect = p.HTTPError("https://example.org", 400, "refus", {}, corps)
        p.obtenir("https://example.org", "test", [])
        self.assertTrue(corps.closed)


def fiche(ident, score=50):
    return {"id": ident, "nom": ident.upper(), "gecko_id": f"gecko-{ident}", "score": score}


def mesures(revenu, hr, frais):
    def periode(somme):
        return {f"{n}j": {"somme": somme, "jours_manquants": 0} for n in p.DUREES}
    return {"Fees": periode(frais), "Revenue": periode(revenu), "HoldersRevenue": periode(hr)}


COINGECKO = {"url": "u", "date_debut_utilisee": "2026-01-01", "circulation_debut": 100.0,
             "circulation_fin": 125.0, "facteur_dilution": 0.8, "evenements": [], "derives_lentes": []}
RECONSTITUTION = {"date_debut": "2026-01-01", "date_fin": "2026-12-31", "debut": 125.0, "fin": 125.0,
                  "facteur_dilution": 1, "facteur_dilution_prudent": 0.99}


class TestPiloteGeneralise(unittest.TestCase):
    def test_une_entree_par_fiche(self):
        fiches = {"fiches": [fiche("a"), fiche("b")]}
        bons = {"projets": {"b": {"defillama": None}, "a": {"defillama": "sa", "comparaison": ["pa"]}}}
        self.assertEqual([i for i, _, _ in p.projets_a_calculer(fiches, bons)], ["b", "a"])
        mauvais = [
            {"a": {"defillama": "sa"}},  # fiche b oubliée
            {"a": {"defillama": "sa"}, "b": {"defillama": None}, "c": {"defillama": "sc"}},  # pas de fiche c
            {"a": {"defillama": "sa", "slug": "x"}, "b": {"defillama": None}},  # champ inconnu
            {"a": {}, "b": {"defillama": None}},  # slug absent
            {"a": {"defillama": "sa", "comparaison": ["sa"]}, "b": {"defillama": None}},
            {"a": {"defillama": "sa"}, "b": {"defillama": None, "comparaison": ["pb"]}},
            {"a": {"defillama": "sa", "reconstitution": "../a.json"}, "b": {"defillama": None}},
            {"a": "sa", "b": {"defillama": None}},  # réglage qui n'est pas un objet
        ]
        for projets in mauvais:
            with self.assertRaises(ValueError, msg=projets):
                p.projets_a_calculer(fiches, {"projets": projets})
        with self.assertRaises(ValueError):  # clé inconnue à la racine
            p.projets_a_calculer(fiches, dict(bons, projet={}))

    def test_regles_des_montants_retenus_controlees(self):
        liste = [("a", fiche("a"), {"defillama": "sa"}), ("b", fiche("b"), {"defillama": None})]
        exclusion = {"date": "2026-03-31", "montant": 940043, "dans_holders_revenue": True, "raison": "rachat gardé"}
        regle = {"regle": "holders_revenue", "exclusions": [exclusion], "statut": "texte libre", "sources": []}
        manuel = {"regle": "manuel", "date_fin": "2026-12-15", "retenu_365j": 10, "retenu_90j": 2.5,
                  "retenu_30j": None, "exclu_365j": 0}
        self.assertEqual(p.verifier_retenus({"projets": {"a": regle, "b": manuel}}, liste), {"a": regle, "b": manuel})
        mauvais = [
            {"c": regle},  # identifiant inconnu (faute de frappe)
            {"a": dict(regle, regle="revenue")},
            {"a": dict(regle, exclusions=None)},
            {"a": dict(regle, montant=12)},  # champ inconnu
            {"a": dict(regle, exclusions=[dict(exclusion, date="31/03/2026")])},
            {"a": dict(regle, exclusions=[dict(exclusion, montant=-1)])},
            {"a": dict(regle, exclusions=[dict(exclusion, montant=float("nan"))])},
            {"a": dict(regle, exclusions=[dict(exclusion, montant=float("inf"))])},
            {"a": dict(regle, exclusions=[dict(exclusion, montant=10 ** 400)])},  # trop grand pour un nombre à virgule
            {"a": dict(regle, exclusions=[dict(exclusion, dans_holders_revenue="oui")])},
            {"a": dict(regle, exclusions=[dict(exclusion, raison=" ")])},
            {"a": dict(regle, exclusions=[{k: v for k, v in exclusion.items() if k != "raison"}])},
            {"b": dict(manuel, retenu_90j=-1)},
            {"b": dict(manuel, retenu_30j="12")},
            {"b": dict(manuel, retenu_365j=float("inf"))},
            {"b": {k: v for k, v in manuel.items() if k != "date_fin"}},
            {"b": {k: v for k, v in manuel.items() if k != "exclu_365j"}},
            {"a": [10, 2.5, None, 0]},
        ]
        for projets in mauvais:
            with self.assertRaises(ValueError, msg=projets):
                p.verifier_retenus({"projets": projets}, liste)
        for fichier in ([regle], {"a": regle},  # pas d'objet « projets »
                        {"a_propos": "x", "projets": {"a": regle}, "projet": {}}):  # clé inconnue à la racine
            with self.assertRaises(ValueError, msg=fichier):
                p.verifier_retenus(fichier, liste)

    def test_retenu_selon_la_regle(self):
        fin = date(2026, 12, 31)
        hr = {f"{n}j": {"somme": 1000 * n, "jours_manquants": 0} for n in p.DUREES}

        def exclusion(jour, montant, dedans):
            return {"date": jour, "montant": montant, "dans_holders_revenue": dedans, "raison": "test"}

        regle = {"regle": "holders_revenue", "exclusions": [
            exclusion("2026-12-31", 7, True),     # dernier jour : dans les trois périodes
            exclusion("2026-10-03", 20, True),    # dans 90 j (premier jour de la période), pas dans 30 j
            exclusion("2026-10-02", 300, True),   # veille des 90 j : seulement dans 365 j
            exclusion("2026-01-01", 4000, False), # premier jour des 365 j, hors Holders Revenue
            exclusion("2025-12-31", 50000, True), # veille des 365 j : ignorée
        ]}
        r = p.retenu_calcule(regle, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"]),
                         (365000 - 7 - 20 - 300, 90000 - 7 - 20, 30000 - 7))
        self.assertEqual(r["exclu_365j"], 7 + 20 + 300 + 4000)
        self.assertEqual(len(r["exclusions_365j"]), 4)
        self.assertNotIn("erreur", r)
        # exclusion pas encore chiffrée : montant exclu inconnu ; si elle est à retirer, retenu impossible
        r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": [exclusion("2026-06-01", None, False)]}, hr, fin)
        self.assertEqual((r["exclu_365j"], r["retenu_365j"]), (None, 365000))
        r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": [exclusion("2026-06-01", None, True)]}, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"]), (None, 90000))
        self.assertIn("non chiffrée", r["erreur"])
        # exclusions plus grandes que le Holders Revenue, ou Holders Revenue incomplet
        r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": [exclusion("2026-12-30", 40000, True)]}, hr, fin)
        self.assertIsNone(r["retenu_30j"])
        self.assertIn("plus grandes", r["erreur"])
        incomplet = dict(hr, **{"30j": {"somme": 20000, "jours_manquants": 3}})
        r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": []}, incomplet, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_30j"]), (365000, None))
        self.assertIn("incomplet", r["erreur"])
        # chaque montant est fini mais leur somme déborde (nombres à virgule ou entiers) : pas d'infini
        for grand in (1e308, 10 ** 308):
            for dedans in (False, True):
                r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": [
                    exclusion("2026-06-01", grand, dedans), exclusion("2026-06-02", grand, dedans)]}, hr, fin)
                self.assertIsNone(r["exclu_365j"])
                self.assertIn("trop grande", r["erreur"])
                self.assertEqual(r["retenu_365j"], None if dedans else 365000)
                p.texte_json(r)  # l'écriture ne peut pas échouer
        # montants écrits à la main : seulement pour leur fenêtre
        manuel = {"regle": "manuel", "date_fin": "2026-12-31", "retenu_365j": 10, "retenu_90j": 5,
                  "retenu_30j": None, "exclu_365j": 0}
        self.assertEqual(p.retenu_calcule(manuel, hr, fin)["retenu_365j"], 10)
        r = p.retenu_calcule(dict(manuel, date_fin="2026-12-30"), hr, fin)
        self.assertIsNone(r["retenu_365j"])
        self.assertIn("2026-12-30", r["erreur"])
        # pas de règle : « à compléter »
        r = p.retenu_calcule(None, hr, fin)
        self.assertEqual(p.calculs(mesures(100, 50, 200), r, 1)["score_E21"], p.ATTENTE)

    def test_reglages_du_depot_complets(self):
        liste = p.projets_a_calculer(p.lire(p.RACINE / "fiches.json"), p.lire(p.ICI / "pilote_v3_projets.json"))
        self.assertEqual(len(liste), len(p.lire(p.RACINE / "fiches.json")["fiches"]))
        regles = p.verifier_retenus(p.lire(p.ICI / "pilote_v3_retenu.json"), liste)
        self.assertTrue(all(r["regle"] == "holders_revenue" for r in regles.values()))

    def test_reconstitution_controlee(self):
        def lecture(**changements):
            with patch("pilote_v3.lire", return_value=dict(RECONSTITUTION, **changements)):
                return p.lire_reconstitution("x.json", "2026-01-01", "2026-12-31")

        self.assertEqual(lecture()["facteur_dilution_prudent"], 0.99)
        for changements in ({"date_debut": "2026-01-02"}, {"date_fin": "2026-12-30"}, {"debut": None},
                            {"fin": 0}, {"facteur_dilution": 0.9}, {"facteur_dilution_prudent": 0},
                            {"debut": 100.0, "facteur_dilution": 0.8, "facteur_dilution_prudent": 0.9},
                            {"debut": float("inf")}, {"facteur_dilution_prudent": float("nan")}):
            with self.assertRaises(ValueError, msg=changements):
                lecture(**changements)
        for contenu in (None, [], "texte"):  # JSON valide mais pas un objet (relecture Codex du 16/12)
            with patch("pilote_v3.lire", return_value=contenu), self.assertRaises(ValueError, msg=contenu):
                p.lire_reconstitution("x.json", "2026-01-01", "2026-12-31")

    def test_circulation_retenue(self):
        r = p.circulation_retenue({"defillama": "x"}, COINGECKO, "2026-12-31")
        self.assertEqual((r["serie"], r["debut"], r["facteur_dilution"], r["facteur_dilution_prudent"]),
                         ("coingecko", 100.0, 0.8, None))
        reglage = {"defillama": "x", "reconstitution": "x.json"}
        with patch("pilote_v3.lire", return_value=RECONSTITUTION):
            r = p.circulation_retenue(reglage, COINGECKO, "2026-12-31")
        self.assertEqual((r["serie"], r["debut"], r["facteur_dilution"], r["facteur_dilution_prudent"]),
                         ("x.json", 125.0, 1, 0.99))
        # fichier absent ou sur une autre fenêtre : pas d'arrêt, mais note non calculable et erreur notée
        # fichier absent, sur une autre fenêtre ou qui n'est pas un objet JSON : pas d'arrêt du pilote
        for lecture, fin in (({"side_effect": FileNotFoundError("absent")}, "2026-12-31"),
                             ({"return_value": RECONSTITUTION}, "2026-12-30"),
                             ({"return_value": None}, "2026-12-31"), ({"return_value": []}, "2026-12-31")):
            with patch("pilote_v3.lire", **lecture):
                r = p.circulation_retenue(reglage, COINGECKO, fin)
            self.assertEqual(r["facteur_dilution"], p.NC)
            self.assertTrue(r["erreur"])

    def test_calcul_des_projets(self):
        liste = [("a", fiche("a"), {"defillama": "sa", "comparaison": ["pa"]}),
                 ("b", fiche("b"), {"defillama": None}),
                 ("c", fiche("c"), {"defillama": "sc", "reconstitution": "c.json"}),
                 ("d", fiche("d"), {"defillama": "sd"})]
        donnees = {"a": {"defillama": {"sa": mesures(100, 50, 200), "pa": mesures(200, 50, 400)}, "coingecko": COINGECKO},
                   "b": {"defillama": {}, "coingecko": COINGECKO},
                   "c": {"defillama": {"sc": mesures(100, 50, 200)}, "coingecko": COINGECKO}}
        regle = {"regle": "holders_revenue", "exclusions": []}  # tout le Holders Revenue : 50 sur 100 de revenus
        with patch("pilote_v3.lire", return_value=RECONSTITUTION):
            rapport = p.rapport_complet(donnees, liste, {"a": regle, "c": regle}, date(2026, 12, 31), "t", None, [])
        projets = rapport["projets"]
        self.assertEqual(rapport["non_telecharges"], ["d"])
        self.assertEqual(projets["a"]["score_E21"], 40)  # 50 % des revenus × facteur 0,8
        self.assertEqual(projets["a"]["comparaisons"]["pa"]["score_E2_brut"], 20)  # 25 % × 0,8
        self.assertEqual((projets["b"]["score_E21"], projets["b"]["score_E2_brut"]), (p.ATTENTE, p.NC))
        self.assertEqual(projets["c"]["score_E21"], 50)  # circulation reconstituée stable : facteur 1
        self.assertEqual(rapport["rangs"]["score_E21"], {"a": 2, "b": p.ATTENTE, "c": 1})
        p.markdown(rapport)  # le rapport s'écrit aussi pour un projet sans slug

    @patch("pilote_v3.time.sleep")
    @patch("pilote_v3.circulation", return_value=COINGECKO)
    @patch("pilote_v3.llama")
    def test_reponse_inattendue_sans_perdre_les_autres_fiches(self, llama, _, __):
        def faux_llama(slug, fin, anomalies):
            if slug == "sb":
                raise AttributeError("'list' object has no attribute 'get'")
            return mesures(100, 50, 200)

        llama.side_effect = faux_llama
        liste = [(i, fiche(i), {"defillama": f"s{i}"}) for i in ("a", "b", "c")]
        anomalies = []
        with redirect_stdout(io.StringIO()):  # progression du téléchargement
            donnees = p.telecharger(liste, date(2026, 12, 31), anomalies)
        self.assertEqual(list(donnees), ["a", "c"])
        self.assertTrue(any(a.startswith("b — téléchargement interrompu") for a in anomalies))
        rapport = p.rapport_complet(donnees, liste, {}, date(2026, 12, 31), "t", None, anomalies)
        self.assertEqual(rapport["non_telecharges"], ["b"])
        self.assertEqual(list(rapport["projets"]), ["a", "c"])  # aucune note calculée pour b

    @patch("pilote_v3.time.sleep")
    @patch("pilote_v3.llama", return_value=mesures(100, 50, 200))
    def test_valeur_non_finie_restee_ecarte_la_fiche(self, _, __):
        liste = [(i, fiche(i), {"defillama": f"s{i}"}) for i in ("a", "b")]
        circulations = {"gecko-a": COINGECKO, "gecko-b": dict(COINGECKO, circulation_fin=float("inf"))}
        anomalies = []
        with patch("pilote_v3.circulation", side_effect=lambda ident, fin, anomalies: circulations[ident]), \
                redirect_stdout(io.StringIO()):
            donnees = p.telecharger(liste, date(2026, 12, 31), anomalies)
        self.assertEqual(list(donnees), ["a"])
        self.assertTrue(any(a.startswith("b — téléchargement interrompu") and "non finie" in a for a in anomalies))
        p.texte_json(p.rapport_complet(donnees, liste, {}, date(2026, 12, 31), "t", None, anomalies))

    def test_valeurs_non_finies_comptees_comme_jours_sans_donnee(self):
        un_jour = 86400
        self.assertEqual(p.serie([(0, 1.5), (un_jour, float("nan")), (2 * un_jour, float("inf")),
                                  (3 * un_jour, "12"), (4 * un_jour, None), (5 * un_jour, True)]),
                         {date(1970, 1, 1): 1.5})
        fin = date(2026, 12, 31)
        secondes = (fin - date(1970, 1, 1)).days * un_jour
        reponse = {"totalDataChart": [[secondes, float("nan")], [secondes - un_jour, 5]]}
        anomalies = []
        with patch("pilote_v3.obtenir", return_value=reponse):
            mesures_llama = p.llama("x", fin, anomalies)
        self.assertEqual(mesures_llama["Revenue"]["30j"], {"somme": 5, "jours_manquants": 29})
        p.texte_json(mesures_llama)  # l'écriture ne peut plus échouer sur une valeur non finie

    def test_telechargement_enregistre_avant_le_calcul(self):
        donnees = {"uniswap": {"defillama": {"uniswap": mesures(100, 100, 200)},
                               "coingecko": dict(COINGECKO, url=p.url_coingecko("uniswap"))}}
        with tempfile.TemporaryDirectory() as dossier:
            resultats = Path(dossier) / "pilote_v3_resultats.json"
            with patch.object(p, "RESULTATS", resultats), patch.object(p, "RAPPORT", Path(dossier) / "rapport.md"), \
                    patch("pilote_v3.telecharger", return_value=donnees), \
                    patch("pilote_v3.rapport_complet", side_effect=RuntimeError("panne pendant le calcul")):
                with self.assertRaises(RuntimeError):
                    p.main([])
            ancien = p.lire(resultats)  # le téléchargement est gardé malgré la panne
        self.assertEqual(ancien["projets"], donnees)
        liste = p.projets_a_calculer(p.lire(p.RACINE / "fiches.json"), p.lire(p.ICI / "pilote_v3_projets.json"))
        regles = p.verifier_retenus(p.lire(p.ICI / "pilote_v3_retenu.json"), liste)
        rapport = p.recalculer(ancien, liste, regles, "t")  # --recalculer repart de ce fichier
        self.assertEqual(list(rapport["projets"]), ["uniswap"])
        self.assertEqual(rapport["projets"]["uniswap"]["taux_retenu_365j"], 1)

    def test_aucune_fiche_telechargee_rien_n_est_remplace(self):
        with tempfile.TemporaryDirectory() as dossier:
            resultats = Path(dossier) / "pilote_v3_resultats.json"
            resultats.write_text("ancien", encoding="utf-8")
            with patch.object(p, "RESULTATS", resultats), patch.object(p, "RAPPORT", Path(dossier) / "rapport.md"), \
                    patch("pilote_v3.telecharger", return_value={}), redirect_stdout(io.StringIO()):
                self.assertEqual(p.main([]), 1)
            self.assertEqual(resultats.read_text(encoding="utf-8"), "ancien")

    @patch("pilote_v3.urlopen", side_effect=AssertionError("aucun appel réseau attendu"))
    def test_recalcul_sans_reseau(self, _):
        ancien = p.lire(p.RESULTATS)
        liste = p.projets_a_calculer(p.lire(p.RACINE / "fiches.json"), p.lire(p.ICI / "pilote_v3_projets.json"))
        regles = p.verifier_retenus(p.lire(p.ICI / "pilote_v3_retenu.json"), liste)
        rapport = p.recalculer(ancien, liste, regles, "2026-01-01T00:00:00+00:00")
        self.assertEqual((rapport["date_fin"], rapport["date_calcul"]), (ancien["date_fin"], ancien["date_calcul"]))
        for ident, projet in rapport["projets"].items():
            self.assertEqual(projet["score_E21"], ancien["projets"][ident]["score_E21"], ident)
        # slug changé dans les réglages : les données enregistrées ne valent plus, fiche à retélécharger
        ident = next(iter(rapport["projets"]))
        changee = [(i, f, dict(r, defillama="autre") if i == ident else r) for i, f, r in liste]
        rapport = p.recalculer(ancien, changee, {}, None)
        self.assertNotIn(ident, rapport["projets"])
        self.assertIn(ident, rapport["non_telecharges"])

    def test_resultats_a_jour(self):
        liste = p.projets_a_calculer(p.lire(p.RACINE / "fiches.json"), p.lire(p.ICI / "pilote_v3_projets.json"))
        self.assertTrue(p.a_jour(liste, p.verifier_retenus(p.lire(p.ICI / "pilote_v3_retenu.json"), liste)),
                        "lancer python recherche/pilote_v3.py --recalculer")
