import copy
import json
import unittest

import notes_e21 as n
import pilote_v3 as pilote


def donnees():
    fiches = n.lire(n.RACINE / "fiches.json")
    return (n.lire(n.ICI / "pilote_v3_resultats.json"), n.lire(n.ICI / "pilote_v3_retenu.json")["projets"],
            n.lire(n.ICI / "notes_e21_saisie.json"), fiches, n.reglages_du_depot(fiches))


class TestNotesE21(unittest.TestCase):
    def test_fichier_a_jour(self):
        self.assertEqual((n.RACINE / "notes_e21.json").read_text(encoding="utf-8"),
                         n.texte_json(n.generer()))

    def test_grille_publiee(self):
        """La page n'affiche les scores que si « publie » vaut true."""
        self.assertIs(json.loads((n.RACINE / "notes_e21.json").read_text(encoding="utf-8"))["publie"], True)

    def test_format_du_fichier(self):
        n.valider(json.loads((n.RACINE / "notes_e21.json").read_text(encoding="utf-8")))

    def test_pilotes(self):
        notes = n.generer()["notes"]
        attendu = {"hyperliquid": ("note", "98.6"), "uniswap": ("en_verification", "99.0"),
                   "thorchain": ("note", "9.8"), "meteora": ("en_verification", "2.9"),
                   "pancakeswap": ("en_verification", "65.1"), "pulsex": ("note", "65.2"),
                   "pendle": ("en_verification", "69.3"), "aethir": ("en_verification", "0.5")}
        for ident, (statut, valeur) in attendu.items():
            self.assertEqual(notes[ident]["statut"], statut, ident)
            self.assertEqual(str(n.affiche(notes[ident]["score"])), valeur, ident)
        # Lot 3 (20/12/2026) : rachats gardés sans burn dans la période, et Extended sans revenus DefiLlama.
        for ident in ("derive", "spark", "layerzero"):
            self.assertEqual((notes[ident]["statut"], notes[ident]["score"]), ("rachats_gardes", None), ident)
            self.assertIsNotNone(notes[ident]["garde"], ident)
        self.assertEqual((notes["extended"]["statut"], notes["extended"]["motif"]), ("hors_notation", "revenus"))
        # SUN et Venice (27/12/2026) : données déclarées incomplètes (donnees_incompletes).
        self.assertEqual((notes["sun"]["statut"], notes["sun"]["motif"]), ("hors_notation", "montants_reverses"))
        self.assertEqual((notes["venice"]["statut"], notes["venice"]["motif"]), ("hors_notation", "revenus"))
        for ident, (bas, haut) in {"pump-fun": ("48.4", "56.3"), "render": ("88.5", "94.9"),
                                   "collector-crypt": ("0.1", "0.4")}.items():
            self.assertEqual(notes[ident]["statut"], "hors_notation", ident)
            self.assertIsNone(notes[ident]["score"])
            self.assertEqual([str(n.affiche(v)) for v in notes[ident]["fourchette"]], [bas, haut], ident)

    def test_lot1_des_fiches_manquantes(self):
        """27/12/2026 : StonkFun (protocole lancé pendant la période), nest, Tornado Cash, Pharaoh, Usual."""
        notes = n.generer()["notes"]
        stonk = notes["stonkfun"]
        self.assertEqual((stonk["statut"], str(n.affiche(stonk["score"])), stonk["facteur_dilution"]),
                         ("en_verification", "59.4", 1))
        self.assertEqual(stonk["debut_protocole"], {"date": "2026-07-23", "premier_jour": "2026-07-25"})
        self.assertEqual(stonk["jeunesse"]["lancement"], "2026-07-23")
        self.assertEqual((notes["pharaoh"]["statut"], notes["pharaoh"]["motif"]), ("hors_notation", "circulation"))
        nest = notes["nest"]  # circulation lue on-chain (circulation_nest.py)
        self.assertEqual((nest["statut"], str(n.affiche(nest["score"])), nest["circulation"]["date_debut"]),
                         ("en_verification", "65.3", "2025-12-15"))
        torn = notes["tornado-cash"]  # circulation lue on-chain le 28/12/2026 (circulation_ethereum.py)
        self.assertEqual((torn["statut"], str(n.affiche(torn["score"]))), ("en_verification", "100.0"))
        autres = [i for i, note in notes.items() if note["debut_protocole"] and i not in ("stonkfun", "pons", "fables", "up", "topaz")]
        self.assertEqual(autres, [])

    def test_lot5_des_fiches_manquantes(self):
        """29/12/2026 : Veranta (sauts expliqués le même jour, lus on-chain), up et Tree News (circulation lue on-chain), Overtime, Maple (gardés)."""
        notes = n.generer()["notes"]
        for ident, valeur in {"up": "73.5", "overtime": "30.4", "tree-news": "100.0", "veranta": "14.2"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))),
                             ("en_verification", valeur), ident)
        self.assertTrue(all(s["explique"] for s in notes["veranta"]["circulation"]["sauts"]))
        up = notes["up"]
        self.assertEqual((up["jeunesse"]["lancement"], up["circulation"]["date_debut"]), ("2026-07-10", "2026-07-13"))
        # Maple : montant publié par le projet, pas celui que DefiLlama suppose (2,73 M$)
        self.assertEqual((notes["maple"]["statut"], notes["maple"]["garde_usd"], len(notes["maple"]["garde"])),
                         ("rachats_gardes", 1252349, 2))

    def test_lot6_des_fiches_manquantes(self):
        """29/12/2026 : Bankr, Resupply (versements lus on-chain), Orca et Aquarius (jours sans donnée acceptés,
        circulation d'Aquarius lue on-chain) ; Hookit (suivi depuis le 27/12) hors notation."""
        notes = n.generer()["notes"]
        for ident, valeur in {"bankr": "2.5", "resupply": "39.7", "orca": "33.8", "aquarius": "83.8"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))),
                             ("en_verification", valeur), ident)
        self.assertEqual((notes["hookit"]["statut"], notes["hookit"]["motif"]), ("hors_notation", "revenus"))
        self.assertEqual(round(notes["resupply"]["retenu_usd"]["365j"]), 728873)

    def test_lot7_des_fiches_manquantes(self):
        """29/12/2026 : stake.link (circulation lue on-chain) noté ; Ekubo garde ses rachats ; THENA, THORWallet et
        Strike Finance hors notation, faute de données fiables chez DefiLlama."""
        notes = n.generer()["notes"]
        self.assertEqual((notes["stake-link"]["statut"], str(n.affiche(notes["stake-link"]["score"]))),
                         ("en_verification", "70.6"))
        self.assertEqual((notes["ekubo"]["statut"], round(notes["ekubo"]["garde_usd"])), ("rachats_gardes", 156549))
        for ident, motif in {"thena": "montants_reverses", "thorwallet": "revenus", "strike-finance": "revenus"}.items():
            self.assertEqual((notes[ident]["statut"], notes[ident]["motif"]), ("hors_notation", motif), ident)

    def test_lot8_des_fiches_manquantes(self):
        """30/12/2026 : Origin (hausse d'octobre 2026 expliquée) et Chainflip (circulation lue on-chain) notés ; Metaplex
        garde ses rachats ; Yearn et Nexus Mutual hors notation, DefiLlama ne mesurant pas la bonne donnée."""
        notes = n.generer()["notes"]
        for ident, valeur in {"origin-protocol": "86.8", "chainflip": "99.6"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))), ("en_verification", valeur))
        self.assertEqual((notes["metaplex"]["statut"], round(notes["metaplex"]["garde_usd"])), ("rachats_gardes", 1478258))
        for ident, motif in {"yearn": "revenus", "nexus-mutual": "montants_reverses"}.items():
            self.assertEqual((notes[ident]["statut"], notes[ident]["motif"]), ("hors_notation", motif), ident)

    def test_lot9_des_fiches_manquantes(self):
        """30/12/2026 : Metronome, Kittenswap, Blackhole et Shadow Exchange (sans les frais comptés deux fois) notés ; VVS Finance
        et Stake DAO hors notation, DefiLlama ne mesurant pas la bonne donnée."""
        notes = n.generer()["notes"]
        for ident, valeur in {"metronome": "11.1", "kittenswap": "98.1", "blackhole": "63.3", "shadow-exchange": "67.9"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))), ("en_verification", valeur))
        self.assertEqual(round(notes["shadow-exchange"]["exclu_usd"]), 441679)
        for ident, motif in {"vvs-finance": "montants_reverses", "stake-dao": "revenus"}.items():
            self.assertEqual((notes[ident]["statut"], notes[ident]["motif"]), ("hors_notation", motif), ident)

    def test_lot10_des_fiches_manquantes(self):
        """30/12/2026 : Rocket Pool (versements pas encore faits exclus, jour oublié par DefiLlama ajouté), Topaz (depuis le lancement en mai), Beefy et Livepeer (part vraiment partagée
        avec les stakers) notés ; Quickswap et Minswap hors notation. Toutes les fiches du classement sont faites."""
        notes = n.generer()["notes"]
        for ident, valeur in {"rocket-pool": "83.1", "topaz": "37.2", "beefy": "35.6", "livepeer": "12.4"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))), ("en_verification", valeur))
        for ident, motif in {"quickswap": "montants_reverses", "minswap": "revenus"}.items():
            self.assertEqual((notes[ident]["statut"], notes[ident]["motif"]), ("hors_notation", motif), ident)
        self.assertEqual((notes["rocket-pool"]["debut_programme"], round(notes["rocket-pool"]["exclu_usd"])), ("2026-06-21", 17414))
        topaz = notes["topaz"]
        self.assertEqual((topaz["debut_protocole"], topaz["circulation"]["date_debut"]), ({"date": "2026-05-17", "premier_jour": "2026-05-18"}, "2026-05-18"))
        self.assertEqual(len(notes), 90)

    def test_jours_sans_donnee(self):
        """Seuls quatre projets ont des jours isolés sans donnée DefiLlama ; ils sont affichés, avec le montant ajouté."""
        notes = n.generer()["notes"]
        self.assertEqual({i: x["jours_sans_donnee"]["dates"] for i, x in notes.items() if x["jours_sans_donnee"]},
                         {"orca": ["2026-03-20", "2026-03-21"], "apex": ["2026-08-21", "2026-08-22"], "beefy": ["2026-08-31"],
                          "aquarius": ["2026-11-29"]})
        orca = notes["orca"]
        self.assertEqual(orca["jours_sans_donnee"]["revenus_ajoutes"], 86954)
        self.assertEqual(orca["revenus_usd"]["365j"], 7439816 + 86954)
        self.assertEqual(orca["retenu_usd"]["365j"], 2573526)

    def test_jours_sans_donnee_controles(self):
        for faux in ([], {"dates": [], "revenus_ajoutes": 1}, {"dates": ["2026-03-21", "2026-03-20"], "revenus_ajoutes": 1},
                     {"dates": ["2026-12-15"], "revenus_ajoutes": 1}, {"dates": ["2026-03-20"], "revenus_ajoutes": -1},
                     {"dates": ["2026-03-20", "2026-03-21", "2026-03-22", "2026-03-23"], "revenus_ajoutes": 1}):
            objet = n.generer()
            objet["notes"]["orca"]["jours_sans_donnee"] = faux
            with self.assertRaises(n.ErreurNotes, msg=faux):
                n.valider(objet)

    def test_lot2_des_fiches_manquantes(self):
        """27/12/2026 : Sat Rush (montants incomplets), Convex (part de cvxCRV retirée), Yield Basis, Hydrex, ApeX."""
        notes = n.generer()["notes"]
        # montants du 10 au 16/09/2026 comptés 0 par DefiLlama alors que son code date le partage du 10/09
        self.assertEqual((notes["sat-rush"]["statut"], notes["sat-rush"]["motif"]), ("hors_notation", "montants_reverses"))
        # Hydrex (burn) expliqué, Kinetiq et Yield Basis lus on-chain le 28/12/2026
        for ident, valeur in {"hydrex": "58.1", "kinetiq": "29.6", "yield-basis": "26.3"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))),
                             ("en_verification", valeur), ident)
        # Convex : saut du 31/03/2026 expliqué le 28/12/2026 (transfert vers la trésorerie)
        convex = notes["convex"]
        self.assertEqual((convex["statut"], str(n.affiche(convex["score"]))), ("en_verification", "75.4"))
        self.assertEqual(round(convex["exclu_usd"]), 1820245)
        # ApeX : les deux jours sans donnée ne changent rien, tous les APEX rachetés étant gardés (29/12/2026)
        self.assertEqual((notes["apex"]["statut"], notes["apex"]["garde_usd"]), ("rachats_gardes", 3283255))
        self.assertEqual(notes["apex"]["garde"][0]["verrou"], "declaration")

    def test_lot3_des_fiches_manquantes(self):
        """28/12/2026 : Pons, THORSwap (versements lus on-chain), RamsesX, Venus (sauts communs), SSV Network."""
        notes = n.generer()["notes"]
        for ident, valeur in {"pons": "65.2", "thorswap": "40.2", "ramses": "67.0", "venus": "26.4",
                              "ssv-network": "69.6"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))),
                             ("en_verification", valeur), ident)
        self.assertEqual(notes["pons"]["jeunesse"]["lancement"], "2026-07-13")
        self.assertEqual([s["dates"] for s in notes["venus"]["circulation"]["sauts"]],
                         [["2026-02-10", "2026-02-11"], ["2026-03-12", "2026-03-13"]])

    def test_lot4_des_fiches_manquantes(self):
        """28/12/2026 : Railgun, dYdX (seul le libellé des rachats est gardé), Fables (sauts), Grvt, GODL."""
        notes = n.generer()["notes"]
        for ident, valeur in {"railgun": "39.5", "dydx": "15.2"}.items():
            self.assertEqual((notes[ident]["statut"], str(n.affiche(notes[ident]["score"]))),
                             ("en_verification", valeur), ident)
        dydx = notes["dydx"]
        self.assertEqual((dydx["retenu_usd"]["365j"], dydx["garde_usd"]), (430481, 2152395))
        self.assertEqual(dydx["garde"][0]["verrou"], "aucun")
        self.assertEqual((notes["fables"]["statut"], notes["fables"]["motif"]), ("hors_notation", "sauts"))
        self.assertEqual((notes["grvt"]["statut"], notes["grvt"]["motif"]), ("hors_notation", "revenus"))
        self.assertEqual((notes["godl"]["statut"], notes["godl"]["motif"]), ("hors_notation", "circulation"))

    def test_sauts_communs(self):
        """Décision du 28/12/2026 : aller-retour commun de CoinGecko = expliqué si son solde fait moins de 3 %."""
        usual = n.generer()["notes"]["usual"]
        self.assertEqual((usual["statut"], usual["motif"], str(n.affiche(usual["score"]))), ("en_verification", None, "13.3"))

        def refuse(ident, modifier):
            resultats, retenus, saisie, fiches, reglages = donnees()
            if ident == "tornado-cash":  # comme avant la lecture on-chain : série CoinGecko et ses sauts
                projet = resultats["projets"][ident]
                reglages[ident].pop("reconstitution")
                projet["circulation_retenue"] = pilote.circulation_retenue(
                    reglages[ident], projet["coingecko"], resultats["date_fin"])
                projet["score_E21"] = pilote.score(projet["taux_retenu_365j"],
                                                   projet["circulation_retenue"]["facteur_dilution"])
                saisie["projets"][ident]["sauts"] = [{"dates": d, "explique": False} for d in (
                    ["2026-01-01"], ["2026-01-23", "2026-03-13"], ["2026-06-27", "2026-06-30"], ["2026-07-10", "2026-08-13"])]
                trouver(saisie["projets"][ident]["sauts"], "2026-06-27").update(
                    commun=True, explique=True, explication={"fr": "x", "en": "x"})
            modifier(saisie["projets"][ident]["sauts"])
            with self.assertRaisesRegex(n.ErreurNotes, "commun"):
                n.construire(resultats, retenus, saisie, fiches, reglages)

        def trouver(sauts, debut):
            return next(s for s in sauts if s["dates"][0] == debut)

        def ouvrir(s):  # aller-retour commun laissé non expliqué
            for cle in ("commun", "explication"):
                s.pop(cle)
            s["explique"] = False

        def separer(sauts):  # les deux moitiés déclarées à part, non expliquées
            s = trouver(sauts, "2026-01-01")
            sauts.remove(s)
            sauts += [{"dates": [j], "explique": False} for j in s["dates"]]

        def declarer(debut):
            return lambda sauts: trouver(sauts, debut).update(
                {"commun": True, "explique": True, "explication": {"fr": "x", "en": "x"}})

        refuse("usual", lambda sauts: ouvrir(trouver(sauts, "2026-02-10")))
        refuse("usual", separer)
        refuse("tornado-cash", declarer("2026-07-10"))  # solde de 54 %
        refuse("tornado-cash", declarer("2026-01-23"))  # hors des dates communes
        refuse("convex", declarer("2026-03-31"))  # saut simple
        refuse("usual", lambda sauts: trouver(sauts, "2026-02-10").update(explique=False))
        texte = {"fr": "x", "en": "x"}
        # expliqué sans « commun » : ne contourne pas le seuil
        refuse("tornado-cash", lambda sauts: trouver(sauts, "2026-07-10").update(explique=True, explication=texte))
        refuse("usual", lambda sauts: trouver(sauts, "2026-01-01").pop("commun"))

        def une_moitie(sauts):
            separer(sauts)
            sauts[-1].update(explique=True, explication=texte)
        refuse("usual", une_moitie)

    def test_date_dans_deux_sauts(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"]["convex"]["sauts"].append({"dates": ["2026-07-10"], "explique": False})
        with self.assertRaisesRegex(n.ErreurNotes, "deux sauts"):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_preuve_des_sauts_communs(self):
        """sauts_communs.json suit les dates et le seuil du code, et contient les projets déclarés."""
        preuve = json.loads((n.ICI / "sauts_communs.json").read_text(encoding="utf-8"))
        groupes = {tuple(g["dates"]): g["tokens"] for g in preuve["groupes"]}
        self.assertEqual(set(groupes), {(a, b) for a, fins in n.SAUTS_COMMUNS.items() for b in fins})
        _, _, saisie, fiches, _ = donnees()
        gecko = {f["id"]: f["gecko_id"] for f in fiches["fiches"]}
        declares = 0
        for ident, projet in saisie["projets"].items():
            for s in projet.get("sauts", []):
                if s.get("commun"):
                    declares += 1
                    self.assertIn(gecko[ident], groupes[tuple(s["dates"])], ident)
        self.assertEqual(declares, 26)
        for dates, tokens in groupes.items():
            self.assertTrue(all(t["solde_pct_circulation"] < n.SOLDE_COMMUN_MAX for t in tokens.values()), dates)

    def test_debut_protocole_controle(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        reglages["stonkfun"]["debut_protocole"]["date"] = "2026-07-24"  # réglage changé sans recalcul
        with self.assertRaisesRegex(n.ErreurNotes, "debut_protocole"):
            n.construire(resultats, retenus, saisie, fiches, reglages)
        for faux in ({"date": "2026-07-20", "premier_jour": "2026-07-25"},  # plus de 3 jours
                     {"date": "2026-07-26", "premier_jour": "2026-07-25"}, {"date": "2026-07-23"}, "2026-07-23"):
            objet = n.generer()
            objet["notes"]["stonkfun"]["debut_protocole"] = faux
            with self.assertRaises(n.ErreurNotes, msg=faux):
                n.valider(objet)

    def test_score_repris_du_pilote(self):
        resultats = donnees()[0]
        notes = n.generer()["notes"]
        for ident in ("hyperliquid", "uniswap", "thorchain", "meteora"):
            p = resultats["projets"][ident]
            prudent = p["circulation_retenue"].get("facteur_dilution_prudent")
            attendu = p["score_E21"]
            if prudent is not None and n.affiche(n.pilote.score(p["taux_retenu_365j"], prudent)) != n.affiche(attendu):
                attendu = n.pilote.score(p["taux_retenu_365j"], prudent)  # borne prudente retenue
            self.assertEqual(notes[ident]["score"], attendu, ident)

    def test_circulation_officielle_hyperliquid(self):
        officielle = n.lire(n.ICI / "circulation_hyperliquid.json")
        c = n.generer()["notes"]["hyperliquid"]["circulation"]
        self.assertEqual((c["source"], c["debut"], c["fin"], c["sauts"]),
                         ("api_officielle", officielle["debut"], officielle["fin"], []))
        # Le pilote calcule lui-même avec la circulation reconstituée (CoinGecko ne sert que de contrôle).
        retenue = donnees()[0]["projets"]["hyperliquid"]["circulation_retenue"]
        self.assertEqual((retenue["serie"], retenue["facteur_dilution"]),
                         ("circulation_hyperliquid.json", officielle["facteur_dilution"]))
        # Baisse estimée ; la note affichée est celle du facteur prudent dès qu'il la change au dixième.
        self.assertLessEqual(officielle["variation_fenetre"]["estimation"], 0)
        taux = n.lire(n.ICI / "pilote_v3_resultats.json")["projets"]["hyperliquid"]["taux_retenu_365j"]
        note = n.generer()["notes"]["hyperliquid"]
        prudent = n.pilote.score(taux, officielle["facteur_dilution_prudent"])
        if n.affiche(prudent) != n.affiche(n.pilote.score(taux, officielle["facteur_dilution"])):
            self.assertEqual((note["score"], note["facteur_dilution"]), (prudent, officielle["facteur_dilution_prudent"]))
        else:
            self.assertEqual(note["facteur_dilution"], officielle["facteur_dilution"])

    def test_borne_prudente_retenue(self):
        # Facteur prudent qui change la note au dixième : la note et le facteur affichés prennent la borne
        # prudente (décision du 17/12/2026), sans arrêt du calcul.
        resultats, retenus, saisie, fiches, reglages = donnees()
        p = resultats["projets"]["hyperliquid"]
        fichier = n.lire(n.ICI / "circulation_hyperliquid.json")
        fichier["facteur_dilution_prudent"] = p["circulation_retenue"]["facteur_dilution_prudent"] = 0.95
        original = n.pilote.lire
        n.pilote.lire = lambda chemin: fichier if chemin.name == "circulation_hyperliquid.json" else original(chemin)
        try:
            note = n.construire(resultats, retenus, saisie, fiches, reglages)["notes"]["hyperliquid"]
        finally:
            n.pilote.lire = original
        self.assertEqual((note["statut"], note["facteur_dilution"]), ("note", 0.95))
        self.assertEqual(note["score"], n.pilote.score(p["taux_retenu_365j"], 0.95))
        self.assertNotEqual(n.affiche(note["score"]), n.affiche(p["score_E21"]))

    def reconstitution_refusee(self, changer_saisie=None, changer_fichier=None):
        resultats, retenus, saisie, fiches, reglages = donnees()
        if changer_saisie:
            changer_saisie(saisie["projets"]["hyperliquid"])
        fichier = n.lire(n.ICI / "circulation_hyperliquid.json")
        if changer_fichier:
            changer_fichier(fichier)
        original = n.pilote.lire  # notes_e21 relit le fichier avec pilote_v3.lire_reconstitution
        n.pilote.lire = lambda chemin: fichier if chemin.name == "circulation_hyperliquid.json" else original(chemin)
        try:
            with self.assertRaises(n.ErreurNotes):
                n.construire(resultats, retenus, saisie, fiches, reglages)
        finally:
            n.pilote.lire = original

    def test_reconstitution_controlee(self):
        self.reconstitution_refusee(changer_fichier=lambda f: f.update(date_debut="2025-12-01"))
        self.reconstitution_refusee(changer_fichier=lambda f: f.update(facteur_dilution=0.9))
        # fichier régénéré après le calcul du pilote (ici, facteur prudent différent)
        self.reconstitution_refusee(changer_fichier=lambda f: f.update(facteur_dilution_prudent=0.98))
        self.reconstitution_refusee(changer_saisie=lambda s: s["circulation"].update(source="coingecko"))
        # nest : règle de CoinGecko appliquée on-chain, donc jamais « Noté »
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"]["nest"]["circulation"]["source"] = "outil"
        with self.assertRaisesRegex(n.ErreurNotes, "nest"):
            n.construire(resultats, retenus, saisie, fiches, reglages)
        # source outil (notre lecture on-chain, ex. PulseX) : acceptée comme api_officielle
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"]["hyperliquid"]["circulation"]["source"] = "outil"
        note = n.construire(resultats, retenus, saisie, fiches, reglages)["notes"]["hyperliquid"]
        self.assertEqual((note["statut"], note["circulation"]["source"]), ("note", "outil"))
        self.reconstitution_refusee(changer_saisie=lambda s: s.update(
            sauts=[{"dates": ["2026-05-27"], "explique": False}]))
        # la circulation reconstituée se règle dans pilote_v3_projets.json, plus dans la saisie
        self.reconstitution_refusee(changer_saisie=lambda s: s["circulation"].update(
            reconstitution="circulation_hyperliquid.json"))

    def refuse(self, changer):
        resultats, retenus, saisie, fiches, reglages = donnees()
        changer(resultats, saisie)
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)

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
            resultats, retenus, saisie, fiches, reglages = donnees()
            changer(resultats, saisie)
            retenus["uniswap"] = resultats["projets"]["uniswap"]["retenu"]["regle"]
            return lambda: n.construire(resultats, retenus, saisie, fiches, reglages)

        for changer in (texte_sans_exclusion, exclusion_sans_texte, retenu_en_erreur,
                        manuel(0.0, True),      # texte d'exclusion, mais rien d'exclu
                        manuel(None, False)):   # montant exclu pas encore chiffré, sans texte
            with self.assertRaises(n.ErreurNotes, msg=changer.__name__):
                essai(changer)()
        essai(manuel(596000000.0, True))()  # règle manuelle cohérente : acceptée
        essai(manuel(0.0, False))()

        def garde(garder_texte, avec_garde=True):
            # Uniswap sans exclusion datée, mais avec une période de rachats gardés dans les 365 jours
            def changer(resultats, saisie):
                retenu = resultats["projets"]["uniswap"]["retenu"]
                retenu["regle"]["exclusions"], retenu["exclusions_365j"] = [], []
                retenu["regle"]["periodes_gardees"] = [{"du": "2026-10-01", "au": None, "raison": "gardés",
                                                        "source": "https://example.org/annonce"}]
                retenu["periodes_365j"] = [{"indice": 0, "du": "2026-10-01", "au": resultats["date_fin"],
                                            "montant": 0.0, "raison": "gardés"}]
                retenu["exclu_365j"] = 0.0
                if not garder_texte:
                    saisie["projets"]["uniswap"]["exclusion"] = None
                if avec_garde:
                    saisie["projets"]["uniswap"]["garde"] = copy.deepcopy(GARDE)
            changer.__name__ = f"garde_{garder_texte}_{avec_garde}"
            return changer

        with self.assertRaises(n.ErreurNotes):
            essai(garde(False))()  # rachats gardés sans explication
        with self.assertRaises(n.ErreurNotes):
            essai(garde(True, avec_garde=False))()  # rachats gardés sans dire qui peut les retirer
        essai(garde(True))()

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
        self.assertEqual(n.statut_et_score("coingecko", 40, None), ("en_verification", None, 40, None))

    def test_hausse_non_expliquee_change_la_note(self):
        # +25 % de circulation, dont 25 non expliqués : 40 avec le saut, 50 sans.
        regle = n.regle_transition(100, 125, 0.5, [{"variation": 25, "explique": False}])
        self.assertEqual((regle["score_sans_hausses"], regle["score_sans_baisses"]), (50, 40))
        self.assertEqual(n.statut_et_score("outil", 40, regle), ("hors_notation", "sauts", None, [40, 50]))

    def test_hausses_plus_grandes_que_l_offre(self):
        # Exemple : offre 100 → 125, dont +200 non expliqués et −190 non expliqués (aller-retour non regroupé).
        regle = n.regle_transition(100, 125, 0.5, [{"variation": 200, "explique": False},
                                                   {"variation": -190, "explique": False}])
        self.assertIsNone(regle["fin_sans_hausses"])
        self.assertEqual(regle["score_sans_hausses"], 50)  # facteur 1 : aucune dilution mesurable
        self.assertAlmostEqual(regle["score_sans_baisses"], 0.5 * 100 * 100 / 315)
        self.assertEqual(n.statut_et_score("coingecko", 40, regle)[:2], ("hors_notation", "sauts"))
        bon = n.generer()
        bon["notes"]["pump-fun"]["circulation"]["regle_transition"]["fin_sans_hausses"] = None
        n.valider(bon)
        for valeur in (0, -5, "x"):
            bon["notes"]["pump-fun"]["circulation"]["regle_transition"]["fin_sans_hausses"] = valeur
            with self.assertRaises(n.ErreurNotes):
                n.valider(bon)

    def test_notes_identiques_au_dixieme(self):
        # La baisse non expliquée ne change la note qu'au centième : le statut normal reste.
        regle = n.regle_transition(1000, 1000, 0.5, [{"variation": -0.4, "explique": False}])
        self.assertEqual(str(n.affiche(regle["score_sans_baisses"])), "50.0")
        self.assertEqual(n.statut_et_score("api_officielle", 50, regle), ("note", None, 50, None))

    def test_statut_selon_la_source(self):
        self.assertEqual(n.statut_et_score("outil", 10, None)[0], "note")
        self.assertEqual(n.statut_et_score("api_officielle", 10, None)[0], "note")
        self.assertEqual(n.statut_et_score("coingecko", 10, None)[0], "en_verification")
        with self.assertRaises(n.ErreurNotes):
            n.statut_et_score("coinmarketcap", 10, None)

    def test_publication_exige_toutes_les_fiches(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["publie"] = True
        n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))  # toutes les fiches de fiches.json sont saisies
        del saisie["projets"]["venice"]  # une fiche manquante : publication refusée
        with self.assertRaisesRegex(n.ErreurNotes, "publication impossible"):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_taux_incoherent_refuse(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        resultats["projets"]["uniswap"]["taux_retenu_90j"] = 0.5
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_retenu_modifie_sans_recalcul_refuse(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        retenus["meteora"]["exclusions"][0]["montant"] = 1
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_saut_inconnu_sans_variation_refuse(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"]["uniswap"]["sauts"] = [{"dates": ["2026-01-01"], "explique": False}]
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_saut_explique_sans_explication_refuse(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"]["thorchain"]["sauts"][0].pop("explication")
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_format_refuse_les_erreurs(self):
        bon = n.generer()
        for modifier in (lambda o: o.update(grille="v2"),
                         lambda o: o["notes"]["uniswap"].update(score=101),
                         lambda o: o["notes"]["meteora"].update(fourchette=[3, 2]),
                         lambda o: o["notes"]["thorchain"]["circulation"].update(source="cmc"),
                         lambda o: o["notes"]["hyperliquid"]["sources"][0].update(url="javascript:alert(1)"),
                         # refusés aussi par index.html (relecture Codex du 16/12, point f)
                         lambda o: o["notes"]["hyperliquid"]["sources"][0].update(url="https://"),
                         lambda o: o["notes"]["hyperliquid"]["sources"][0].update(url="https://a b.org"),
                         lambda o: o["notes"]["hyperliquid"]["sources"][0].update(url="https://example.org:99999"),
                         lambda o: o["notes"]["hyperliquid"]["sources"][0].update(url="https://example.org:443"),
                         lambda o: o.update(maj="2026-99-99"),
                         lambda o: o["notes"]["uniswap"].update(verifie_le="2026-02-30")):
            objet = copy.deepcopy(bon)
            modifier(objet)
            with self.assertRaises(n.ErreurNotes):
                n.valider(objet)



SOURCE = "https://example.org/annonce-officielle"
GARDE = [{"adresse": "0x9A709B7B69EA42D5eeb1ceBC48674C69E1569eC6", "chaine": "Ethereum",
          "lien": "https://etherscan.io/address/0x9A709B7B69EA42D5eeb1ceBC48674C69E1569eC6",
          "contrat": {"fr": "Contrat à délai (timelock).", "en": "Timelock contract."},
          "qui_peut_retirer": {"fr": "Un multisig de l'équipe.", "en": "A team multisig."},
          "delai": {"fr": "2 jours minimum.", "en": "2 days minimum."},
          "contournement": {"fr": "Un second multisig peut exécuter sans délai.",
                            "en": "A second multisig can execute with no delay."},
          "verrou": "declaration", "verifie_le": "2026-12-16",
          "sources": [{"label": {"fr": "Code du contrat", "en": "Contract code"},
                       "url": "https://etherscan.io/address/0x9A709B7B69EA42D5eeb1ceBC48674C69E1569eC6#code"}]}]
RAISON = {"fr": "Raison écrite à la main.", "en": "Reason written by hand."}


class TestStatutsEtRegles(unittest.TestCase):
    """Hors notation faute de données, token de moins d'un an, programme commencé pendant la période."""

    def hors_notation(self, changer, saisie_projet=None, ident="uniswap"):
        """Modifie les résultats du pilote pour `ident` (la circulation retenue est recalculée comme le
        ferait le pilote), puis renvoie la note générée avec une saisie réduite à la raison."""
        resultats, retenus, saisie, fiches, reglages = donnees()
        p = resultats["projets"][ident]
        changer(p, reglages[ident])
        p["circulation_retenue"] = n.pilote.circulation_retenue(reglages[ident], p["coingecko"], resultats["date_fin"])
        ancienne = saisie["projets"][ident]
        saisie["projets"][ident] = saisie_projet if saisie_projet is not None else {
            "mecanisme": ancienne["mecanisme"], "hors_notation": RAISON, "sources": [], "verifie_le": "2026-12-16"}
        objet = n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))
        return objet["notes"][ident]

    def sans_slug(self, p, reglage):
        p["slug"], p["defillama"], reglage["defillama"] = None, {}, None

    def test_revenus_absents(self):
        note = self.hors_notation(self.sans_slug)
        self.assertEqual((note["statut"], note["motif"], note["score"], note["fourchette"], note["motif_detail"]),
                         ("hors_notation", "revenus", None, None, RAISON))
        self.assertTrue(all(note[k] is None for k in n.CHIFFRES))
        self.assertEqual(list(note), list(n.CLES_NOTE))
        self.assertEqual([s["url"] for s in note["sources"]], ["https://www.coingecko.com/en/coins/uniswap"])

    def test_raison_obligatoire_et_saisie_reduite(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        mecanisme = saisie["projets"]["uniswap"]["mecanisme"]
        for saisie_projet in ({"mecanisme": mecanisme, "sources": [], "verifie_le": "2026-12-16"},  # pas de raison
                              {"mecanisme": mecanisme, "hors_notation": RAISON, "verifie_le": "2026-12-16",
                               "sauts": []},  # champ en trop
                              {"mecanisme": mecanisme, "hors_notation": {"fr": "x"}, "verifie_le": "2026-12-16"}):
            with self.assertRaises(n.ErreurNotes, msg=saisie_projet):
                self.hors_notation(self.sans_slug, saisie_projet)

    def test_raison_refusee_si_rien_ne_manque(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"]["uniswap"]["hors_notation"] = RAISON
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)
        del saisie["projets"]["uniswap"]["hors_notation"]
        saisie["projets"]["uniswap"]["statut"] = "hors_notation"  # champ inconnu : pas de statut choisi à la main
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_motif_selon_la_donnee_qui_manque(self):
        def revenu_incomplet(p, reglage):
            p["defillama"]["uniswap"]["Revenue"]["365j"]["jours_manquants"] = 3

        def reverse_incomplet(p, reglage):
            p["retenu"]["manque"] = "Holders Revenue incomplet sur 365 j"

        def circulation_absente(p, reglage):
            p["coingecko"].update(circulation_debut=None, facteur_dilution=n.pilote.NC)

        def tout_manque(p, reglage):
            reverse_incomplet(p, reglage)
            circulation_absente(p, reglage)

        for changer, motif in ((revenu_incomplet, "revenus"), (reverse_incomplet, "montants_reverses"),
                               (circulation_absente, "circulation"), (tout_manque, "montants_reverses")):
            self.assertEqual(self.hors_notation(changer)["motif"], motif, changer.__name__)

    def test_donnee_declaree_incomplete(self):
        # Source montrant que DefiLlama ne compte qu'une partie (ex. SUN, Venice), sans jour manquant :
        # hors notation avec le motif déclaré, et la source doit figurer dans les sources de la saisie.
        source = "https://example.org/burns-avant-mai"
        for donnee in n.pilote.DONNEES_DECLARABLES:
            resultats, retenus, saisie, fiches, reglages = donnees()
            regle = dict(retenus["uniswap"], donnees_incompletes={"donnee": donnee, "raison": "burns non comptés",
                                                                   "source": source})
            retenus["uniswap"] = resultats["projets"]["uniswap"]["retenu"]["regle"] = regle
            ancienne = saisie["projets"]["uniswap"]
            saisie["projets"]["uniswap"] = {"mecanisme": ancienne["mecanisme"], "hors_notation": RAISON,
                                            "sources": [{"label": {"fr": "Source", "en": "Source"}, "url": source}], "verifie_le": "2026-12-25"}
            note = n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))["notes"]["uniswap"]
            self.assertEqual((note["statut"], note["motif"], note["score"], note["fourchette"]),
                             ("hors_notation", donnee, None, None), donnee)
            self.assertIn(source, [s["url"] for s in note["sources"]])
            saisie["projets"]["uniswap"]["sources"] = []  # source absente du site : arrêt
            with self.assertRaisesRegex(n.ErreurNotes, "ajouter sa source", msg=donnee):
                n.construire(resultats, retenus, saisie, fiches, reglages)

    def test_donnee_declaree_apres_une_donnee_vraiment_manquante(self):
        # Ordre des motifs inchangé : revenus, montants reversés, circulation.
        resultats, retenus, saisie, fiches, reglages = donnees()
        regle = dict(retenus["uniswap"], donnees_incompletes={"donnee": "montants_reverses", "raison": "x",
                                                               "source": "https://example.org/a"})
        p = {"slug": "s", "defillama": {"s": {"Revenue": {"365j": {"jours_manquants": 2, "somme": 5}}}},
             "retenu": {"regle": regle}, "circulation_retenue": {}}
        self.assertEqual(n.donnee_manquante(p)[0], "revenus")
        p["defillama"]["s"]["Revenue"]["365j"]["jours_manquants"] = 0
        self.assertEqual(n.donnee_manquante(p)[0], "montants_reverses")
        p["retenu"]["regle"] = dict(regle, donnees_incompletes=dict(regle["donnees_incompletes"], donnee="revenus"))
        p["retenu"]["manque"] = "Holders Revenue incomplet sur 365 j"
        self.assertEqual(n.donnee_manquante(p)[0], "revenus")

    def test_erreur_de_saisie_jamais_masquee(self):
        def erreur(p, reglage):
            self.sans_slug(p, reglage)
            p["retenu"]["erreur"] = "exclusion à retirer du Holders Revenue non chiffrée sur 30 j"
        with self.assertRaises(n.ErreurNotes):
            self.hors_notation(erreur)

    def test_token_de_moins_d_un_an(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        p = resultats["projets"]["uniswap"]
        p["coingecko"].update(premier_jour="2026-04-01", circulation_premier_jour=p["coingecko"]["circulation_fin"] * 0.8)
        reglages["uniswap"]["lancement"] = {"date": "2026-03-31", "source": SOURCE}
        with self.assertRaises(n.ErreurNotes):  # réglage ajouté sans relancer le pilote
            n.construire(resultats, retenus, saisie, fiches, reglages)
        p["circulation_retenue"] = n.pilote.circulation_retenue(reglages["uniswap"], p["coingecko"], resultats["date_fin"])
        p["score_E21"] = n.pilote.score(p["taux_retenu_365j"], p["circulation_retenue"]["facteur_dilution"])
        note = n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))["notes"]["uniswap"]
        jours = (n.date.fromisoformat(resultats["date_fin"]) - n.date(2026, 4, 1)).days + 1  # 256 si fin au 12/12
        self.assertEqual(note["jeunesse"], {"lancement": "2026-03-31", "depuis": "2026-04-01", "jours": jours})
        self.assertEqual((note["statut"], note["circulation"]["date_debut"]), ("en_verification", "2026-04-01"))
        self.assertAlmostEqual(note["facteur_dilution"], 0.8)
        self.assertIn(SOURCE, [s["url"] for s in note["sources"]])

    def test_debut_de_circulation_choisi(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        p = resultats["projets"]["uniswap"]
        raison = {"fr": "Premier chiffre fiable.", "en": "First reliable figure."}
        reglages["uniswap"]["debut_circulation"] = {"date": "2026-04-02", "source": SOURCE, "raison": raison}
        p["coingecko"]["circulation_jour"] = {"date": "2026-04-02", "valeur": p["coingecko"]["circulation_fin"] * 0.9}
        p["coingecko"]["evenements"].append({"date": "2026-04-02", "jours": 1, "avant": 1.0, "apres": 2.0})  # sans effet
        p["circulation_retenue"] = n.pilote.circulation_retenue(reglages["uniswap"], p["coingecko"], resultats["date_fin"])
        p["score_E21"] = n.pilote.score(p["taux_retenu_365j"], p["circulation_retenue"]["facteur_dilution"])
        note = n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))["notes"]["uniswap"]
        self.assertEqual(note["circulation"]["debut_choisi"], {"date": "2026-04-02", "raison": raison, "source": SOURCE})
        self.assertEqual(note["circulation"]["date_debut"], "2026-04-02")
        self.assertAlmostEqual(note["facteur_dilution"], 0.9)
        self.assertIn(SOURCE, [s["url"] for s in note["sources"]])
        # un saut après la date choisie doit toujours être déclaré
        p["coingecko"]["evenements"].append({"date": "2026-04-03", "jours": 1, "avant": 1.0, "apres": 2.0})
        with self.assertRaises(n.ErreurNotes):
            n.construire(resultats, retenus, saisie, fiches, reglages)
        # fichier : date différente du début de la circulation, ou raison absente → refusé
        bon = n.generer()
        bon["notes"]["uniswap"] = note
        n.valider(bon)
        for modifier in (lambda d: d.update(date="2026-04-03"), lambda d: d.update(raison=None),
                         lambda d: d.update(source="javascript:x"), lambda d: d.update(x=1)):
            essai = copy.deepcopy(bon)
            modifier(essai["notes"]["uniswap"]["circulation"]["debut_choisi"])
            with self.assertRaises(n.ErreurNotes):
                n.valider(essai)

    def test_programme_commence_pendant_la_periode(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        retenus["uniswap"]["debut_programme"] = {"date": "2026-05-10", "source": SOURCE}
        p = resultats["projets"]["uniswap"]
        p["retenu"]["regle"] = retenus["uniswap"]
        p["retenu"]["debut_programme"] = "2026-05-10"
        note = n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))["notes"]["uniswap"]
        self.assertEqual(note["debut_programme"], "2026-05-10")
        self.assertIn(SOURCE, [s["url"] for s in note["sources"]])

    def test_format_des_nouveaux_champs(self):
        bon = n.generer()
        objet = copy.deepcopy(bon)
        objet["notes"]["extended"] = self.hors_notation(self.sans_slug)
        n.valider(objet)
        for modifier in (lambda o: o["notes"]["extended"].update(score=50),
                         lambda o: o["notes"]["extended"].update(motif_detail=None),
                         lambda o: o["notes"]["extended"].update(taux={"365j": 1, "90j": 1, "30j": 1}),
                         lambda o: o["notes"]["extended"].update(motif="autre"),
                         lambda o: o["notes"]["uniswap"].update(motif="sauts"),
                         lambda o: o["notes"]["uniswap"].update(motif_detail=RAISON),
                         lambda o: o["notes"]["uniswap"].update(champ="x"),
                         lambda o: o["notes"]["pump-fun"].update(motif=None),
                         lambda o: o["notes"]["uniswap"].update(debut_programme="2020-01-01"),
                         lambda o: o["notes"]["uniswap"].update(jeunesse={"lancement": "2026-03-31", "depuis": "2026-04-01",
                                                                          "jours": 256})):  # depuis ≠ début de la circulation
            essai = copy.deepcopy(objet)
            modifier(essai)
            with self.assertRaises(n.ErreurNotes):
                n.valider(essai)


class TestGarde(unittest.TestCase):
    """Qui peut retirer les rachats gardés : recopié tel quel, format contrôlé à la saisie et dans le fichier."""

    def construire(self, garde, ident="uniswap"):
        resultats, retenus, saisie, fiches, reglages = donnees()
        saisie["projets"][ident]["garde"] = garde
        return n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))["notes"][ident]

    def test_absent_par_defaut(self):
        # Garde seulement pour les projets à rachats gardés (montant gardé sur 365 j) ; absente ailleurs.
        # Tree News : TREE achetés par un compte de l'équipe, hors du Holders Revenue de DefiLlama.
        # Sky, VVS Finance, Quickswap : une partie des rachats est gardée, sans montant mesuré sur 365 jours.
        notes = n.generer()["notes"]
        self.assertEqual([i for i, note in notes.items() if note["garde"] and not note["garde_usd"]], ["sky", "tree-news", "vvs-finance", "quickswap"])
        self.assertIsNotNone(notes["chainlink"]["garde"])

    def test_recopie_tel_quel(self):
        self.assertEqual(self.construire(copy.deepcopy(GARDE))["garde"], GARDE)
        sans = copy.deepcopy(GARDE)
        sans[0]["contournement"] = None
        self.assertIsNone(self.construire(sans)["garde"][0]["contournement"])

    def test_projet_hors_notation(self):
        resultats, retenus, saisie, fiches, reglages = donnees()
        mecanisme = saisie["projets"]["uniswap"]["mecanisme"]
        note = TestStatutsEtRegles().hors_notation(
            TestStatutsEtRegles().sans_slug,
            {"mecanisme": mecanisme, "hors_notation": RAISON, "garde": copy.deepcopy(GARDE),
             "sources": [], "verifie_le": "2026-12-16"})
        self.assertEqual(note["garde"], GARDE)

    def test_obligatoire_hors_notation_si_rachats_gardes(self):
        statuts = TestStatutsEtRegles()

        def gardes(p, reglage):
            statuts.sans_slug(p, reglage)
            p["retenu"]["periodes_365j"] = [{"debut": "2026-03-01", "fin": "2026-04-01"}]
        resultats, retenus, saisie, fiches, reglages = donnees()
        base = {"mecanisme": saisie["projets"]["uniswap"]["mecanisme"], "hors_notation": RAISON,
                "sources": [], "verifie_le": "2026-12-16"}
        with self.assertRaises(n.ErreurNotes):
            statuts.hors_notation(gardes, dict(base))
        self.assertEqual(statuts.hors_notation(gardes, {**base, "garde": copy.deepcopy(GARDE)})["garde"], GARDE)

    def test_saisie_refusee(self):
        def changer(**champs):
            g = copy.deepcopy(GARDE)
            g[0].update(champs)
            return g
        sans_delai = copy.deepcopy(GARDE)
        del sans_delai[0]["delai"]
        for garde in ([], {"adresse": "x"}, sans_delai, changer(champ="x"),
                      changer(verrou="verrouille"), changer(sources=[]), changer(lien="http://etherscan.io"),
                      changer(adresse="0x 12"), changer(chaine=""), changer(delai={"fr": "2 jours"}),
                      changer(contournement="aucun"), changer(verifie_le="2026-13-01")):
            with self.assertRaises(n.ErreurNotes, msg=garde):
                self.construire(garde)

    def test_fichier_refuse(self):
        bon = n.generer()
        bon["notes"]["uniswap"]["garde"] = copy.deepcopy(GARDE)
        n.valider(bon)
        for modifier in (lambda g: g.clear(), lambda g: g[0].update(verrou="x"),
                         lambda g: g[0].update(lien="javascript:alert(1)"), lambda g: g[0].pop("sources"),
                         lambda g: g[0].update(qui_peut_retirer=None), lambda g: g[0].update(adresse="<b>")):
            essai = copy.deepcopy(bon)
            modifier(essai["notes"]["uniswap"]["garde"])
            with self.assertRaises(n.ErreurNotes):
                n.valider(essai)


class TestRachatsGardes(unittest.TestCase):
    """Statut « rachats_gardes » : rien de compté sur 365 jours et des rachats gardés pendant la période."""

    MONTANT = 58_000_000.0

    def construire(self, part_retenue=0.0, garde=True, montant=MONTANT):
        """Uniswap modifié : une partie du Holders Revenue (part_retenue) est comptée, le reste gardé."""
        resultats, retenus, saisie, fiches, reglages = donnees()
        p = resultats["projets"]["uniswap"]
        for d in n.DUREES:
            p["retenu"][f"retenu_{d}"] *= part_retenue
            p[f"taux_retenu_{d}"] *= part_retenue
        p["score_E21"] = n.pilote.score(p["taux_retenu_365j"], p["circulation_retenue"]["facteur_dilution"])
        p["retenu"]["periodes_365j"] = [] if montant is None else [
            {"indice": 0, "du": "2025-12-17", "au": "2026-12-15", "montant": montant, "raison": "gardés"}]
        if garde:
            saisie["projets"]["uniswap"]["garde"] = copy.deepcopy(GARDE)
        return n.valider(n.construire(resultats, retenus, saisie, fiches, reglages))["notes"]["uniswap"]

    def test_statut_sans_note(self):
        note = self.construire()
        self.assertEqual((note["statut"], note["motif"], note["score"], note["fourchette"]),
                         ("rachats_gardes", None, None, None))
        self.assertEqual((note["retenu_usd"]["365j"], note["garde_usd"], note["garde"]), (0, self.MONTANT, GARDE))
        self.assertEqual(list(note), list(n.CLES_NOTE))

    def test_garde_obligatoire(self):
        with self.assertRaises(n.ErreurNotes):
            self.construire(garde=False)

    def test_partiellement_garde_reste_note(self):
        note = self.construire(part_retenue=0.5)
        self.assertEqual(note["statut"], "en_verification")
        self.assertGreater(note["score"], 0)
        self.assertEqual(note["garde_usd"], self.MONTANT)

    def test_zero_sans_rachats_gardes_reste_note(self):
        note = self.construire(garde=False, montant=None)
        self.assertEqual((note["statut"], note["score"], note["garde_usd"]), ("en_verification", 0, None))
        note = self.construire(montant=0.0)  # période gardée sans aucun rachat : rien à afficher
        self.assertEqual((note["statut"], note["score"]), ("en_verification", 0))

    def test_fichier_refuse(self):
        bon = n.generer()
        bon["notes"]["uniswap"] = self.construire()
        n.valider(bon)
        for modifier in (lambda o: o.update(score=0), lambda o: o.update(statut="en_verification"),
                         lambda o: o.update(garde=None), lambda o: o.update(garde_usd=0),
                         lambda o: o.update(garde_usd=-1), lambda o: o.update(motif="sauts"),
                         lambda o: o["retenu_usd"].update({"365j": 10})):
            essai = copy.deepcopy(bon)
            modifier(essai["notes"]["uniswap"])
            with self.assertRaises(n.ErreurNotes):
                n.valider(essai)
        essai = copy.deepcopy(bon)  # un projet noté à 0 avec des rachats gardés doit prendre le statut
        essai["notes"]["uniswap"].update(statut="en_verification", score=0)
        with self.assertRaises(n.ErreurNotes):
            n.valider(essai)


if __name__ == "__main__":
    unittest.main()
