import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone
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
                         {"somme": 4, "jours_manquants": 1, "premier_jour": "2026-01-01",
                      "premier_non_nul": "2026-01-03", "trous": {"dates": ["2026-01-02"], "plafond": 7}})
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
        incomplet = {"donnee": "montants_reverses", "raison": "burns non comptés avant mai 2026",
                     "source": "https://example.org/burns"}
        for donnee in p.DONNEES_DECLARABLES:
            avec = {"a": dict(regle, donnees_incompletes=dict(incomplet, donnee=donnee)),
                    "b": dict(manuel, donnees_incompletes=dict(incomplet, donnee=donnee))}
            self.assertEqual(p.verifier_retenus({"projets": avec}, liste), avec)
        mauvais = [
            {"a": dict(regle, donnees_incompletes=dict(incomplet, donnee="circulation"))},  # pas déclarable
            {"a": dict(regle, donnees_incompletes=dict(incomplet, raison=" "))},
            {"a": dict(regle, donnees_incompletes=dict(incomplet, source="http://example.org"))},
            {"a": dict(regle, donnees_incompletes={k: v for k, v in incomplet.items() if k != "source"})},
            {"a": dict(regle, donnees_incompletes=dict(incomplet, date="2026-05-01"))},  # champ inconnu
            {"a": dict(regle, donnees_incompletes=None)},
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

    def test_donnee_incomplete_recopiee_et_dans_le_rapport(self):
        fin = date(2026, 12, 15)
        hr = {f"{n}j": {"somme": 10.0 * n, "jours_manquants": 0, "premier_jour": "2025-12-16", "premier_non_nul": "2025-12-16"}
              for n in p.DUREES}
        incomplet = {"donnee": "montants_reverses", "raison": "burns non comptés avant mai 2026",
                     "source": "https://example.org/burns"}
        regle = {"regle": "holders_revenue", "exclusions": [], "donnees_incompletes": incomplet}
        r = p.retenu_calcule(regle, hr, fin)
        self.assertEqual((r["retenu_365j"], r["regle"]["donnees_incompletes"], r.get("manque")), (3650.0, incomplet, None))
        texte = "\n".join(p.lignes_retenu(r))
        self.assertIn("Donnée déclarée incomplète (montants_reverses", texte)
        self.assertIn(incomplet["source"], texte)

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
        self.assertIn("incomplet", r["manque"])  # donnée manquante, pas une erreur de saisie
        self.assertNotIn("erreur", r)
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

    def test_revenus_exclus(self):
        # Curve : primes payées aux détenteurs d'un autre token, retirées du reversé et des revenus.
        fin = date(2026, 12, 15)
        regle = {"regle": "manuel", "date_fin": "2026-12-15", "retenu_365j": 30, "retenu_90j": 10, "retenu_30j": 5, "exclu_365j": 20,
                 "revenus_exclus": {"365j": 20, "90j": 0, "30j": 0, "raison": "autre token", "source": "https://exemple.org"}}
        m = mesures(80, 50, 200)
        r = p.retenu_calcule(regle, m["HoldersRevenue"], fin)
        c = p.calculs(m, r, 1)
        self.assertAlmostEqual(c["taux_retenu_365j"], 30 / 60)
        self.assertAlmostEqual(c["taux_HR_365j"], 50 / 80)  # chiffres de DefiLlama inchangés
        self.assertAlmostEqual(c["part_frais_365j"], 80 / 200)
        self.assertEqual(p.revenu_retenu(80, p.retenu_calcule(None, m["HoldersRevenue"], fin), "365j"), 80)
        self.assertTrue(p.revenus_exclus_valides(regle["revenus_exclus"]))
        for faux in ({"365j": -1}, {"365j": None}, {"raison": " "}, {"source": "http://exemple.org"}, {"autre": 1}):
            self.assertFalse(p.revenus_exclus_valides({**regle["revenus_exclus"], **faux}), faux)

    def test_revenus_oublies(self):
        # Rocket Pool : un jour oublié par DefiLlama, lu on-chain, ajouté aux revenus seulement.
        fin = date(2026, 12, 15)
        regle = {"regle": "holders_revenue", "exclusions": [], "revenus_oublies": [
            {"date": "2026-11-29", "montant": 20, "raison": "lu on-chain", "source": "https://exemple.org"},
            {"date": "2026-03-01", "montant": 5, "raison": "lu on-chain", "source": "https://exemple.org"},
            {"date": "2025-12-15", "montant": 99, "raison": "avant la période", "source": "https://exemple.org"}]}
        m = mesures(80, 50, 200)
        r = p.retenu_calcule(regle, m["HoldersRevenue"], fin)
        self.assertEqual(r["revenus_oublies"], {"365j": 25, "90j": 20, "30j": 20})
        self.assertEqual(r["retenu_365j"], 50)
        c = p.calculs(m, r, 1)
        self.assertAlmostEqual(c["taux_retenu_365j"], 50 / 105)
        self.assertAlmostEqual(c["taux_HR_365j"], 50 / 80)  # chiffres de DefiLlama inchangés
        self.assertIn("Ajouté aux revenus — 20", "\n".join(p.lignes_retenu(r)))
        bon = regle["revenus_oublies"]
        self.assertTrue(p.revenus_oublies_valides(bon))
        for faux in ([], [bon[0], bon[0]], [{**bon[0], "montant": 0}], [{**bon[0], "source": "http://exemple.org"}], [{**bon[0], "raison": " "}], [{**bon[0], "autre": 1}]):
            self.assertFalse(p.revenus_oublies_valides(faux), faux)
        with self.assertRaisesRegex(ValueError, "revenus_oublies"):
            p.verifier_retenus({"projets": {"x": {**regle, "revenus_oublies": []}}}, [("x", {}, {})])

    def test_reglages_du_depot_complets(self):
        liste = p.projets_a_calculer(p.lire(p.RACINE / "fiches.json"), p.lire(p.ICI / "pilote_v3_projets.json"))
        self.assertEqual(len(liste), len(p.lire(p.RACINE / "fiches.json")["fiches"]))
        regles = p.verifier_retenus(p.lire(p.ICI / "pilote_v3_retenu.json"), liste)
        # Règle « manuel » : seulement avec une mesure enregistrée dans recherche/ et citée en premier dans les sources.
        base = "https://github.com/La-chatte-a-DD/Buyback-Index/blob/main/recherche/"
        for ident, r in regles.items():
            if r["regle"] == "manuel":
                source = r["sources"][0]
                self.assertTrue(source.startswith(base) and (p.ICI / source[len(base):]).exists(), ident)

    def test_parts_exclues(self):
        """Convex : la part des stakers de cvxCRV (autre token) est retirée du libellé « CRV Revenue »."""
        fin = date(2026, 12, 31)
        part = {"libelle": "CRV", "part": 10, "sur": 14.5, "raison": "autre token", "source": "https://example.org/frais"}
        regle = {"regle": "holders_revenue", "exclusions": [], "parts_exclues": [part]}

        def hr(crv=145, primes=55, somme=200):
            mesure = mesures(400, somme, 500)["HoldersRevenue"]
            return dict(mesure, libelles={f"{n}j": {"CRV": crv, "Primes": primes} for n in p.DUREES})
        r = p.retenu_calcule(regle, hr(), fin)
        self.assertEqual((r["retenu_365j"], r["retenu_30j"], r["exclu_365j"]), (100, 100, 100))
        self.assertEqual(r["parts_365j"], [{"indice": 0, "libelle": "CRV", "montant": 100}])
        self.assertIn("CRV", "\n".join(p.lignes_retenu(r)))
        sans = hr()
        del sans["libelles"]
        inconnu = dict(regle, parts_exclues=[dict(part, libelle="FXS")])
        for cas, donnee, message in ((regle, sans, "absents"), (regle, hr(primes=80), "ne redonne pas"),
                                     (inconnu, hr(), "libellé absent")):
            r = p.retenu_calcule(cas, donnee, fin)
            self.assertIsNone(r["retenu_365j"])
            self.assertIsNone(r["exclu_365j"])
            self.assertIn(message, r["erreur"])
        liste = [("a", {}, {})]
        p.verifier_retenus({"projets": {"a": regle}}, liste)
        garde = [{"du": "2026-01-01", "au": None, "raison": "r", "source": "https://example.org"}]
        for faux in (dict(regle, parts_exclues=[]), dict(regle, parts_exclues=[part, part]),
                     dict(regle, parts_exclues=[dict(part, part=15)]), dict(regle, parts_exclues=[dict(part, part=0)]),
                     dict(regle, parts_exclues=[dict(part, source="http://example.org")]),
                     dict(regle, periodes_gardees=garde),
                     dict(regle, exclusions=[{"date": "2026-05-01", "montant": 5, "dans_holders_revenue": True, "raison": "r"}])):
            with self.assertRaises(ValueError):
                p.verifier_retenus({"projets": {"a": faux}}, liste)

    def test_libelles_telecharges(self):
        fin = date(2026, 12, 31)
        ts = lambda j: int(datetime(j.year, j.month, j.day, tzinfo=timezone.utc).timestamp())
        serie = [[ts(fin), {"A": 1, "B": 2}], [ts(fin - 40 * p.JOUR), {"A": 5}], [ts(fin + p.JOUR), {"A": 100}]]
        with patch("pilote_v3.obtenir", return_value=serie):
            r = p.libelles_llama("x", fin, [])
        self.assertEqual((r["30j"], r["365j"]), ({"A": 1, "B": 2}, {"A": 6, "B": 2}))
        with patch("pilote_v3.obtenir", return_value={}), self.assertRaisesRegex(ValueError, "non reçus"):
            p.libelles_llama("x", fin, [])
        # seulement pour les fiches qui ont des parts exclues ; une panne laisse la fiche à retélécharger
        liste = [(i, {"gecko_id": i}, {"defillama": i}) for i in ("a", "b")]
        with patch("pilote_v3.llama", side_effect=lambda *a, **k: mesures(10, 5, 20)), patch("pilote_v3.time.sleep"), \
                patch("pilote_v3.circulation", return_value=COINGECKO), patch("pilote_v3.obtenir", return_value=serie):
            donnees = p.telecharger(liste, fin, [], par_libelle=frozenset({"b"}))
        self.assertNotIn("libelles", donnees["a"]["defillama"]["a"]["HoldersRevenue"])
        self.assertEqual(donnees["b"]["defillama"]["b"]["HoldersRevenue"]["libelles"]["30j"], {"A": 1, "B": 2})
        anomalies = []
        with patch("pilote_v3.llama", side_effect=lambda *a, **k: mesures(10, 5, 20)), patch("pilote_v3.time.sleep"), \
                patch("pilote_v3.circulation", return_value=COINGECKO), patch("pilote_v3.obtenir", return_value={}):
            self.assertEqual(list(p.telecharger(liste, fin, anomalies, par_libelle=frozenset({"b"}))), ["a"])
        self.assertIn("non reçus", anomalies[0])

    def test_parts_exclues_par_periode(self):
        fin = date(2026, 12, 31)
        regle = {"regle": "holders_revenue", "exclusions": [], "parts_exclues": [
            {"libelle": "CRV", "part": 1, "sur": 2, "raison": "r", "source": "https://example.org"}]}
        hr = mesures(400, 0, 500)["HoldersRevenue"]
        for n, somme in ((365, 300), (90, 80), (30, 10)):
            hr[f"{n}j"]["somme"] = somme
        hr["libelles"] = {"365j": {"CRV": 200, "P": 100}, "90j": {"CRV": 60, "P": 20}, "30j": {"P": 10}}
        r = p.retenu_calcule(regle, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"], r["exclu_365j"]), (200, 50, 10, 100))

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
        with patch("pilote_v3.circulation", side_effect=lambda ident, fin, anomalies, jour=None, points=None: circulations[ident]), \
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
        self.assertEqual(mesures_llama["Revenue"]["30j"], {"somme": 5, "jours_manquants": 29, "premier_jour": "2026-12-30",
                                                             "premier_non_nul": "2026-12-30"})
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


SOURCE = "https://example.org/annonce-officielle"


def hr_programme(fin, lance, trou=0, premier=None):
    """Holders Revenue d'un programme commencé le jour `lance` : rien avant, 10 $ par jour ensuite,
    `trou` jours sans donnée en plus après le début."""
    resultat = {}
    for n in p.DUREES:
        debut = fin - (n - 1) * p.JOUR
        avant = max(0, (lance - debut).days)
        resultat[f"{n}j"] = {"somme": 10 * (n - avant - trou), "jours_manquants": avant + trou,
                             "premier_jour": premier or str(max(debut, lance))}
    return resultat


class TestStatutsEtRegles(unittest.TestCase):
    """Tokens de moins d'un an, programme commencé pendant la période, données manquantes (16/12/2026)."""

    def test_lancement_dans_les_reglages(self):
        fiches = {"fiches": [fiche("a")]}
        bon = {"defillama": "sa", "lancement": {"date": "2026-03-31", "source": SOURCE}}
        self.assertEqual(p.projets_a_calculer(fiches, {"projets": {"a": bon}})[0][2], bon)
        for lancement in ({"date": "31/03/2026", "source": SOURCE}, {"date": "2026-03-31"},
                          {"date": "2026-03-31", "source": "http://example.org"},
                          {"date": "2026-03-31", "source": "https://"}, {"date": "2026-03-31", "source": "https://a b"},
                          {"date": "2026-03-31", "source": SOURCE, "note": "x"}, "2026-03-31", None):
            with self.assertRaises(ValueError, msg=lancement):
                p.projets_a_calculer(fiches, {"projets": {"a": dict(bon, lancement=lancement)}})
        # permis avec une circulation reconstituée (29/12/2026, up)
        p.projets_a_calculer(fiches, {"projets": {"a": dict(bon, reconstitution="a.json")}})

    def test_debut_programme_dans_la_regle(self):
        liste = [("a", fiche("a"), {"defillama": "sa"})]
        regle = {"regle": "holders_revenue", "exclusions": [],
                 "debut_programme": {"date": "2026-05-10", "source": SOURCE}}
        self.assertEqual(p.verifier_retenus({"projets": {"a": regle}}, liste)["a"], regle)
        exclusion = {"date": "2026-05-09", "montant": 5, "dans_holders_revenue": True, "raison": "x"}
        mauvais = [dict(regle, debut_programme={"date": "2026-05-10"}),
                   dict(regle, debut_programme="2026-05-10"),
                   dict(regle, exclusions=[exclusion]),  # comptée par DefiLlama avant le début : impossible
                   {"regle": "manuel", "date_fin": "2026-12-15", "retenu_365j": 1, "retenu_90j": 1,
                    "retenu_30j": 1, "exclu_365j": 0, "debut_programme": regle["debut_programme"]}]
        for r in mauvais:
            with self.assertRaises(ValueError, msg=r):
                p.verifier_retenus({"projets": {"a": r}}, liste)
        # exclusion hors Holders Revenue avant le début : permise (affichée à part)
        p.verifier_retenus({"projets": {"a": dict(regle, exclusions=[dict(exclusion, dans_holders_revenue=False)])}}, liste)

    def test_programme_commence_pendant_la_periode(self):
        fin, lance = date(2026, 12, 15), date(2026, 10, 1)  # dans les 365 j et les 90 j, pas dans les 30 j
        regle = {"regle": "holders_revenue", "exclusions": [],
                 "debut_programme": {"date": str(lance), "source": SOURCE}}
        r = p.retenu_calcule(regle, hr_programme(fin, lance), fin)
        jours = (fin - lance).days + 1  # 76 jours de programme
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"]), (10 * jours, 10 * jours, 300))
        self.assertEqual(r["debut_programme"], "2026-10-01")
        self.assertNotIn("erreur", r)
        self.assertNotIn("manque", r)
        # sans date de début : les jours sans donnée sont une donnée manquante
        r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": []}, hr_programme(fin, lance), fin)
        self.assertEqual((r["retenu_365j"], r["retenu_30j"]), (None, 300))
        self.assertIn("incomplet", r["manque"])
        # un jour sans donnée après le début : donnée manquante
        r = p.retenu_calcule(regle, hr_programme(fin, lance, trou=1), fin)
        self.assertIsNone(r["retenu_365j"])
        self.assertIn("après le début du programme", r["manque"])
        self.assertNotIn("erreur", r)
        # date qui ne correspond pas au premier jour de DefiLlama : erreur de saisie
        r = p.retenu_calcule(dict(regle, debut_programme={"date": "2026-09-30", "source": SOURCE}),
                             hr_programme(fin, lance), fin)
        self.assertIn("différent du premier jour", r["erreur"])
        # DefiLlama a des données dès le début de la période : la date déclarée ne correspond pas
        complet = {f"{n}j": {"somme": 10 * n, "jours_manquants": 0, "premier_jour": str(fin - (n - 1) * p.JOUR),
                             "premier_non_nul": str(fin - (n - 1) * p.JOUR)} for n in p.DUREES}
        self.assertIn("non nul", p.retenu_calcule(regle, complet, fin)["erreur"])
        # même cas, données téléchargées avant la prise en charge des jours à 0 : à retélécharger
        sans_cle = {k: {c: v for c, v in d.items() if c != "premier_non_nul"} for k, d in complet.items()}
        self.assertIn("relancer", p.retenu_calcule(regle, sans_cle, fin)["erreur"])
        # données téléchargées avant ce changement (sans premier_jour) : à retélécharger
        ancien = {k: {c: v for c, v in d.items() if c != "premier_jour"} for k, d in hr_programme(fin, lance).items()}
        self.assertIn("relancer", p.retenu_calcule(regle, ancien, fin)["erreur"])
        # programme commencé avant la période : sans effet, la période doit être complète
        avant = dict(regle, debut_programme={"date": "2025-01-01", "source": SOURCE})
        r = p.retenu_calcule(avant, complet, fin)
        self.assertEqual(r["retenu_365j"], 3650)
        self.assertNotIn("debut_programme", r)

    def test_programme_apres_des_jours_a_zero(self):
        # Cas Aethir : série DefiLlama commencée le 26/01/2026 (jours d'avant sans donnée), valeurs à 0
        # jusqu'au 02/11, burns depuis le 03/11/2026 (début du programme déclaré).
        fin, serie, lance = date(2026, 12, 15), date(2026, 1, 26), date(2026, 11, 3)

        def hr(non_nul=lance, trou=0):
            resultat = {}
            for n in p.DUREES:
                debut = fin - (n - 1) * p.JOUR
                premier = max(debut, serie)
                jours_burn = (fin - max(debut, lance)).days + 1 if lance <= fin else 0
                resultat[f"{n}j"] = {"somme": 10 * max(0, min(n, jours_burn)), "jours_manquants": (premier - debut).days + trou,
                                     "premier_jour": str(premier), "premier_non_nul": str(max(debut, non_nul))}
            return resultat
        regle = {"regle": "holders_revenue", "exclusions": [],
                 "debut_programme": {"date": str(lance), "source": SOURCE}}
        r = p.retenu_calcule(regle, hr(), fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"]), (430, 430, 300))
        self.assertEqual(r["debut_programme"], "2026-11-03")
        self.assertNotIn("erreur", r)
        self.assertNotIn("manque", r)
        # un Holders Revenue non nul avant la date déclarée : erreur de saisie
        self.assertIn("non nul", p.retenu_calcule(regle, hr(non_nul=date(2026, 10, 20)), fin)["erreur"])
        # un premier burn après la date déclarée reste accepté (jours à 0 entre les deux)
        self.assertNotIn("erreur", p.retenu_calcule(regle, hr(non_nul=date(2026, 11, 5)), fin))
        # un jour sans donnée après le début des données : donnée manquante
        r = p.retenu_calcule(regle, hr(trou=1), fin)
        self.assertIsNone(r["retenu_365j"])
        self.assertIn("après le début du programme", r["manque"])
        # sans date de début : les jours sans donnée du début de série restent une donnée manquante
        r = p.retenu_calcule({"regle": "holders_revenue", "exclusions": []}, hr(), fin)
        self.assertIsNone(r["retenu_365j"])
        self.assertIn("incomplet", r["manque"])

    def test_debut_de_circulation_choisi(self):
        # Cas edgeX : lancé le 31/03/2026, correction de CoinGecko le 02/04 (210 M → 350 M) :
        # la circulation est mesurée à partir du 02/04, le badge garde la date de lancement.
        fin = "2026-12-15"
        choisi = {"date": "2026-04-02", "source": SOURCE, "raison": {"fr": "Premier chiffre fiable.", "en": "First reliable figure."}}
        lancement = {"date": "2026-03-31", "source": SOURCE}
        reglage = {"defillama": "s", "lancement": lancement, "debut_circulation": choisi}
        c = dict(COINGECKO, circulation_fin=420.0, circulation_jour={"date": "2026-04-02", "valeur": 350.0})
        r = p.circulation_retenue(reglage, c, fin)
        self.assertEqual((r["date_debut"], r["debut"], r["lancement"], r["debut_circulation"]),
                         ("2026-04-02", 350.0, "2026-03-31", "2026-04-02"))
        self.assertAlmostEqual(r["facteur_dilution"], 350 / 420)
        self.assertNotIn("erreur", r)
        # sans lancement dans la fenêtre : pas de clé lancement
        r = p.circulation_retenue({"defillama": "s", "debut_circulation": choisi}, c, fin)
        self.assertNotIn("lancement", r)
        # données téléchargées sans ce jour, ou pour un autre jour : à retélécharger
        for autre in (COINGECKO, dict(c, circulation_jour={"date": "2026-04-03", "valeur": 351.0})):
            self.assertIn("relancer", p.circulation_retenue(reglage, autre, fin)["erreur"])
        # circulation absente ce jour-là : donnée manquante
        r = p.circulation_retenue(reglage, dict(c, circulation_jour={"date": "2026-04-02", "valeur": None}), fin)
        self.assertIn("absente le 2026-04-02", r["manque"])
        # jour hors de la fenêtre : erreur de saisie
        hors = dict(reglage, debut_circulation=dict(choisi, date="2025-12-16"), lancement=None)
        del hors["lancement"]
        self.assertIn("hors de la période", p.circulation_retenue(hors, c, fin)["erreur"])
        # réglage contrôlé : raison bilingue, date après le lancement, pas avec une reconstitution
        fiches = {"fiches": [{"id": "a", "gecko_id": "ga"}]}
        p.projets_a_calculer(fiches, {"projets": {"a": reglage}})
        for mauvais in (dict(reglage, debut_circulation=dict(choisi, raison="x")),
                        dict(reglage, debut_circulation=dict(choisi, date="2026-03-31")),
                        dict(reglage, debut_circulation={"date": "2026-04-02", "source": SOURCE}),
                        {"defillama": "s", "reconstitution": "x.json", "debut_circulation": choisi}):
            with self.assertRaises(ValueError, msg=mauvais):
                p.projets_a_calculer(fiches, {"projets": {"a": mauvais}})

    def test_circulation_depuis_le_premier_jour(self):
        fin = date(2026, 12, 15)
        for decalage in (0, 3, 4):
            jours = [date(2026, 3, 31) + (decalage + i) * p.JOUR for i in range(3)] + [fin]
            ts = [(j - date(1970, 1, 1)).days * 86400000 for j in jours]
            with patch("pilote_v3.obtenir", return_value={"prices": [(t, 1) for t in ts],
                                                         "market_caps": list(zip(ts, (100, 110, 120, 125)))}):
                c = p.circulation("jeune", fin, [])
            self.assertEqual((c["date_debut_utilisee"], c["premier_jour"], c["circulation_premier_jour"]),
                             ("introuvable", str(jours[0]), 100))
            reglage = {"defillama": "x", "lancement": {"date": "2026-03-31", "source": SOURCE}}
            r = p.circulation_retenue(reglage, c, str(fin))
            if decalage <= 3:
                self.assertEqual((r["lancement"], r["date_debut"], r["debut"], r["facteur_dilution"]),
                                 ("2026-03-31", str(jours[0]), 100, 0.8))
                self.assertNotIn("manque", r)
            else:  # CoinGecko commence plus de 3 jours après le lancement
                self.assertEqual(r["facteur_dilution"], p.NC)
                self.assertIn("plus de 3 jours", r["manque"])
            # sans date de lancement : début introuvable, donnée manquante
            r = p.circulation_retenue({"defillama": "x"}, c, str(fin))
            self.assertEqual(r["facteur_dilution"], p.NC)
            self.assertIn("introuvable", r["manque"])

    def test_date_de_lancement_controlee(self):
        fin = "2026-12-15"
        jeune = dict(COINGECKO, date_debut_utilisee="introuvable", circulation_debut=None, facteur_dilution=p.NC,
                     premier_jour="2026-04-01", circulation_premier_jour=100.0)

        def retenue(date_lancement, c=jeune):
            return p.circulation_retenue({"defillama": "x", "lancement": {"date": date_lancement, "source": SOURCE}},
                                         c, fin)

        self.assertIn("avant la date de lancement", retenue("2026-04-02")["erreur"])  # données avant le lancement
        sans_champ = {k: v for k, v in jeune.items() if k not in ("premier_jour", "circulation_premier_jour")}
        self.assertIn("relancer", retenue("2026-04-01", sans_champ)["erreur"])  # téléchargé avant ce changement
        self.assertIn("aucune circulation", retenue("2026-04-01", dict(jeune, premier_jour=None))["manque"])
        self.assertIn("absente le", retenue("2026-04-01", dict(jeune, circulation_fin=None))["manque"])
        # token de plus d'un an : la date de lancement est sans effet
        r = p.circulation_retenue({"defillama": "x", "lancement": {"date": "2025-12-15", "source": SOURCE}},
                                  COINGECKO, fin)
        self.assertEqual(r, p.circulation_retenue({"defillama": "x"}, COINGECKO, fin))
        self.assertNotIn("lancement", r)

    def test_lancement_avec_circulation_reconstituee(self):
        """Le fichier commence le premier jour de CoinGecko s'il tombe au plus 3 jours après le lancement, sinon (Topaz) le lendemain
        du lancement."""
        fin, c = "2026-12-15", dict(COINGECKO, date_debut_utilisee="introuvable", premier_jour="2026-07-13")
        fichier = {"date_debut": "2026-07-13", "date_fin": fin, "debut": 80.0, "fin": 100.0, "regle": "coingecko",
                   "facteur_dilution": 0.8, "facteur_dilution_prudent": 0.8}

        def retenue(lancement, c=c, **autres):
            reglage = {"defillama": "x", "reconstitution": "x.json", "lancement": {"date": lancement, "source": SOURCE}}
            with patch("pilote_v3.lire", return_value=dict(fichier, **autres)):
                return p.circulation_retenue(reglage, c, fin)

        r = retenue("2026-07-10")
        self.assertEqual((r["lancement"], r["date_debut"], r["facteur_dilution"]), ("2026-07-10", "2026-07-13", 0.8))
        self.assertNotIn("erreur", r)
        self.assertIn("premier jour CoinGecko", retenue("2026-07-14")["erreur"])  # CoinGecko commence avant le lancement
        # CoinGecko commence plus de 3 jours après le lancement : lecture on-chain du lendemain du lancement, pas une autre date
        r = retenue("2026-07-09", date_debut="2026-07-10")
        self.assertEqual((r["lancement"], r["date_debut"]), ("2026-07-09", "2026-07-10"))
        self.assertIn("pas sur la fenêtre", retenue("2026-07-09")["erreur"])
        self.assertIn("aucun", retenue("2026-07-10", dict(c, premier_jour=None))["erreur"])
        self.assertIn("pas sur la fenêtre", retenue("2026-07-10", date_debut="2026-07-11")["erreur"])
        # token de plus d'un an : date sans effet, début = premier jour théorique de la fenêtre
        r = retenue("2025-01-01", dict(c, premier_jour="2025-12-30"), date_debut="2025-12-15")
        self.assertNotIn("lancement", r)
        self.assertNotIn("erreur", r)

    def test_rapport_avec_les_nouveaux_cas(self):
        fin, lance = date(2026, 12, 15), date(2026, 10, 1)
        jeune = dict(COINGECKO, date_debut_utilisee="introuvable", circulation_debut=None, facteur_dilution=p.NC,
                     premier_jour="2026-04-01", circulation_premier_jour=100.0)
        mes = mesures(100, 50, 200)
        mes["HoldersRevenue"] = hr_programme(fin, lance)
        liste = [("a", fiche("a"), {"defillama": "sa", "lancement": {"date": "2026-04-01", "source": SOURCE}}),
                 ("b", fiche("b"), {"defillama": "sb"})]
        donnees = {"a": {"defillama": {"sa": mes}, "coingecko": jeune},
                   "b": {"defillama": {"sb": mesures(100, 50, 200)},
                         "coingecko": dict(COINGECKO, circulation_debut=None, facteur_dilution=p.NC)}}
        regle = {"regle": "holders_revenue", "exclusions": [], "debut_programme": {"date": str(lance), "source": SOURCE}}
        rapport = p.rapport_complet(donnees, liste, {"a": regle, "b": {"regle": "holders_revenue", "exclusions": []}},
                                    fin, "t", None, [])
        self.assertEqual(rapport["projets"]["a"]["score_E21"], 80)  # taux plafonné à 100 % × facteur 0,8
        self.assertEqual(rapport["projets"]["b"]["score_E21"], p.NC)
        texte = p.markdown(rapport)
        for morceau in ("Token lancé le 2026-04-01", "Début du programme — 2026-10-01",
                        "B / circulation retenue — donnée manquante"):
            self.assertIn(morceau, texte)
        p.texte_json(rapport)


def hr_jour_par_jour(fin, valeur=10, manquants=()):
    """Holders Revenue de `valeur` $ par jour sur 365 jours, avec le détail jour par jour."""
    par_jour = {str(fin - i * p.JOUR): valeur for i in range(365) if fin - i * p.JOUR not in manquants}
    hr = {}
    for n in p.DUREES:
        jours = [fin - i * p.JOUR for i in range(n)]
        absents = sum(j in manquants for j in jours)
        hr[f"{n}j"] = {"somme": valeur * (n - absents), "jours_manquants": absents, "premier_jour": str(jours[-1])}
    hr["par_jour"] = par_jour
    return hr


class TestJoursAcceptes(unittest.TestCase):
    """Un à trois jours isolés sans donnée DefiLlama (règle du 29/12/2026)."""
    FIN = date(2026, 12, 15)
    REGLE = {"regle": "holders_revenue", "exclusions": []}
    GARDE = {"du": "2025-12-15", "au": None, "raison": "gardés", "source": "https://exemple.org"}

    def mesures(self, trous, part=0.5, pic=None, trous_hr=None):
        """Revenus de 100 $ par jour, dont `part` reversée ; pic : {jour: revenus}."""
        jours = [self.FIN - i * p.JOUR for i in range(400)]
        revenus = {j: (pic or {}).get(j, 100) for j in jours}
        series = {"Fees": (revenus, 1, trous), "Revenue": (revenus, 1, trous),
                  "HoldersRevenue": (revenus, part, trous if trous_hr is None else trous_hr)}
        mesures = {m: {f"{n}j": p.fenetre({j: v * k for j, v in r.items() if j not in t}, self.FIN, n, "x", [])
                       for n in p.DUREES} for m, (r, k, t) in series.items()}
        mesures["HoldersRevenue"]["par_jour"] = {str(j): v * part for j, v in revenus.items() if j in jours[:365] and j not in trous}
        return mesures

    def test_compte_au_desavantage_du_projet(self):
        trous = {date(2026, 3, 20), date(2026, 3, 21)}
        brutes = self.mesures(trous, pic={date(2026, 3, 30): 200, date(2026, 4, 10): 5000})  # le 10/04 est à plus de 15 jours
        retenues, applique = p.jours_acceptes(brutes, self.REGLE, self.FIN)
        self.assertEqual((applique["dates"], applique["revenus_ajoutes"]), (["2026-03-20", "2026-03-21"], 400))
        self.assertEqual(brutes["Revenue"]["365j"]["jours_manquants"], 2)  # données d'origine inchangées
        revenus = 361 * 100 + 200 + 5000
        self.assertEqual(retenues["Revenue"]["365j"]["somme"], revenus + 400)
        self.assertEqual(retenues["HoldersRevenue"]["365j"], dict(brutes["HoldersRevenue"]["365j"], jours_manquants=0))
        self.assertAlmostEqual(applique["ecart"], (revenus / 2 + 200) / (revenus + 200) - revenus / 2 / (revenus + 400))
        self.assertEqual(retenues["Revenue"]["90j"], brutes["Revenue"]["90j"])  # aucun trou sur 90 jours
        retenu = p.retenu_calcule(self.REGLE, retenues["HoldersRevenue"], self.FIN)
        self.assertAlmostEqual(p.calculs(retenues, retenu, 1)["score_E21"], 100 * revenus / 2 / (revenus + 400))

    def test_periode_courte(self):
        retenues, _ = p.jours_acceptes(self.mesures({date(2026, 11, 29)}), self.REGLE, self.FIN)
        self.assertEqual([retenues["Revenue"][f"{n}j"]["somme"] for n in p.DUREES], [36500, 9000, 3000])
        self.assertEqual([retenues["HoldersRevenue"][f"{n}j"]["jours_manquants"] for n in p.DUREES], [0, 0, 0])

    def test_donnee_qui_reste_manquante(self):
        trou, jour = {date(2026, 3, 20)}, p.JOUR
        for cas, mesures in {
            "quatre jours": self.mesures({date(2026, 3, 20) + i * jour for i in range(4)}),
            "premier jour de la fenêtre": self.mesures({self.FIN - 364 * jour}),
            "dernier jour de la fenêtre": self.mesures({self.FIN}),
            "jours différents": self.mesures(trou, trous_hr={date(2026, 3, 21)}),
            "seulement les revenus": self.mesures(trou, trous_hr=set()),
            "écart de plus d'un point": self.mesures(trou, pic={date(2026, 3, 25): 2000}),
            "aucun jour": self.mesures(set()),
        }.items():
            self.assertEqual(p.jours_acceptes(mesures, self.REGLE, self.FIN), (mesures, None), cas)
        self.assertIsNone(p.jours_acceptes(self.mesures(trou), None, self.FIN)[1])  # fiche sans règle

    def test_rachats_gardes(self):
        """Rien n'est compté quand tous les rachats sont gardés : le jour manquant ne change pas la note."""
        mesures = self.mesures({date(2026, 3, 20)}, part=1, pic={date(2026, 3, 25): 2000})
        self.assertIsNone(p.jours_acceptes(mesures, self.REGLE, self.FIN)[1])
        garde = dict(self.REGLE, periodes_gardees=[self.GARDE])
        self.assertEqual(p.jours_acceptes(mesures, garde, self.FIN)[1]["ecart"], 0)
        avant = dict(self.REGLE, periodes_gardees=[dict(self.GARDE, au="2026-03-01")])  # plus gardés ce jour-là
        self.assertIsNone(p.jours_acceptes(mesures, avant, self.FIN)[1])


class TestDebutProtocole(unittest.TestCase):
    """Protocole lancé pendant la fenêtre : jours d'avant ses premières données comptés pour 0 (27/12/2026)."""
    FIN = date(2026, 12, 15)
    REGLAGE = {"debut_protocole": {"date": "2026-07-23", "source": "https://exemple.org"}}

    def mesures(self, premier, trou=None, avant=None):
        points = {premier + i * p.JOUR: 10 for i in range((self.FIN - premier).days + 1)}
        points.pop(trou, None)
        points.update(avant or {})
        return {m: {f"{n}j": p.fenetre(points, self.FIN, n, "x", []) for n in p.DUREES} for m in p.MESURES}

    def test_jours_d_avant_comptes_pour_zero(self):
        brutes = self.mesures(date(2026, 7, 25))
        retenues, applique = p.depuis_debut_protocole(brutes, self.REGLAGE, self.FIN)
        self.assertEqual(applique, {"date": "2026-07-23", "premier_jour": "2026-07-25", "jours_a_zero": 221})
        self.assertEqual(brutes["Revenue"]["365j"]["jours_manquants"], 221)  # données d'origine inchangées
        self.assertEqual(retenues["Revenue"]["365j"]["jours_manquants"], 0)
        self.assertEqual(retenues["Revenue"]["365j"]["somme"], 1440)
        regle = {"regle": "holders_revenue", "exclusions": []}
        retenu = p.retenu_calcule(regle, retenues["HoldersRevenue"], self.FIN)
        self.assertEqual((retenu["retenu_365j"], retenu.get("manque")), (1440.0, None))
        self.assertEqual(p.calculs(retenues, retenu, 1)["score_E21"], 100)
        # Avec aussi un programme de rachat commencé plus tard : les deux règles se combinent.
        jour = date(2026, 7, 25)
        zeros = {jour + i * p.JOUR: 0 for i in range(9)}
        combine, _ = p.depuis_debut_protocole(self.mesures(date(2026, 8, 3), avant=zeros), self.REGLAGE, self.FIN)
        programme = dict(regle, debut_programme={"date": "2026-08-03", "source": "https://exemple.org"})
        self.assertEqual(p.retenu_calcule(programme, combine["HoldersRevenue"], self.FIN)["retenu_365j"], 1350.0)

    def test_lancement_au_bord_d_une_periode(self):
        for lance, premier, n in ((date(2026, 9, 17), date(2026, 9, 19), 90), (date(2026, 9, 15), date(2026, 9, 18), 90),
                                  (date(2025, 12, 16), date(2025, 12, 18), 365), (date(2025, 12, 14), date(2025, 12, 17), 365)):
            reglage = {"debut_protocole": {"date": str(lance), "source": "https://exemple.org"}}
            retenues, applique = p.depuis_debut_protocole(self.mesures(premier), reglage, self.FIN)
            for duree in p.DUREES:
                self.assertEqual(retenues["HoldersRevenue"][f"{duree}j"]["jours_manquants"], 0, (lance, duree))
            self.assertEqual(applique["premier_jour"], str(premier))

    def test_zeros_de_defillama_avant_le_lancement(self):
        zeros = {date(2026, 7, 1) + i * p.JOUR: 0 for i in range(24)}
        retenues, applique = p.depuis_debut_protocole(self.mesures(date(2026, 7, 25), avant=zeros), self.REGLAGE, self.FIN)
        self.assertEqual(retenues["Revenue"]["365j"]["jours_manquants"], 0)
        self.assertEqual(applique["premier_jour"], "2026-07-23")

    def test_donnees_qui_restent_manquantes(self):
        for cas, brutes in {"plus de 3 jours": self.mesures(date(2026, 7, 27)),
                            "trou ensuite": self.mesures(date(2026, 7, 25), trou=date(2026, 9, 1))}.items():
            retenues, applique = p.depuis_debut_protocole(brutes, self.REGLAGE, self.FIN)
            self.assertGreater(retenues["Revenue"]["365j"]["jours_manquants"], 0, cas)
            self.assertIsNone(applique["premier_jour"], cas)

    def test_date_contredite_ou_sans_effet(self):
        brutes = self.mesures(date(2026, 7, 25), avant={date(2026, 7, 1): 5})
        self.assertIn("avant la date déclarée", p.depuis_debut_protocole(brutes, self.REGLAGE, self.FIN)[1]["erreur"])
        ancien = {"debut_protocole": {"date": "2025-12-01", "source": "https://exemple.org"}}
        self.assertEqual(p.depuis_debut_protocole(brutes, ancien, self.FIN), (brutes, None))
        self.assertEqual(p.depuis_debut_protocole(brutes, {}, self.FIN), (brutes, None))

    def test_reglage_controle(self):
        fiches = {"fiches": [fiche("a")]}
        bon = {"projets": {"a": {"defillama": "sa", **self.REGLAGE}}}
        self.assertEqual(len(p.projets_a_calculer(fiches, bon)), 1)
        for faux in ({"defillama": "sa", "debut_protocole": "2026-07-23"}, {"defillama": None, **self.REGLAGE}):
            with self.assertRaises(ValueError, msg=faux):
                p.projets_a_calculer(fiches, {"projets": {"a": faux}})


class TestAjout(unittest.TestCase):
    @patch("pilote_v3.obtenir")
    def test_points_releves_seulement_si_l_api_n_a_pas_le_jour(self, obtenir):
        fin = date(2026, 12, 15)
        ms = lambda j: datetime(j.year, j.month, j.day, tzinfo=timezone.utc).timestamp() * 1000
        jours = [date(2025, 12, 28), fin]
        obtenir.return_value = {"prices": [[ms(j), 2] for j in jours], "market_caps": [[ms(j), 200] for j in jours]}
        points = {"2025-12-18": {"prix": 1, "market_cap": 80}, "2025-12-28": {"prix": 1, "market_cap": 999},
                  "2025-12-01": {"prix": 1, "market_cap": 1}}
        c = p.circulation("x", fin, [], points=points)
        self.assertEqual((c["date_debut_utilisee"], c["circulation_debut"], c["facteur_dilution"]), ("2025-12-18", 80, 0.8))
        self.assertEqual(c["points_ajoutes"], ["2025-12-18"])
        self.assertNotIn("points_ajoutes", p.circulation("x", fin, []))

    def test_fichier_des_points(self):
        self.assertIn("usual", p.lire_points())
        bon = {"a_propos": "", "points": {"x": {"source": "https://a.org", "jours": {"2025-12-18": {"prix": 1, "market_cap": 2}}}}}
        self.assertTrue(p.points_valides(bon))
        for jours in ({}, {"2025-12-32": {"prix": 1, "market_cap": 2}}, {"2025-12-18": {"prix": 0, "market_cap": 2}}):
            self.assertFalse(p.points_valides({"a_propos": "", "points": {"x": {"source": "https://a.org", "jours": jours}}}))

    @patch("pilote_v3.ecrire")
    @patch("pilote_v3.telecharger", return_value={})
    def test_ajout_incomplet_ne_change_rien(self, telecharger, ecrire):
        self.assertEqual(p.main(["--ajouter", "usual"]), 1)
        self.assertEqual([i for i, _, _ in telecharger.call_args.args[0]], ["usual"])
        self.assertEqual(p.main(["--ajouter", "inconnu"]), 1)
        self.assertEqual(p.main(["--ajouter"]), 1)
        ecrire.assert_not_called()

    @patch("pilote_v3.ecrire")
    @patch("pilote_v3.llama")
    def test_relire_seulement_les_revenus(self, llama, ecrire):
        ancien = p.lire(p.RESULTATS)
        avant = ancien["projets"]["ore"]
        revise = json.loads(json.dumps(avant["defillama"]["ore-protocol"]))
        revise["Revenue"]["365j"]["somme"] *= 2
        llama.return_value = revise
        with redirect_stdout(io.StringIO()):
            self.assertEqual(p.main(["--revenus", "ore"]), 0)
        rapport = ecrire.call_args.args[0]
        self.assertEqual(rapport["date_fin"], ancien["date_fin"])
        self.assertEqual(rapport["projets"]["ore"]["coingecko"], avant["coingecko"])
        self.assertAlmostEqual(rapport["projets"]["ore"]["taux_HR_365j"], avant["taux_HR_365j"] / 2)
        self.assertEqual(rapport["projets"]["uniswap"], ancien["projets"]["uniswap"])
        # Jours perdus chez DefiLlama, fiche inconnue ou aucune fiche : rien n'est écrit.
        ecrire.reset_mock()
        revise["Fees"]["90j"]["jours_manquants"] = 1
        with redirect_stdout(io.StringIO()):
            for arguments in (["ore"], ["inconnu"], []):
                self.assertEqual(p.main(["--revenus", *arguments]), 1, arguments)
        ecrire.assert_not_called()

    def test_fiche_courte_sans_note_v2(self):
        projets = p.lire(p.RESULTATS)["projets"]
        self.assertIsNone(projets["usual"]["score_v2"])
        self.assertIsNotNone(projets["pendle"]["score_v2"])


class TestPeriodesGardees(unittest.TestCase):
    """Rachats gardés (ni brûlés ni distribués) pendant une période : Holders Revenue retiré jour par jour."""

    def periode(self, du, au, raison="gardés en trésorerie"):
        return {"du": du, "au": au, "raison": raison, "source": SOURCE}

    def test_periodes_controlees(self):
        liste = [("a", fiche("a"), {"defillama": "sa"})]
        regle = {"regle": "holders_revenue", "exclusions": [],
                 "periodes_gardees": [self.periode("2026-03-04", "2026-06-30"), self.periode("2026-10-01", None)]}
        self.assertEqual(p.verifier_retenus({"projets": {"a": regle}}, liste), {"a": regle})
        mauvaises = [
            [],                                                                   # liste vide
            [self.periode("2026-06-30", "2026-03-04")],                           # fin avant le début
            [self.periode("2026-03-04", "2026-06-30"), self.periode("2026-06-30", None)],  # chevauchement d'un jour
            [self.periode("2026-10-01", None), self.periode("2026-11-01", "2026-11-30")],  # après une période ouverte
            [self.periode("2026-10-01", "2026-12-01"), self.periode("2026-03-01", "2026-03-31")],  # pas dans l'ordre
            [self.periode("01/10/2026", None)],
            [self.periode("2026-10-01", None, raison=" ")],
            [dict(self.periode("2026-10-01", None), source="http://example.org")],
            [dict(self.periode("2026-10-01", None), montant=3)],                  # champ inconnu
            [{k: v for k, v in self.periode("2026-10-01", None).items() if k != "au"}],
        ]
        for periodes in mauvaises:
            with self.assertRaises(ValueError, msg=periodes):
                p.verifier_retenus({"projets": {"a": dict(regle, periodes_gardees=periodes)}}, liste)
        # exclusion retirée du Holders Revenue pendant une période gardée : retirée deux fois, refusée
        dedans = {"date": "2026-11-05", "montant": 10, "dans_holders_revenue": True, "raison": "x"}
        for periodes in ([self.periode("2026-10-01", None)], [self.periode("2026-11-05", "2026-11-05")]):
            with self.assertRaises(ValueError, msg=periodes):
                p.verifier_retenus({"projets": {"a": dict(regle, periodes_gardees=periodes, exclusions=[dedans])}}, liste)
        # hors Holders Revenue (affichée à part) ou hors période : acceptée
        for exclusion in (dict(dedans, dans_holders_revenue=False), dict(dedans, date="2026-09-30")):
            p.verifier_retenus({"projets": {"a": dict(regle, exclusions=[exclusion])}}, liste)
        manuel = {"regle": "manuel", "date_fin": "2026-12-15", "retenu_365j": 0, "retenu_90j": 0, "retenu_30j": 0,
                  "exclu_365j": 0, "periodes_gardees": [self.periode("2026-10-01", None)]}
        with self.assertRaises(ValueError):  # seulement avec la règle holders_revenue
            p.verifier_retenus({"projets": {"a": manuel}}, liste)

    def test_montant_constate(self):
        """Rachats estimés par DefiLlama : tout son montant est retiré, le montant vraiment dépensé est affiché."""
        fin, liste = date(2026, 12, 15), [("a", fiche("a"), {"defillama": "sa"})]
        constate = {"date_fin": "2026-12-15", "montant": 1200, "raison": "rachats publiés", "source": SOURCE}
        regle = {"regle": "holders_revenue", "exclusions": [],
                 "periodes_gardees": [dict(self.periode("2025-12-16", None), constate=constate)]}
        self.assertEqual(p.verifier_retenus({"projets": {"a": regle}}, liste), {"a": regle})
        r = p.retenu_calcule(regle, hr_jour_par_jour(fin), fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"], r["exclu_365j"]), (0, 0, 0, 1200))
        self.assertEqual((r["periodes_365j"][0]["montant"], r["periodes_365j"][0]["constate"]), (3650, 1200))
        self.assertNotIn("erreur", r)
        for mauvais in (dict(constate, montant=0), dict(constate, montant=float("inf")), dict(constate, montant="1200"), dict(constate, source="http://x.org"),
                        dict(constate, raison=" "), dict(constate, date_fin="15/12/2026"), dict(constate, note="x"), 1200):
            essai = dict(regle, periodes_gardees=[dict(self.periode("2025-12-16", None), constate=mauvais)])
            with self.assertRaises(ValueError, msg=mauvais):
                p.verifier_retenus({"projets": {"a": essai}}, liste)
        # montant sur 365 jours : une seule période, sur toute la fenêtre
        for periodes in ([dict(self.periode("2026-10-01", None), constate=constate)],
                         [self.periode("2025-12-16", "2025-12-31"), dict(self.periode("2026-01-01", None), constate=constate)]):
            r = p.retenu_calcule(dict(regle, periodes_gardees=periodes), hr_jour_par_jour(fin), fin)
            self.assertIn("toute la fenêtre", r["erreur"])
        # montant saisi pour une autre fenêtre : à refaire
        ancien = dict(regle, periodes_gardees=[dict(self.periode("2025-12-16", None),
                                                    constate=dict(constate, date_fin="2026-12-14"))])
        self.assertIn("à refaire", p.retenu_calcule(ancien, hr_jour_par_jour(fin), fin)["erreur"])

    def test_retenu_sans_les_jours_gardes(self):
        fin = date(2026, 12, 15)
        hr = hr_jour_par_jour(fin)
        # gardé depuis le 1er octobre (76 jours, dans les 90 j et les 30 j)
        regle = {"regle": "holders_revenue", "exclusions": [], "periodes_gardees": [self.periode("2026-10-01", None)]}
        r = p.retenu_calcule(regle, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"]), (3650 - 760, 900 - 760, 0))
        self.assertEqual(r["exclu_365j"], 760)
        self.assertEqual(r["periodes_365j"], [{"indice": 0, "du": "2026-10-01", "au": "2026-12-15",
                                               "montant": 760.0, "raison": "gardés en trésorerie"}])
        self.assertNotIn("erreur", r)
        # toute la fenêtre gardée (période commencée avant) : retenu 0, tout le Holders Revenue exclu
        tout = dict(regle, periodes_gardees=[self.periode("2025-02-17", None)])
        r = p.retenu_calcule(tout, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"], r["exclu_365j"]), (0, 0, 0, 3650))
        # même chose avec des montants à virgule : l'addition jour par jour, faite dans un autre ordre,
        # peut dépasser la somme de la période d'un arrondi (cas réel de Jupiter) : retenu 0, pas d'erreur
        virgule = hr_jour_par_jour(fin, valeur=0.1)
        virgule["365j"]["somme"] = sum(virgule["par_jour"].values()) - 1e-9
        r = p.retenu_calcule(tout, virgule, fin)
        self.assertEqual(r["retenu_365j"], 0)
        self.assertNotIn("erreur", r)
        # un vrai dépassement reste une erreur
        virgule["365j"]["somme"] = sum(virgule["par_jour"].values()) - 1
        self.assertIn("plus grandes", p.retenu_calcule(tout, virgule, fin)["erreur"])
        # période fermée en cours de fenêtre, plus une exclusion datée retirée et une affichée à part
        fermee = {"regle": "holders_revenue", "periodes_gardees": [self.periode("2026-03-04", "2026-03-13")],
                  "exclusions": [{"date": "2026-12-01", "montant": 5, "dans_holders_revenue": True, "raison": "x"},
                                 {"date": "2026-06-01", "montant": 1000, "dans_holders_revenue": False, "raison": "y"}]}
        r = p.retenu_calcule(fermee, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"]), (3650 - 100 - 5, 900 - 5, 300 - 5))
        self.assertEqual(r["exclu_365j"], 100 + 5 + 1000)
        # période entièrement avant la fenêtre : sans effet
        r = p.retenu_calcule(dict(regle, periodes_gardees=[self.periode("2025-01-01", "2025-06-30")]), hr, fin)
        self.assertEqual((r["retenu_365j"], r["exclu_365j"], r["periodes_365j"]), (3650, 0, []))
        # jours sans donnée : le Holders Revenue reste incomplet (donnée manquante), sans erreur
        trou = hr_jour_par_jour(fin, manquants={date(2026, 11, 1)})
        r = p.retenu_calcule(regle, trou, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_30j"]), (None, 0))
        self.assertIn("incomplet", r["manque"])
        self.assertNotIn("erreur", r)

    def test_sans_detail_jour_par_jour(self):
        fin = date(2026, 12, 15)
        hr = {k: v for k, v in hr_jour_par_jour(fin).items() if k != "par_jour"}
        regle = {"regle": "holders_revenue", "exclusions": [], "periodes_gardees": [self.periode("2026-10-01", None)]}
        r = p.retenu_calcule(regle, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"], r["exclu_365j"]), (None, None, None, None))
        self.assertIn("relancer", r["erreur"])
        # sans période gardée, le détail n'est pas nécessaire
        self.assertEqual(p.retenu_calcule({"regle": "holders_revenue", "exclusions": []}, hr, fin)["retenu_365j"], 3650)

    def test_un_seul_libelle_garde(self):
        """Ex. dYdX : rachats gardés, récompenses des stakers versées et comptées."""
        fin = date(2026, 12, 15)
        hr = hr_jour_par_jour(fin)  # 10 $ par jour : 8 de rachats, 2 pour les stakers
        jours = hr["par_jour"]
        hr["libelles"] = {"url": "u", "par_jour": {"Rachats": {j: 8 for j in jours}, "Stakers": {j: 2 for j in jours}}}
        periode = dict(self.periode("2025-02-17", None), libelle="Rachats")
        regle = {"regle": "holders_revenue", "exclusions": [], "periodes_gardees": [periode]}
        liste = [("a", fiche("a"), {"defillama": "sa"})]
        self.assertEqual(p.verifier_retenus({"projets": {"a": regle}}, liste), {"a": regle})
        for mauvais in (" ", None, 3):
            with self.assertRaises(ValueError, msg=mauvais):
                p.verifier_retenus({"projets": {"a": dict(regle, periodes_gardees=[dict(periode, libelle=mauvais)])}}, liste)
        r = p.retenu_calcule(regle, hr, fin)
        self.assertEqual((r["retenu_365j"], r["retenu_90j"], r["retenu_30j"], r["exclu_365j"]), (730, 180, 60, 2920))
        self.assertNotIn("erreur", r)
        depuis_octobre = dict(regle, periodes_gardees=[dict(periode, du="2026-10-01")])
        self.assertEqual(p.retenu_calcule(depuis_octobre, hr, fin)["retenu_365j"], 3650 - 76 * 8)
        # détail absent, libellé inconnu, ou libellés qui ne redonnent pas le total : erreur, rien n'est retenu
        for libelles, attendu in (({"url": "u"}, "relancer"), (None, "relancer"),
                                  ({"par_jour": {"Autre": {j: 10 for j in jours}}}, "absent"),
                                  ({"par_jour": {"Rachats": {j: 8 for j in jours}}}, "ne redonne pas"),
                                  ({"par_jour": {"Rachats": {j: 10 for j in jours if j < "2026-10-01"},
                                                 "Rachats 2": {j: 10 for j in jours if j >= "2026-10-01"}}}, "renommé")):
            r = p.retenu_calcule(regle, dict(hr, libelles=libelles), fin)
            self.assertIsNone(r["retenu_365j"])
            self.assertIn(attendu, r["erreur"])

    def test_libelles_jour_par_jour(self):
        fin = date(2026, 12, 15)
        t = lambda j: int(datetime(j.year, j.month, j.day, tzinfo=timezone.utc).timestamp())
        points = [[t(date(2025, 12, 1)), {"A": 5}], [t(date(2025, 12, 16)), {"A": 3}], [t(fin), {"A": 1, "B": 2}]]
        with patch.object(p, "obtenir", return_value=points):
            avec, sans = p.libelles_llama("sa", fin, [], par_jour=True), p.libelles_llama("sa", fin, [])
        self.assertEqual(avec["365j"], {"A": 4, "B": 2})
        self.assertEqual(avec["par_jour"], {"A": {"2025-12-16": 3, "2026-12-15": 1}, "B": {"2026-12-15": 2}})
        self.assertNotIn("par_jour", sans)

    def test_detail_telecharge_seulement_pour_les_fiches_concernees(self):
        appels = []

        def faux_llama(slug, fin, anomalies, par_jour=False):
            appels.append((slug, par_jour))
            return {m: {"url": "u", "methodology": None, **{f"{n}j": {"somme": 1, "jours_manquants": 0,
                                                                    "premier_jour": None} for n in p.DUREES}}
                    for m in p.MESURES}

        liste = [("a", fiche("a"), {"defillama": "sa", "comparaison": ["ca"]}), ("b", fiche("b"), {"defillama": "sb"})]
        with patch.object(p, "llama", side_effect=faux_llama), \
                patch.object(p, "circulation", return_value={"url": "g"}), patch.object(p.time, "sleep"), \
                redirect_stdout(io.StringIO()):
            p.telecharger(liste, date(2026, 12, 15), [], frozenset({"a"}))
        self.assertEqual(appels, [("sa", True), ("ca", False), ("sb", False)])

    def test_jour_par_jour_garde_sur_365_jours(self):
        fin = date(2026, 12, 15)
        points = [[int(datetime(2025, 12, 1, tzinfo=timezone.utc).timestamp()) + 86400 * i, 2] for i in range(400)]
        with patch.object(p, "obtenir", return_value={"totalDataChart": points, "methodology": None}):
            m = p.llama("sa", fin, [], par_jour=True)
            sans = p.llama("sa", fin, [])
        jours = m["HoldersRevenue"]["par_jour"]
        self.assertEqual((len(jours), min(jours), max(jours)), (365, "2025-12-16", "2026-12-15"))
        self.assertEqual(sum(jours.values()), m["HoldersRevenue"]["365j"]["somme"])
        self.assertNotIn("par_jour", m["Revenue"])
        self.assertNotIn("par_jour", sans["HoldersRevenue"])
