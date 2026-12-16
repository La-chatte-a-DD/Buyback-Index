import json
import unittest
from unittest import mock

import circulation_hyperliquid as c

J = c.JOUR_MS


class TestCirculationHyperliquid(unittest.TestCase):
    def test_solde_de_l_equipe(self):
        moi, autre = "0xaaa", "0xbbb"
        ops = [
            {"time": 1, "delta": {"type": "spotGenesis", "token": "HYPE", "amount": "100"}},
            {"time": 2, "delta": {"type": "spotTransfer", "token": "HYPE", "amount": "10", "user": moi,
                                  "destination": autre, "fee": "1", "feeToken": "HYPE"}},
            {"time": 3, "delta": {"type": "send", "token": "HYPE", "amount": "5", "user": autre, "destination": moi}},
            {"time": 4, "delta": {"type": "spotTransfer", "token": "PURR", "amount": "50", "user": moi,
                                  "destination": autre}},
            {"time": 5, "delta": {"type": "cStakingTransfer", "token": "HYPE", "amount": "80", "isDeposit": True}},
        ]
        mouvements = c.mouvements_equipe(ops, [], [{"time": 6, "totalAmount": "2"}], {}, moi)
        self.assertEqual(c.solde(mouvements, 6), 94)
        self.assertEqual(c.solde(mouvements, 7), 96)

    def test_achats_et_ventes_au_comptant(self):
        paires = {"@1": ("HYPE", "USDC"), "@2": ("PURR", "HYPE"), "@3": ("PURR", "USDC")}
        executions = [
            {"time": 1, "coin": "@1", "side": "A", "sz": "1.0", "px": "30", "fee": "0.01", "feeToken": "USDC"},
            {"time": 2, "coin": "@1", "side": "B", "sz": "2.0", "px": "30", "fee": "0.5", "feeToken": "HYPE"},
            {"time": 3, "coin": "@2", "side": "B", "sz": "10", "px": "0.1", "fee": "0.1", "feeToken": "PURR"},
            {"time": 4, "coin": "@3", "side": "A", "sz": "10", "px": "0.2", "fee": "0", "feeToken": "USDC"},
            {"time": 5, "coin": "HYPE", "side": "A", "sz": "50", "px": "30", "fee": "1", "feeToken": "USDC"},
        ]
        mouvements = c.mouvements_equipe([], executions, [], paires)
        # vente de 1 ; achat de 2 moins 0,5 de frais ; achat de PURR payé 1 HYPE ; le reste ne touche pas au HYPE
        self.assertAlmostEqual(c.solde(mouvements, 10), -1 + 2 - 0.5 - 1)

    def test_hype_du_fonds(self):
        points = [(0, "100"), (10, "300")]
        bougies = [[{"t": 0, "T": 10, "o": "1", "c": "3", "l": "1", "h": "3"}]]
        estimation, minimum, maximum = c.hype_du_fonds(points, bougies, 5)
        self.assertAlmostEqual(estimation, 100)
        self.assertLess(minimum, estimation)
        self.assertGreater(maximum, estimation)
        with self.assertRaises(ValueError):
            c.hype_du_fonds(points, bougies, 11)

    def test_historique_complet_quelle_que_soit_la_limite(self):
        elements = [{"time": 1000 + i // 3, "id": i} for i in range(1203)]  # plusieurs éléments par instant

        def api(corps, limite):
            return [e for e in elements if e["time"] >= corps["startTime"]][:limite]

        for limite in (500, 2000):
            with mock.patch.object(c, "appel", lambda corps, limite=limite: api(corps, limite)):
                self.assertEqual(c.historique({"type": "x"}, 0), elements)

    def test_historique_plus_d_une_page_au_meme_instant(self):
        # 100 éléments avant, 600 au même instant, 50 après
        elements = ([{"time": i, "id": i} for i in range(100)] + [{"time": 500, "id": 1000 + i} for i in range(600)]
                    + [{"time": 600 + i, "id": 2000 + i} for i in range(50)])

        def api(corps, limite):
            return [e for e in elements if e["time"] >= corps["startTime"]][:limite]

        with mock.patch.object(c, "appel", lambda corps: api(corps, 500)):
            with self.assertRaises(ValueError):
                c.historique({"type": "x"}, 0)
        with mock.patch.object(c, "appel", lambda corps: api(corps, 2000)):
            self.assertEqual(c.historique({"type": "x"}, 0), elements)
        # peu d'éléments au même instant : pas d'arrêt
        petits = [{"time": 7, "id": 1}, {"time": 7, "id": 2}]
        with mock.patch.object(c, "appel", lambda corps: [e for e in petits if e["time"] >= corps["startTime"]]):
            self.assertEqual(c.historique({"type": "x"}, 0), petits)

    def test_recompenses_controlees(self):
        jour = [{"time": J, "source": "delegation", "totalAmount": "1"},
                {"time": 2 * J, "source": "delegation", "totalAmount": "1"}]
        self.assertEqual(c.recompenses_de_delegation(list(reversed(jour))), jour)
        with self.assertRaises(ValueError):
            c.recompenses_de_delegation([])
        with self.assertRaises(ValueError):
            c.recompenses_de_delegation(jour + [{"time": 3 * J, "source": "commission", "totalAmount": "1"}])
        with self.assertRaises(ValueError):
            c.recompenses_de_delegation(jour + [{"time": 4 * J, "source": "delegation", "totalAmount": "1"}])

    def test_stake_delegue_par_jour(self):
        historique = [
            {"time": 0, "delta": {"delegate": {"validator": "0xA", "amount": "100", "isUndelegate": False}}},
            {"time": 0, "delta": {"cDeposit": {"amount": "100"}}},
            {"time": J + J // 2, "delta": {"delegate": {"validator": "0xa", "amount": "50", "isUndelegate": True}}},
        ]
        recompenses = [{"time": J, "totalAmount": "9"}, {"time": 2 * J, "totalAmount": "4"}]
        jours, final = c.stake_par_jour(historique, recompenses, {"0xa": 0.1})
        self.assertEqual(jours[0], (J, 9.0, 100.0, 0.1))
        t, montant, stake, commission = jours[1]
        self.assertAlmostEqual(stake, (109 + 59) / 2)  # 109 HYPE la moitié du jour, 59 l'autre moitié
        self.assertAlmostEqual(final, 63)
        with self.assertRaises(ValueError):
            c.stake_par_jour(historique, recompenses, {"0xb": 0.1})

    def test_emissions_entre_deux_instants(self):
        jours = [(J, 10.0), (2 * J, 20.0)]
        self.assertAlmostEqual(c.emis_entre(jours, 0, 2 * J), 30)
        self.assertAlmostEqual(c.emis_entre(jours, J // 2, J), 5)

    def test_emissions_de_la_fenetre_et_bornes(self):
        # taux constant : chaque jour émet autant ; 4 jours, fenêtre = jours 2 et 3
        jours = [(i * J, 1.0, 100.0, 0.02) for i in range(1, 5)]
        modele, minimum, maximum = c.emissions_fenetre(jours, 40.0, J, 3 * J, 0.05)
        self.assertAlmostEqual(modele, 20)
        self.assertLess(minimum, modele)
        self.assertGreater(maximum, modele)
        # cas le plus haut : poids 1 dans la fenêtre, 0,95 en dehors
        self.assertAlmostEqual(maximum, 40 * 2 / (2 + 2 * 0.95))

    def test_controle_du_modele(self):
        # taux de 2 % par an sur 100 HYPE, total staké de 1 000 : 1 000 × 2 % ÷ 365 émis par jour
        jours = [(i * J, 100 * 0.02 / 365, 100.0, 0.0) for i in range(1, 11)]
        predit, ecart = c.controle_modele(jours, 10 * 1000 * 0.02 / 365, 1000.0)
        self.assertAlmostEqual(ecart, 0)

    def test_valeur_ramenee_a_une_date(self):
        releves = [{"instant": 10, "x": 100.0}, {"instant": 20, "x": 90.0}]
        self.assertEqual(c.a_la_date(releves, "x", 0), (110.0, 10.0))

    @staticmethod
    def donnees_coherentes(k=0.001, jours=8):
        """Réponses d'API minimales et cohérentes entre elles : l'équipe reçoit 1 000 HYPE à la genèse,
        les délègue le 01/01/2026 à un validateur sans commission, puis reçoit chaque jour k × ce
        qu'elle a délégué la veille (récompenses redéléguées). Elle est seule à staker : tout ce qui
        est émis lui revient. Fenêtre du 02/01 au 06/01/2026."""
        base, debut = c.ms("2026-01-01"), c.ms("2026-01-02")
        recompenses, delegue = [], 1000.0
        for i in range(1, jours + 1):
            montant = delegue * k
            recompenses.append({"time": base + i * J, "source": "delegation", "totalAmount": repr(montant)})
            delegue += montant
        details = {
            "heure": "2026-01-12T00:00:00+00:00",
            "tokenDetails": {"nonCirculatingUserBalances": [[c.EQUIPE, repr(delegue)], [c.FONDS, "100"]],
                             "futureEmissions": repr(10_000 - (delegue - 1000)),
                             "totalSupply": "20000", "circulatingSupply": "5000"},
            "operations_equipe": [{"time": base - 10 * J,
                                   "delta": {"type": "spotGenesis", "token": "HYPE", "amount": "1000"}}],
            "executions_equipe": [],
            "paires": {},
            "recompenses_equipe": recompenses,
            "delegations_equipe": [{"time": base, "delta": {"delegate": {"validator": "0xV", "amount": "1000",
                                                                         "isUndelegate": False}}}],
            "resume_staking_equipe": {"delegated": repr(delegue)},
            "validateurs": [{"validator": "0xv", "commission": "0", "stake": delegue * c.UNITE_STAKE}],
            "operations_emissions": [{"time": base - 10 * J,
                                      "delta": {"type": "spotGenesis", "token": "HYPE", "amount": "10000"}}],
            "valeur_fonds": [(debut - J, "1000"), (debut + J, "1000")],
            "bougies": [[{"t": debut - 2 * J, "T": debut + 2 * J, "o": "10", "c": "10", "l": "9", "h": "11"}]],
        }
        releves = [{"instant": c.ms("2026-01-07"), "circulation": 5000.0, "fonds": 100.0, "source": "a"},
                   {"instant": c.ms("2026-01-08"), "circulation": 5000.0, "fonds": 100.0, "source": "b"}]
        return details, releves

    def test_jours_de_recompenses_manquants_au_debut_ou_a_la_fin(self):
        # Un trou au milieu est refusé par recompenses_de_delegation ; au début ou à la fin, il n'y a
        # pas de trou : ce sont les contrôles du solde et du stake délégué de construire() qui arrêtent.
        details, releves = self.donnees_coherentes()
        self.assertEqual(c.construire("2026-01-02", "2026-01-06", details, releves)["fin"], 5000.0)
        for garder in (slice(1, None), slice(None, -1)):  # premier jour manquant, puis dernier
            details, releves = self.donnees_coherentes()
            gardees = details["recompenses_equipe"][garder]
            details["recompenses_equipe"] = gardees
            with self.assertRaisesRegex(ValueError, "solde de l'équipe"):
                c.construire("2026-01-02", "2026-01-06", details, releves)
            # même si le solde de l'API collait, le stake délégué reconstitué ne collerait plus
            solde = 1000 + sum(float(r["totalAmount"]) for r in gardees)
            details["tokenDetails"]["nonCirculatingUserBalances"][0][1] = repr(solde)
            with self.assertRaisesRegex(ValueError, "stake délégué"):
                c.construire("2026-01-02", "2026-01-06", details, releves)

    def test_fichier_coherent(self):
        r = json.loads(c.SORTIE.read_text(encoding="utf-8"))
        v = r["variation_fenetre"]
        self.assertAlmostEqual(r["debut"], r["fin"] - v["estimation"], places=3)
        self.assertEqual(r["facteur_dilution"], min(1, r["debut"] / r["fin"]))
        self.assertLessEqual(v["estimation"], v["maximum"])
        modele, minimum, maximum = v["emissions"]
        self.assertTrue(minimum <= modele <= maximum)
        k = r["controles"]
        self.assertAlmostEqual(k["regle_api"]["circulation_api"], k["regle_api"]["offre_moins_exclus_moins_emissions"],
                               places=3)
        for cle in ("equipe_aujourdhui", "stake_delegue_equipe_aujourdhui"):
            self.assertLessEqual(abs(k[cle]["api"] - k[cle]["reconstitue"]), c.TOLERANCE_HYPE)
        self.assertLessEqual(abs(k["modele_emissions"]["ecart"]), c.TOLERANCE_MODELE)


if __name__ == "__main__":
    unittest.main()
