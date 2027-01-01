import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import build  # noqa: E402

REGLAGES = {"cvx": {"slug": "convex", "parts": [{"libelle": "CRV", "part": 10, "sur": 14.5}], "secours": 0.8}}
# Totaux de DefiLlama pour 60 jours complets : 7 jours tout en CRV, 23 moitié CRV moitié primes, 30 de primes.
R7, R30, RP = 7 * 145, 7 * 145 + 23 * 290, 30 * 100


def ligne(**changements):
    return dict({"n": "Convex", "sl": "convex", "id": "cvx", "r30": R30, "r7": R7, "rp": RP}, **changements)


def detail(jour_en_cours=False):
    minuit = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    jours = [[int((minuit - timedelta(days=age + 1)).timestamp()),
              {"CRV": 145} if age < 7 else {"CRV": 145, "P": 145} if age < 30 else {"P": 100}] for age in range(60)]
    jours += [[int((minuit - timedelta(days=age + 1)).timestamp()), {"CRV": 9}] for age in range(60, 70)]
    if jour_en_cours:
        jours.insert(0, [int(minuit.timestamp()), {"CRV": 500, "P": 3000}])
    return jours[::-1]


class TestAutresTokens(unittest.TestCase):
    def corriger(self, reponse, r):
        with patch("build.get", side_effect=[reponse]) as get, redirect_stdout(io.StringIO()) as sortie:
            build.retirer_autres_tokens([r], REGLAGES)
        return get, sortie.getvalue()

    def test_part_retiree_sur_chaque_periode(self):
        """Avec ou sans le jour en cours dans le détail : la fenêtre des totaux de DefiLlama est retrouvée."""
        for en_cours in (False, True):
            r = ligne()
            _, sortie = self.corriger(detail(en_cours), r)
            self.assertEqual(sortie, "")
            self.assertAlmostEqual(r["r7"], R7 - 7 * 100)
            self.assertAlmostEqual(r["r30"], R30 - 30 * 100)
            self.assertAlmostEqual(r["rp"], RP)

    def test_autres_tokens_inchanges_sans_requete(self):
        for r in (ligne(id="autre"), ligne(sl="autre-protocole")):
            avant = dict(r)
            get, _ = self.corriger(detail(), r)
            self.assertEqual(r, avant)
            get.assert_not_called()

    def test_detail_inutilisable_part_moyenne(self):
        renomme = [[ts, {("CRV2" if k == "CRV" and rang >= 10 else k): v for k, v in m.items()}]
                   for rang, (ts, m) in enumerate(detail())]  # ancien nom encore présent dans l'historique
        for reponse in (OSError("panne"), [], {"erreur": 1}, renomme, detail()[-10:], detail()[:-4],
                        [j for rang, j in enumerate(detail()) if rang != 50]):
            r = ligne()
            _, sortie = self.corriger(reponse, r)
            for cle, total in (("r30", R30), ("r7", R7), ("rp", RP)):
                self.assertAlmostEqual(r[cle], total * 0.8)
            self.assertIn("::warning::", sortie)

    def test_primes_communes(self):
        """Une prime retrouvée chez l'autre projet (à 1 $ et 2 jours près) est isolée ; les autres restent, une seule fois."""
        jour = lambda n: datetime(2026, 12, n).date()
        communes = {"libelle": "P", "autre_libelle": "Q", "jour_propre": 2}
        jours = [(jour(2), {"P": 100, "F": 5}), (jour(7), {"P": 70}), (jour(9), {"P": 70}), (jour(14), {"P": 60}), (jour(18), {"F": 5})]
        autres = [(jour(8), {"Q": 70.6}), (jour(17), {"Q": 60}), (jour(20), {"Z": 1})]
        r = dict(build.separer_primes(jours, autres, communes))
        self.assertEqual(r[jour(7)], {build.PRIMES_RETIREES: 70})
        self.assertEqual([r[jour(n)] for n in (2, 9, 14, 18)], [{"P": 100, "F": 5}, {"P": 70}, {"P": 60}, {"F": 5}])

    def test_prime_trop_recente_pour_l_autre_projet(self):
        """Lundi 21/12 : pas encore chez l'autre projet, déplacée quand même ; mercredi 23 : prime du token, gardée."""
        jour = lambda n: datetime(2026, 12, n).date()
        communes = {"libelle": "P", "autre_libelle": "Q", "jour_propre": 2}
        for dernier, deplacee in ((21, True), (23, True), (24, False)):
            jours = [(jour(21), {"P": 50}), (jour(16), {"P": 40}), (jour(dernier), {"P": 30} if dernier == 23 else {"P": 50} if dernier == 21 else {})]
            r = build.separer_primes(jours, [], communes)
            self.assertEqual(r[0][1], {build.PRIMES_RETIREES: 50} if deplacee else {"P": 50})
            self.assertEqual(r[1][1], {"P": 40})
            if dernier == 23:
                self.assertEqual(r[2][1], {"P": 30})

    def test_primes_communes_retirees_du_total(self):
        minuit = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        ts = lambda age: int((minuit - timedelta(days=age)).timestamp())
        curve = [[ts(a), {"P": 100, "F": 10} if a in (3, 40) else {"P": 50, "F": 10} if a == 5 else {"F": 10}] for a in range(70, 0, -1)]
        convex = [[ts(a), {"Q": 100} if a in (2, 39) else {"C": 1}] for a in range(70, 0, -1)]
        reglage = {"crv": {"slug": "curve", "communes": {"libelle": "P", "autre_slug": "convex", "autre_libelle": "Q", "jour_propre": 2},
                           "parts": [{"libelle": build.PRIMES_RETIREES, "part": 1, "sur": 1}], "secours": 0.5}}
        for reponses, attendu in (([curve, convex], (350, 120, 300)), ([curve, OSError("panne")], (225, 110, 200))):
            r = ligne(id="crv", sl="curve", r30=450, r7=220, rp=400)
            with patch("build.get", side_effect=reponses), redirect_stdout(io.StringIO()):
                build.retirer_autres_tokens([r], reglage)
            for cle, valeur in zip(("r30", "r7", "rp"), attendu):
                self.assertAlmostEqual(r[cle], valeur)

    def test_periode_sans_versement(self):
        jours = [(datetime(2026, 1, 1).date(), {"CRV": 0})]
        totaux = {"r30": 0, "r7": 0, "rp": 0}
        self.assertEqual(build.fractions_gardees(jours, REGLAGES["cvx"]["parts"], totaux), {"r30": 1, "r7": 1, "rp": 1})

    def test_reglages_du_depot(self):
        lire = build.lire
        with patch("build.lire", side_effect=lambda chemin: lire(RACINE / chemin)):
            convex = build.parts_autres_tokens()["convex-finance"]
        self.assertEqual((convex["slug"], [p["libelle"] for p in convex["parts"]]), ("convex-finance", ["CRV Revenue"]))
        self.assertTrue(0.5 < convex["secours"] < 1)
        with patch("build.lire", side_effect=lambda chemin: lire(RACINE / chemin)):
            curve = build.parts_autres_tokens()["curve-dao-token"]
        self.assertEqual(curve["slug"], "curve-finance")
        self.assertTrue(0.5 < curve["secours"] < 1)

    def test_reglages_illisibles_ne_bloquent_pas_le_site(self):
        protocole = {"defillamaId": "1", "name": "Convex", "slug": "convex", "category": "Yield", "total30d": 50000,
                     "total7d": 9000, "total60dto30d": 40000}
        reponses = {build.OVERVIEW: {"protocols": [protocole]},
                    build.PROTOCOLS: {"parentProtocols": [], "protocols": [{"defillamaId": "1", "geckoId": "cvx"}]},
                    build.MARKETS + "cvx": [{"id": "cvx", "symbol": "cvx", "current_price": 1, "market_cap": 5}]}
        with tempfile.TemporaryDirectory() as dossier:
            sortie = Path(dossier) / "data.json"
            ouvrir = open
            with patch("build.get", side_effect=lambda url, tries=4: reponses[url]), patch("build.time.sleep"), \
                    patch("build.parts_autres_tokens", side_effect=KeyError("x")), \
                    patch("builtins.open", side_effect=lambda f, *a, **k: ouvrir(sortie if f == "data.json" else f, *a, **k)), \
                    redirect_stdout(io.StringIO()) as texte:
                build.main()
            items = json.loads(sortie.read_text(encoding="utf-8"))["items"]
        self.assertEqual((len(items), len(items[0]), items[0][12:15]), (1, 17, [50000, 9000, 40000]))
        self.assertIn("::warning::", texte.getvalue())


class TestBurnsLus(unittest.TestCase):
    REGLAGE = {"rpc": "u", "contrat": "0xc", "decimales": 2, "secondes_par_bloc": 10, "tranche": 10_000, "emetteurs": ["0xAB"]}

    def noeud(self, secondes=10):
        dernier, jour = 1_000_000, 8640
        burns = {dernier - 2 * jour: 100, dernier - 20 * jour: 1000, dernier - 45 * jour: 10_000, dernier - 61 * jour: 100_000}

        def rpc(url, methode, params):
            if methode == "eth_blockNumber":
                return hex(dernier)
            if methode == "eth_getBlockByNumber":
                return {"timestamp": hex(int(params[0], 16) * secondes)}
            filtre = params[0]
            self.assertEqual(filtre["topics"], [build.TRANSFERT, ["0x" + "ab".zfill(64)], "0x" + "0" * 64])
            a, b = int(filtre["fromBlock"], 16), int(filtre["toBlock"], 16)
            self.assertLess(b - a, 10_000)
            return [{"blockNumber": hex(n), "data": hex(v)} for n, v in burns.items() if a <= n <= b]
        return rpc

    def test_periodes(self):
        with patch("build.rpc", side_effect=self.noeud()):
            self.assertEqual(build.lire_burns(self.REGLAGE), {"r30": 11, "r7": 1, "rp": 100})
        with patch("build.rpc", side_effect=self.noeud(secondes=5)), self.assertRaises(ValueError):  # moins de 60 jours lus
            build.lire_burns(self.REGLAGE)

    def test_duree_limitee(self):
        with patch("build.rpc", side_effect=self.noeud()), patch("build.DUREE_MAX_BURNS", -1), self.assertRaises(ValueError):
            build.lire_burns(self.REGLAGE)

    def test_rpc_reprises(self):
        rep = lambda objet: io.BytesIO(json.dumps(objet).encode())
        with patch("build.time.sleep"):
            with patch("build.urllib.request.urlopen", side_effect=[OSError("coupure"), rep({"result": "0x"}), rep({"result": "0x5"})]):
                self.assertEqual(build.rpc("http://u", "m", []), "0x5")
            for reponse in ({"result": None}, [], {"error": "x"}):
                with patch("build.urllib.request.urlopen", side_effect=lambda *a, **k: rep(reponse)), self.assertRaises(ValueError):
                    build.rpc("http://u", "m", [])

    def test_remplacement_et_pannes(self):
        ligne_plsx = lambda: {"plsx": {"n": "PulseX", "r30": 78, "r7": 18, "rp": 62}}
        marche, publie = {"plsx": {"current_price": 0.5}}, {"items": [["PulseX", *[0] * 3, "plsx", *[0] * 7, 3, 2, 1]]}
        montants = lambda d: tuple(d["plsx"][k] for k in ("r30", "r7", "rp"))
        with patch.object(build, "BURNS_LUS", {"plsx": self.REGLAGE}), redirect_stdout(io.StringIO()) as sortie:
            with patch("build.lire_burns", return_value={"r30": 10, "r7": 0, "rp": 4}):
                build.remplacer_par_montants_lus(d := ligne_plsx(), marche)
                self.assertEqual(montants(d), (5, 0, 2))
                build.remplacer_par_montants_lus(d := ligne_plsx(), {})  # sans prix : le token ne sera pas publié
                self.assertEqual(montants(d), (78, 18, 62))
            self.assertEqual(sortie.getvalue(), "")
            with patch("build.lire_burns", side_effect=ValueError("panne")):
                with patch("build.lire", return_value=publie):
                    build.remplacer_par_montants_lus(d := ligne_plsx(), marche)
                    self.assertEqual(montants(d), (3, 2, 1))
                with patch("build.lire", side_effect=OSError("absent")):
                    build.remplacer_par_montants_lus(d := ligne_plsx(), marche)
                    self.assertEqual(montants(d), (78, 18, 62))
            self.assertIn("::warning::", sortie.getvalue())


class TestRachatsLus(unittest.TestCase):
    """100 tokens achetés par jour ; tout le stock part une fois, 10 jours avant la lecture (burn et versement du mois)."""
    DERNIER, JOUR = 1_000_005, 7200
    REGLAGE = {"groupe": "parent#x", "slug": "x", "rpc": "u", "contrat": "0xc", "adresse": "0xAB", "decimales": 2, "secondes_par_bloc": 12,
               "premier_bloc": 1_000_000 - 20 * 7200}

    def lecture(self, jours_llama=(), prix=2, secours=3, depuis=20):
        maintenant = datetime.now(timezone.utc)
        sortie = self.DERNIER - 5 - 10 * self.JOUR + 1234

        def rpc(url, methode, params, essais=4):
            if methode == "eth_blockNumber":
                return hex(self.DERNIER)
            self.assertEqual(params[0], {"to": "0xc", "data": "0x70a08231" + "ab".zfill(64)})
            bloc = int(params[1], 16)
            depart = self.REGLAGE["premier_bloc"] if bloc < sortie else sortie
            return hex((bloc - depart) * 10_000 // self.JOUR)

        def get(url, tries=4):
            instant = lambda age: maintenant - timedelta(days=age)
            if "llama" in url:
                return {"totalDataChart": [[int(instant(age).timestamp()), d] for age, d in jours_llama]}
            return {"prices": [[instant(age).timestamp() * 1000, age if prix == "age" else prix] for age in range(61)] if prix else []}
        reglage = {**self.REGLAGE, "depuis": (maintenant - timedelta(days=depuis)).strftime("%Y-%m-%d")}
        with patch("build.rpc", side_effect=rpc), patch("build.get", side_effect=get):
            return build.lire_rachats("x", reglage, secours)

    def test_sortie_du_mois_pas_comptee(self):
        lu = self.lecture()
        self.assertAlmostEqual(lu["r30"], 20 * 100 * 2, delta=1)
        self.assertAlmostEqual(lu["r7"], 7 * 100 * 2, delta=1)
        self.assertEqual(lu["rp"], 0)

    def test_defillama_seulement_avant_le_changement(self):
        # 40 et 25 jours : avant le changement ; 15 jours : DefiLlama s'est corrigé, déjà lu on-chain
        lu = self.lecture(jours_llama=[(40, 1000), (25, 500), (15, 9999)])
        self.assertAlmostEqual(lu["r30"], 4500, delta=1)
        self.assertEqual(lu["rp"], 1000)

    def test_soixante_jours_et_prix_de_chaque_jour(self):
        """Prix du jour = son âge : 30 jours récents = 100 × (0,5 + … + 29,5), 30 d'avant = 100 × (30,5 + … + 59,5)."""
        for depuis in (58, 90):
            with self.subTest(depuis), patch.dict(self.REGLAGE, {"premier_bloc": 1_000_000 - depuis * self.JOUR}):
                # DefiLlama : 1 $ il y a 59 jours, seulement utile quand le changement date de 58 jours
                lu = self.lecture(jours_llama=[(59.5, 1)], prix="age", depuis=depuis)
                self.assertAlmostEqual(lu["r30"], 100 * 450, delta=1600)  # au plus un demi-jour d'écart sur le prix
                self.assertAlmostEqual(lu["rp"], 100 * (1350 if depuis == 90 else 1350 - 58.5 - 59.5), delta=1600)
        # jour entier de DefiLlama : compté à midi, donc il y a 30,2 jours à minuit = 29,7 jours
        self.assertAlmostEqual(self.lecture(jours_llama=[(30.2, 700)])["r30"], 4700, delta=1)
        self.assertAlmostEqual(self.lecture(jours_llama=[(58.4, 700)], depuis=40)["rp"], 700, delta=1)

    def test_date_du_changement(self):
        reglage = build.RACHATS_LUS["spark-2"]
        preuve = json.loads((RACINE / "recherche" / "rachats_spark.json").read_text(encoding="utf-8"))
        self.assertEqual(preuve["du"][:10], reglage["depuis"])

    def test_prix_actuel_si_le_jour_manque(self):
        self.assertAlmostEqual(self.lecture(prix=None)["r30"], 20 * 100 * 3, delta=1)

    def test_duree_limitee(self):
        with patch("build.DUREE_MAX_BURNS", -1), self.assertRaises(ValueError):
            self.lecture()

    def test_panne_garde_le_montant_publie(self):
        marche, publie = {"x": {"current_price": 1}}, {"items": [["X", *[0] * 3, "x", *[0] * 7, 30, 20, 10]]}
        lignes = {"x": {"n": "X", "r30": 0, "r7": 0, "rp": 5}}
        with patch.object(build, "BURNS_LUS", {}), patch.object(build, "RACHATS_LUS", {"x": self.REGLAGE}), redirect_stdout(io.StringIO()) as sortie, \
                patch("build.lire_rachats", side_effect=ValueError("panne")), patch("build.lire", return_value=publie):
            build.remplacer_par_montants_lus(lignes, marche)
        self.assertEqual((lignes["x"]["r30"], lignes["x"]["r7"], lignes["x"]["rp"]), (30, 20, 10))
        self.assertIn("::warning::", sortie.getvalue())

    def test_reste_sur_le_site_a_zero_chez_defillama(self):
        """Spark : 0 $ chez DefiLlama, mais des rachats lus on-chain. Sous le seuil, il sort comme les autres."""
        spark = {"defillamaId": "1", "parentProtocol": "parent#spark", "name": "SparkLend", "slug": "sparklend", "category": "Lending",
                 "total30d": 0, "methodology": {"HoldersRevenue": "SPK bought back"}}
        autre = {**spark, "defillamaId": "2", "category": "Autre", "methodology": {}}
        prix = {"id": "spark-2", "symbol": "spk", "current_price": 0.01, "market_cap": 1, "total_supply": 1}

        def get(url, tries=4):
            if url == build.OVERVIEW:
                return {"protocols": [autre, spark]}
            return {"parentProtocols": [{"id": "parent#spark", "name": "Spark", "gecko_id": "spark-2"}], "protocols": []} if url == build.PROTOCOLS else [prix]
        for montant, attendu in ((1_000_000, [("Spark", "Lending", 1_000_000)]), (10_000, [])):
            with tempfile.TemporaryDirectory() as dossier, patch("build.get", side_effect=get), patch("build.parts_autres_tokens", return_value={}), \
                    patch("build.lire_rachats", return_value={"r30": montant, "r7": 1, "rp": 1}), patch("build.time.sleep"), redirect_stdout(io.StringIO()):
                ancien = os.getcwd()
                os.chdir(dossier)
                try:
                    build.main()
                    items = json.loads(Path("data.json").read_text(encoding="utf-8"))["items"]
                finally:
                    os.chdir(ancien)
            self.assertEqual([(i[0], i[3], i[12]) for i in items], attendu)

    def test_tous_les_tokens_recus_sont_achetes(self):
        """recherche/rachats_spark.json : hors un envoi de 1 000 SPK, tout vient du contrat de CoW Protocol."""
        preuve = json.loads((RACINE / "recherche" / "rachats_spark.json").read_text(encoding="utf-8"))
        reglage = build.RACHATS_LUS["spark-2"]
        self.assertEqual((preuve["blocs"][0], preuve["multisig"]), (reglage["premier_bloc"], reglage["adresse"]))
        achats = [e for e in preuve["expediteurs"].values() if e["nom"]]
        self.assertEqual(round(sum(e["spk"] for e in achats) / 1e6, 1), 72.9)
        self.assertLess(sum(e["spk"] for e in preuve["expediteurs"].values() if not e["nom"]), 1001)

    def test_la_page_annonce_la_lecture_on_chain(self):
        page = (RACINE / "index.html").read_text(encoding="utf-8")
        ensemble = lambda nom: set(json.loads(re.search(rf"const {nom} = new Set\((\[.*?\])\)", page)[1]))
        self.assertEqual(ensemble("READ_ONCHAIN"), {*build.BURNS_LUS, *build.RACHATS_LUS, *build.LECTURES_DU_JOUR})
        mesures = json.loads((RACINE / "recherche" / "montants_mesures.json").read_text(encoding="utf-8"))["projets"]
        self.assertEqual(ensemble("MEASURED"), set(mesures))
        ancien = os.getcwd()
        os.chdir(RACINE)
        try:
            autres = set(build.parts_autres_tokens())
        finally:
            os.chdir(ancien)
        attendus = {"pancakeswap-token", "raydium", "gmx", "ekubo-protocol", "nxm", "ramses"} | set(build.LIBELLES_RETIRES) | autres
        self.assertEqual(ensemble("CORRECTED"), attendus)
        connus = {f["gecko_id"] for f in json.loads((RACINE / "fiches.json").read_text(encoding="utf-8"))["fiches"]}
        self.assertLessEqual(ensemble("READ_ONCHAIN") | ensemble("MEASURED") | ensemble("CORRECTED"), connus)


class TestLecturesDuJour(unittest.TestCase):
    """Versements lus une fois par jour, produits et blockchains retirés, montants mesurés à part."""

    def lancer(self, garde, lecture, limite=420):
        lignes = {"x": {"n": "X", "r30": 100, "r7": 20, "rp": 90}}
        with tempfile.TemporaryDirectory() as dossier, patch.object(build, "LECTURES_DU_JOUR", {"x": lecture}), \
                patch.object(build, "DUREE_MAX_LECTURES", limite), redirect_stdout(io.StringIO()) as texte:
            ancien = os.getcwd()
            os.chdir(dossier)
            try:
                if garde:
                    Path("onchain.json").write_text(json.dumps({"tokens": {"t": 1}, "montants": {"x": garde}}), encoding="utf-8")
                build.lire_une_fois_par_jour(lignes)
                ecrit = json.loads(Path("onchain.json").read_text(encoding="utf-8")) if Path("onchain.json").exists() else None
            finally:
                os.chdir(ancien)
        return [lignes["x"][c] for c in ("r30", "r7", "rp")], ecrit, texte.getvalue()

    def il_y_a(self, heures):
        return (datetime.now(timezone.utc) - timedelta(hours=heures)).isoformat(timespec="seconds")

    def test_une_lecture_par_jour(self):
        lecture = Mock(return_value={"r30": 30, "r7": 7, "rp": 60})
        montants, ecrit, _ = self.lancer(None, lecture)
        self.assertEqual((montants, ecrit["montants"]["x"]["r30"]), ([30, 7, 60], 30))
        montants, ecrit, _ = self.lancer({"r30": 1, "r7": 1, "rp": 1, "lu_le": self.il_y_a(5)}, lecture)
        self.assertEqual((montants, lecture.call_count), ([1, 1, 1], 1))  # lecture récente : pas de requête
        montants, ecrit, _ = self.lancer({"r30": 1, "r7": 1, "rp": 1, "lu_le": self.il_y_a(21)}, lecture)
        self.assertEqual((montants, ecrit["tokens"]), ([30, 7, 60], {"t": 1}))

    def test_panne(self):
        panne, garde = Mock(side_effect=ValueError("panne")), {"r30": 3, "r7": 2, "rp": 1, "lu_le": self.il_y_a(90)}
        montants, ecrit, texte = self.lancer(garde, panne)
        self.assertEqual((montants, {c: ecrit["montants"]["x"][c] for c in garde}), ([3, 2, 1], garde))
        self.assertIn("dernière lecture on-chain", texte)  # plus de 3 jours
        self.assertIn("::warning::", texte)
        self.assertEqual(self.lancer(None, panne)[0], [100, 20, 90])  # jamais lu : DefiLlama
        incoherent = Mock(return_value={"r30": 1, "r7": 50, "rp": 1})
        self.assertEqual(self.lancer(garde, incoherent)[0], [3, 2, 1])

    def test_une_panne_ne_bloque_pas_les_autres(self):
        """Le token en panne repasse en dernier au passage suivant, même si sa dernière lecture est la plus vieille."""
        vieux, recent = self.il_y_a(90), self.il_y_a(1)
        montants = {"a": {"r30": 1, "r7": 1, "rp": 1, "lu_le": vieux, "essai_le": recent}, "b": {"r30": 1, "r7": 1, "rp": 1, "lu_le": self.il_y_a(30), "essai_le": self.il_y_a(30)}}
        ordre = []
        lectures = {i: (lambda i=i: ordre.append(i) or {"r30": 9, "r7": 1, "rp": 1}) for i in "ab"}
        with patch.object(build, "LECTURES_DU_JOUR", lectures), patch("build.lire", return_value={"montants": montants}), patch("builtins.open"), \
                redirect_stdout(io.StringIO()):
            build.lire_une_fois_par_jour({i: {"n": i} for i in "ab"})
        self.assertEqual(ordre, ["b", "a"])

    def test_temps_limite_par_token(self):
        def muet():
            build.FIN_LECTURE[0] = -1  # comme si le temps du token était passé
            return build.rpc("http://x", "eth_call", [])
        with patch("build.urllib.request.urlopen") as ouvrir:
            self.assertEqual(self.lancer(None, muet)[0], [100, 20, 90])
        ouvrir.assert_not_called()
        self.assertEqual(build.FIN_LECTURE, [float("inf")])

    def test_entree_abimee(self):
        lecture = Mock(return_value={"r30": 30, "r7": 7, "rp": 60})
        for abimee in ({"r30": 1}, {"r30": 1, "lu_le": "hier"}, "x", {"lu_le": self.il_y_a(1)}):
            self.assertEqual(self.lancer(abimee, lecture)[0], [30, 7, 60])

    def test_sun_un_lot_par_mois(self):
        """Le montant reste stable la veille et le lendemain d'un lot ; un vrai arrêt le fait baisser."""
        def montants(recus):
            with redirect_stdout(io.StringIO()) as texte:
                resultat = {c: round(v) for c, v in build.lots_mensuels(recus).items()}
            return resultat, "::warning::" in texte.getvalue()
        lots = lambda attente: [(attente + 31 * n + k / 10000, 5e5, 155, True) for n in range(4) for k in (0, 3)]  # deux envois par lot
        for attente in (0.1, 15, 30.9):
            self.assertEqual(montants(lots(attente)), ({"r30": 300, "r7": 70, "rp": 300}, False), attente)
        self.assertEqual(montants(lots(75)), ({"r30": 0, "r7": 0, "rp": 250}, True))
        self.assertEqual(montants([]), ({"r30": 0, "r7": 0, "rp": 0}, True))
        autre = (10, 2e6, 31, False)  # gros envoi d'une autre adresse : ne compte pas comme un lot, attend le lot suivant
        self.assertEqual(montants([*lots(20), autre])[0]["r30"], 300)
        self.assertEqual(montants([*lots(1), autre])[0]["r30"], 330)
        parasites = [(n * 4, 1, 0.01, qui) for n in range(30) for qui in (True, False)]
        self.assertEqual(montants([*lots(1), *parasites])[0]["r30"], 300)

    def test_livepeer_rounds_utiles(self):
        """Mêmes versements qu'en lisant chaque round, avec beaucoup moins de lectures."""
        rounds, compteurs, lectures = range(100, 196), {}, []
        for r in rounds:  # le compteur monte aux rounds 130 et 171 ; certains rounds ne sont pas mis à jour (0)
            compteurs[r] = [1, 0, 0, 10, 0 if r in (110, 111, 150) else 5 + 3 * (r >= 130) + 2 * (r >= 171)]
        lus = build.rounds_utiles(lambda r: lectures.append(r) or compteurs[r], rounds)
        hausses, avant = [], 0
        for r in sorted(lus):
            if lus[r][4] > avant > 0:
                hausses.append((r, lus[r][4] - avant))
            avant = lus[r][4] or avant
        self.assertEqual(hausses, [(130, 3), (171, 2)])
        self.assertLess(len(lectures), 40)
        lectures.clear()
        build.rounds_utiles(lambda r: lectures.append(r) or [1, 0, 0, 10, 0], rounds, partage=False)
        self.assertEqual(lectures, [100, 195])  # ne partage rien : deux lectures suffisent
        for r, _ in hausses:
            self.assertIn(r - 1, lus)  # compteur de récompenses du round d'avant, utilisé dans le calcul

    def test_plus_de_temps(self):
        lecture = Mock()
        self.assertEqual(self.lancer(None, lecture, limite=-1)[0], [100, 20, 90])
        lecture.assert_not_called()

    def test_repartir(self):
        """Un versement à cheval sur deux périodes est partagé au prorata des jours."""
        montants = build.repartir([(37, 30, 70), (30, 20, 100), (8, 6, 10)])
        self.assertEqual({c: round(v, 6) for c, v in montants.items()}, {"r30": 110, "r7": 5, "rp": 70})
        for _, bas, haut in build.FENETRES:
            self.assertIn(bas, build.AGES)
            self.assertIn(haut, build.AGES)

    def test_produits_et_blockchains_retires(self):
        """PancakeSwap : prédictions retirées ; Nexus : 0 $ mais toujours affiché ; Ramses : Elysium retiré."""
        jour = int(datetime(2026, 12, 31, tzinfo=timezone.utc).timestamp())
        def p(n, parent, nom, slug, montant):
            return {"defillamaId": n, "parentProtocol": parent, "name": nom, "slug": slug, "category": "Dexs", "total30d": montant, "total7d": 0, "total60dto30d": 0}
        produits = [p("1", "parent#pancakeswap", "Pancake AMM", "a", 1000000), p("2", "parent#pancakeswap", "Pancake Prediction", "b", 200000),
                    p("3", "parent#nexus-mutual", "Nexus Mutual Insurance", "c", 30000), p("4", "parent#ramses-exchange-hl", "Ramses CL V2", "ramses-cl-v2", 100000)]
        parents = [{"id": i, "name": i, "gecko_id": g} for i, g in (("parent#pancakeswap", "cake"), ("parent#nexus-mutual", "nxm"), ("parent#ramses-exchange-hl", "ram"))]
        detail = {"totalDataChartBreakdown": [[jour - 86400 * n, {"Elysium": {"x": 40000 * (n == 9)}, "Hyperliquid L1": {"x": 60000 * (n == 9)}}] for n in range(65, -1, -1)]}

        def get(url, tries=4):
            if url == build.RESUME.format("ramses-cl-v2"):
                return detail
            return {build.OVERVIEW: {"protocols": produits}, build.PROTOCOLS: {"parentProtocols": parents, "protocols": []}}.get(
                url, [{"id": g, "symbol": g, "current_price": 1, "market_cap": 1, "total_supply": 1} for g in ("cake", "nxm", "ram")])
        with tempfile.TemporaryDirectory() as dossier, patch("build.get", side_effect=get), patch("build.parts_autres_tokens", return_value={}), \
                patch("build.time.sleep"), redirect_stdout(io.StringIO()):
            ancien = os.getcwd()
            os.chdir(dossier)
            try:
                build.main()
                items = json.loads(Path("data.json").read_text(encoding="utf-8"))["items"]
            finally:
                os.chdir(ancien)
        self.assertEqual({i[4]: i[12] for i in items}, {"cake": 1000000, "ram": 60000, "nxm": 0})

    def test_montants_mesures(self):
        lignes = {"syrup": {"n": "Maple", "r30": 1, "r7": 1, "rp": 1}}
        ancien = os.getcwd()
        os.chdir(RACINE)
        try:
            with redirect_stdout(io.StringIO()):
                build.poser_montants_mesures(lignes)
        finally:
            os.chdir(ancien)
        self.assertEqual((lignes["syrup"]["r30"], lignes["syrup"]["rp"]), (132832, 146535))


if __name__ == "__main__":
    unittest.main()
