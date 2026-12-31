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
                               ("février 2028", date(2028, 2, 29)), ("1er trimestre 2027", date(2027, 3, 31)),
                               ("jusqu'au 30/01/2027", date(2027, 1, 30))):
            with self.subTest(texte):
                self.assertEqual(a.dates(texte), [attendu])

    def test_pas_des_dates(self):
        for texte in ("depuis 2026", "Tokenomics réelles 2026", "31/02/2026", "45 mars 2026", "version 2.0", "",
                      "du 16/12/2025 au 15/12/2026", "Du 16/11 au 15/12/2026", "du 2 juillet au 19 nov. 2026"):
            with self.subTest(texte):
                self.assertNotIn(date(2026, 12, 15), a.dates(texte))
                self.assertNotIn(date(2026, 11, 19), a.dates(texte))
        self.assertEqual(a.dates("31/02/2026, depuis 2026"), [])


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
        self.assertIn("**Neuf** (NEW) : 45 k$", texte)
        self.assertIn("plus de 30 jours (1)", texte)
        self.assertIn("aucune offre lue depuis 3 jours", texte)

    def test_sans_archive(self):
        self.assertIn("absente de", a.rapport([fiche()], [], [], JOUR))

    def test_vraies_donnees(self):
        fiches, items, jours = a.charger()
        texte = a.rapport(fiches, items, jours, date.fromisoformat(jours[-1][0]))
        self.assertTrue(texte.startswith("# Fiches à relire"))


if __name__ == "__main__":
    unittest.main()
