import unittest
from datetime import date

import a_relire as a

JOUR = date(2027, 1, 20)


def lecture(offre, circulant=None, lecteur="evm"):
    return {"id": "x", "lecteur": lecteur, "coingecko": {"circulating": None if circulant is None else str(circulant)},
            "totalSupply": {"valeur": str(int(offre * 10 ** 18))} if offre else {"erreur": "panne"}, "decimals": {"valeur": 18}}


def archives(offres, circulants=None):
    """Une archive par jour à partir du 01/01/2027."""
    circulants = circulants or [None] * len(offres)
    return [(f"2027-01-{i:02d}", {"x": lecture(o, c)}) for i, (o, c) in enumerate(zip(offres, circulants), 1)]


def fiche(relue="2026-12-31", **champs):
    return {"id": "x", "gecko_id": "x", "nom": "X", "verifie_le": relue, "resume": {"fr": "", "en": ""}, "alertes": [], "programme": [], **champs}


class Dates(unittest.TestCase):
    def test_formes(self):
        for texte, attendu in (("le 25/12/2026", date(2026, 12, 25)), ("27 déc. 2026", date(2026, 12, 27)),
                               ("1er mai 2027", date(2027, 5, 1)), ("fin nov. 2027", date(2027, 11, 30)),
                               ("en juin 2028", date(2028, 6, 30)), ("8 avril 2026", date(2026, 4, 8)),
                               ("12 août 2026", date(2026, 8, 12)), ("15 juil. 2026", date(2026, 7, 15)),
                               ("février 2028", date(2028, 2, 29)), ("1er trimestre 2027", date(2027, 3, 31)), ("mi-2028", date(2028, 6, 30)),
                               ("fin 2027", date(2027, 12, 31)), ("jusqu'en 2029", date(2029, 12, 31)), ("mi-octobre 2026", date(2026, 10, 15)),
                               ("jusqu'au 30/01/2027", date(2027, 1, 30))):
            with self.subTest(texte):
                self.assertEqual([d for d, _, _ in a.dates(texte)], [attendu])

    def test_pas_des_dates(self):
        for texte in ("depuis 2026", "Tokenomics réelles 2026", "31/02/2026", "45 mars 2026", "version 2.0", ""):
            with self.subTest(texte):
                self.assertEqual(a.dates(texte), [])

    def test_fin_de_periode(self):
        for texte in ("du 16/12/2025 au 15/12/2026", "Du 16/11 au 15/12/2026", "du 2 juillet 2026 au 15 déc. 2026"):
            with self.subTest(texte):
                self.assertNotIn(date(2026, 12, 15), [d for d, _, _ in a.dates(texte)])

    def test_jour_de_mesure(self):
        relue = date(2026, 12, 30)
        for texte in ("sur les 30 jours lus le 01/01/2027", "environ 1 900 $ sur 30 jours au 01/01/2027 (lu on-chain)",
                      "offre vérifiée le 1er janv. 2027"):
            with self.subTest(texte):
                self.assertEqual(list(a.echeances(texte, relue)), [])
        # Une vraie échéance sonne toujours, même écrite avec les mêmes mots.
        for texte, jour in (("déblocage le 01/01/2027 (lu on-chain)", date(2027, 1, 1)), ("vote ouvert jusqu'au 01/01/2027", date(2027, 1, 1)),
                            ("la part sera lue le 01/01/2027", date(2027, 1, 1)),
                            ("le quorum est mesuré le 15/02/2027", date(2027, 2, 15)),
                            ("rachats suspendus sur 30 jours au 15/02/2027", date(2027, 2, 15))):
            with self.subTest(texte):
                self.assertEqual([d for d, _ in a.echeances(texte, relue)], [jour])

    def test_mois_de_la_relecture(self):
        relue = date(2026, 12, 11)
        self.assertEqual(list(a.echeances("Partage modifié en décembre 2026", relue)), [])
        for texte in ("nouveau vote prévu en décembre 2026", "déblocage à partir de fin décembre 2026", "règle votée de juillet à décembre 2026"):
            with self.subTest(texte):
                self.assertEqual([d for d, _ in a.echeances(texte, relue)], [date(2026, 12, 31)])

    def test_extrait_montre_la_date(self):
        texte = "a" * 300 + " vote le 25/12/2026 " + "b" * 300
        self.assertIn("25/12/2026", a.extrait(texte, texte.index("25/12")))


class Offre(unittest.TestCase):
    def raisons(self, offres, circulants=None, **champs):
        return a.raisons(fiche(**champs), archives(offres, circulants), JOUR)

    def test_burn_soudain(self):
        # Sky, 25/12/2026 : offre immobile, puis −0,58 % en un jour.
        r = self.raisons([23444.7] * 5 + [23309.8])
        self.assertEqual(len(r), 1)
        self.assertIn("−0,58 %", r[0])
        self.assertIn("06/01/2027", r[0])

    def test_disparait_apres_relecture(self):
        offres = [100] * 5 + [97]
        self.assertTrue(self.raisons(offres, relue="2027-01-05"))
        self.assertEqual(self.raisons(offres, relue="2027-01-06"), [])

    def test_creation_hebdomadaire(self):
        # +0,7 % chaque semaine : habituel, jamais d'alerte (le cumul reste sous 5 %).
        offres, v = [], 1000.0
        for i in range(19):
            v *= 1.007 if i % 7 == 3 else 1
            offres.append(v)
        self.assertEqual(self.raisons(offres), [])

    def test_hausse_inhabituelle(self):
        self.assertIn("+3,93 %", self.raisons([100] * 10 + [103.93])[0])

    def test_petits_pas(self):
        r = self.raisons([100 * 1.004 ** i for i in range(19)])
        self.assertEqual(len(r), 1)
        self.assertIn("depuis le 01/01/2027", r[0])

    def test_jour_sans_lecture(self):
        self.assertEqual(self.raisons([100, None, 100, None]), [])
        self.assertIn("−3,00 %", self.raisons([100, 100, None, 97])[0])

    def test_second_burn_visible(self):
        # Un gros burn ne cache pas le suivant, même un peu plus petit.
        offres = [100] * 5 + [98] * 8 + [95.8] * 3
        self.assertEqual(len(self.raisons(offres, relue="2027-01-07")), 1)

    def test_panne_un_jour(self):
        # 0,09 % chaque jour : habituel, y compris quand un relevé manque.
        offres = [100 * 0.9991 ** i for i in range(16)]
        for trou in range(1, 15):
            with self.subTest(trou):
                self.assertEqual(self.raisons([None if i == trou else o for i, o in enumerate(offres)]), [])

    def test_duree_ecrite(self):
        self.assertIn("en 2 jours", self.raisons([100, 100, None, 97])[0])

    def test_changement_de_contrat(self):
        jours = archives([100] * 4 + [100000] * 3 + [96000])
        for _, lectures in jours[4:]:
            lectures["x"]["contrat"] = "0xneuf"
        self.assertNotIn("contrat du token changé", " ".join(a.raisons(fiche(), jours, JOUR)), "contrat inconnu avant")
        for _, lectures in jours[:4]:
            lectures["x"]["contrat"] = "0xancien"
        r = a.raisons(fiche(), jours, JOUR)
        self.assertEqual(len(r), 2)
        self.assertIn("contrat du token changé", r[0])
        self.assertIn("−4,00 %", r[1])

    def test_gros_burn_une_seule_ligne(self):
        self.assertEqual(len(self.raisons([100] * 5 + [90] * 3)), 1)

    def test_circulation_date_de_confirmation(self):
        # Vu le 11, confirmé le 12 : une relecture du 11 n'efface pas l'alerte.
        offres, circulants = [100] * 12, [50] * 10 + [60, 60]
        self.assertTrue(self.raisons(offres, circulants, relue="2027-01-11"))
        self.assertEqual(self.raisons(offres, circulants, relue="2027-01-12"), [])

    def test_circulation_petits_pas(self):
        self.assertIn("depuis le", self.raisons([100] * 12, [50 * 1.04 ** i for i in range(12)])[0])

    def test_circulation(self):
        plate = [100] * 12
        self.assertEqual(self.raisons(plate, [50] * 9 + [55, 50, 50]), [], "aller-retour de CoinGecko")
        self.assertEqual(self.raisons(plate, [50] * 11 + [55]), [], "pas encore confirmé")
        self.assertIn("CoinGecko", self.raisons(plate, [50] * 9 + [55, 55, 55])[0])

    def test_lecteurs(self):
        for f, attendu in (({"lecteur": "solana", "getTokenSupply": {"amount": "2500000", "decimals": 6}}, 2.5),
                           ({"lecteur": "hyperliquid", "tokenDetails": {"valeur": {"totalSupply": "998.5"}}}, 998.5),
                           ({"lecteur": "near", "block": {"total_supply": "3" + "0" * 24, "decimals": 24}}, 3),
                           ({"lecteur": "thornode", "offre_bank": {"amount": "700000000"}}, 7),
                           ({"lecteur": "aucun"}, None), ({"lecteur": "evm", "erreur": "x"}, None), ({}, None)):
            self.assertEqual(a.offre_totale(f), attendu)


class DatesAnnoncees(unittest.TestCase):
    def test_echeance(self):
        texte = {"fr": "Vote prévu le 17 janv. 2027", "en": "Vote set for Jan. 17, 2027"}
        self.assertIn("17/01/2027", a.raisons(fiche(alertes=[texte]), [], JOUR)[0])
        self.assertEqual(a.raisons(fiche(alertes=[texte]), [], date(2027, 1, 17)), [], "le jour même, trop tôt")
        self.assertEqual(a.raisons(fiche(alertes=[texte], relue="2027-01-18"), [], JOUR), [])

    def test_date_deja_connue_a_la_relecture(self):
        self.assertEqual(a.raisons(fiche(programme=["Vote du 28 nov. 2025"]), [], JOUR), [])


class Rapport(unittest.TestCase):
    def test_sections(self):
        items = [["Neuf", "NEW", "", "", "neuf", "", 0, 0, 0, 0, 0, 0, 45000], ["X", "X", "", "", "x", "", 0, 0, 0, 0, 0, 0, 9]]
        texte = a.rapport([fiche("2026-12-10")], items, archives([None] * 4), JOUR)
        self.assertIn("**Neuf** (NEW)", texte)
        self.assertIn("plus de 30 jours (1)", texte)
        self.assertIn("aucune offre totale lue depuis 3 jours", texte)

    def test_sans_archive(self):
        self.assertIn("absente de", a.rapport([fiche()], [], [], JOUR))

        self.assertIn("première lecture à la prochaine", a.rapport([fiche()], [], [], JOUR, prevues={"x"}))

    def test_fiche_abimee(self):
        # Une fiche illisible est signalée ; les autres sont quand même contrôlées.
        bonne = {**fiche(alertes=["Vote le 17/01/2027"]), "nom": "Bonne"}
        for abimee in ({"id": "y", "nom": "Y"}, {**fiche(), "nom": "Y", "verifie_le": "11/12/2026"}, {**fiche(), "nom": "Y", "verifie_le": None}):
            with self.subTest(abimee):
                texte = a.rapport([abimee, bonne], [], [], JOUR)
                self.assertIn("- Y : fiche illisible", texte)
                self.assertIn("**Bonne**", texte)
        self.assertIn("dans le futur", a.rapport([fiche("2028-01-01")], [], archives([1] * 3), JOUR))

    def test_vraies_donnees(self):
        fiches, items, jours, prevues, problemes = a.charger()
        texte = a.rapport(fiches, items, jours, date.fromisoformat(jours[-1][0]), prevues, problemes)
        self.assertTrue(texte.startswith("# Fiches à relire"))
        self.assertNotIn("illisible", texte)


if __name__ == "__main__":
    unittest.main()
