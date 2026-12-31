"""Liste les fiches à relire, d'après les archives quotidiennes, fiches.json et data.json.

Le robot ne corrige jamais une fiche : il écrit seulement archivage/a_relire.md. Même règle pour tous les projets.
Une alerte disparaît quand la fiche est relue, c'est-à-dire quand sa date « verifie_le » est au moins celle de l'alerte.

Ce contrôle ne voit pas : un vote ou une règle qui change sans toucher au nombre de tokens, un transfert vers une
adresse de burn (l'offre totale ne bouge pas), ce qui se passe sur les autres chaînes d'un token multichaîne.

Usage : python archivage/a_relire.py               (écrit archivage/a_relire.md)
        python archivage/a_relire.py --afficher    (affiche sans écrire)
Bibliothèque standard seulement, aucun accès à Internet.
"""
import argparse
import calendar
import json
import re
from datetime import date, timedelta
from pathlib import Path

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "a_relire.md"

# Conventions, les mêmes pour tous les projets.
SEUIL_OFFRE = 0.001      # offre totale lue on-chain : 0,1 % en un jour…
RATIO_HABITUDE = 1.5     # … et 1,5 fois le plus grand écart des jours d'avant (les créations régulières se taisent)
HABITUDE = 30            # nombre de jours d'archive regardés pour connaître l'habitude
APPRENTISSAGE = 7        # avant 7 écarts connus, une hausse ne sonne pas : beaucoup de tokens en créent une fois par semaine
SEUIL_CUMUL = 0.05       # offre totale : 5 % depuis la relecture, même par petits pas
SEUIL_CIRCULATION = 0.05  # tokens en circulation chez CoinGecko : 5 %, encore visibles le lendemain
AGE_MAX = 30             # jours avant une relecture complète
JOURS_PANNE = 3          # jours de suite sans lecture

MOIS = {"janv": 1, "fev": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "aout": 8, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
# « 25/12/2026 », « 27 déc. 2026 », « 1er mai 2027 », « fin nov. 2027 », « 1er trimestre 2027 ».
DATES = re.compile(
    r"\b(?P<jj>\d{1,2})/(?P<mm>\d{1,2})/(?P<aaaa>20\d\d)\b"
    r"|\b(?P<trim>[1-4])(?:er|e)\s+trimestre\s+(?P<ant>20\d\d)\b"
    r"|(?:\b(?P<jour>\d{1,2})(?:er)?\s+)?\b(?P<mois>[a-zéûA-Z]{3,9})\.?\s+(?P<an>20\d\d)\b", re.IGNORECASE)
# « du 16/12/2025 au » : la date qui suit finit une période déjà mesurée. « jusqu'au » reste une échéance.
PERIODE = re.compile(r"\bdu\s+\S+(?:\s+\S+){0,2}\s+au\s+$", re.IGNORECASE)


def pourcent(v):
    return f"{v * 100:+.{1 if abs(v) >= .1 else 2}f} %".replace(".", ",").replace("-", "−")


def en_clair(jour):
    return date.fromisoformat(str(jour)).strftime("%d/%m/%Y")


def fin_de_mois(an, mois):
    return date(an, mois, calendar.monthrange(an, mois)[1])


def dates(texte):
    """Dates écrites dans un texte français. Un mois seul compte à son dernier jour ; ce qui n'est pas une date est ignoré."""
    trouvees = []
    for m in DATES.finditer(texte):
        if PERIODE.search(texte[:m.start()]):
            continue
        try:
            if m["jj"]:
                jour = date(int(m["aaaa"]), int(m["mm"]), int(m["jj"]))
            elif m["trim"]:
                jour = fin_de_mois(int(m["ant"]), int(m["trim"]) * 3)
            else:
                nom = m["mois"].lower().replace("é", "e").replace("û", "u")
                numero = next((n for debut, n in MOIS.items() if nom.startswith(debut)), None)
                if numero is None:
                    continue
                jour = date(int(m["an"]), numero, int(m["jour"])) if m["jour"] else fin_de_mois(int(m["an"]), numero)
        except ValueError:
            continue
        trouvees.append(jour)
    return trouvees


def francais(valeur):
    if isinstance(valeur, dict):
        valeur = valeur.get("fr") or valeur.get("en")
    return valeur or ""


def textes(fiche):
    for champ in ("resume", "sources_revenus", "stock_bloque", "detention", "ratio_rachats_deblocages", "equipe"):
        yield francais(fiche.get(champ))
    for champ in ("alertes", "programme"):
        for valeur in fiche.get(champ) or []:
            yield francais(valeur)
    yield francais((fiche.get("equity") or {}).get("note"))


def offre_totale(lecture):
    """Offre totale lue on-chain, ou None (pas de lecteur, panne, format inattendu)."""
    try:
        lecteur = lecture["lecteur"]
        if lecteur in ("evm", "tron"):
            valeur = int(lecture["totalSupply"]["valeur"]) / 10 ** int(lecture["decimals"]["valeur"])
        elif lecteur == "solana":
            valeur = int(lecture["getTokenSupply"]["amount"]) / 10 ** int(lecture["getTokenSupply"]["decimals"])
        elif lecteur == "hyperliquid":
            valeur = float(lecture["tokenDetails"]["valeur"]["totalSupply"])
        elif lecteur == "near":
            valeur = int(lecture["block"]["total_supply"]) / 10 ** int(lecture["block"]["decimals"])
        elif lecteur == "thornode":
            valeur = int(lecture["offre_bank"]["amount"]) / 10 ** 8
        else:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return valeur if valeur > 0 else None


def circulation(lecture):
    try:
        valeur = float(lecture["coingecko"]["circulating"])
    except (KeyError, TypeError, ValueError):
        return None
    return valeur if valeur > 0 else None


def serie(archives, ident, lire):
    """[(jour, valeur)] des jours où la valeur est connue."""
    valeurs = ((jour, lire(fiches[ident])) for jour, fiches in archives if ident in fiches)
    return [(jour, valeur) for jour, valeur in valeurs if valeur is not None]


def ecarts(points):
    return [(jour, valeur / avant - 1) for (_, avant), (jour, valeur) in zip(points, points[1:])]


def inhabituels(points, seuil, confirmer=False):
    """Écarts d'un jour à l'autre au-dessus du seuil et de l'habitude du token.

    Une baisse de l'offre totale (des tokens détruits) sonne dès le premier jour ; une hausse, après l'apprentissage.
    confirmer : l'écart doit encore être là au relevé suivant, et l'apprentissage vaut dans les deux sens
    (CoinGecko fait des allers-retours).
    """
    variations = ecarts(points)
    trouves = []
    for i, (jour, ecart) in enumerate(variations):
        if i < APPRENTISSAGE and (ecart > 0 or confirmer):
            continue
        if confirmer:
            if i + 2 >= len(points):
                break  # le relevé suivant n'existe pas encore
            suivant = points[i + 2][1] / points[i][1] - 1
            if abs(suivant) < seuil or suivant * ecart < 0:
                continue
        avant = max((abs(e) for _, e in variations[max(0, i - HABITUDE):i]), default=0)
        if abs(ecart) >= seuil and abs(ecart) >= RATIO_HABITUDE * avant:
            trouves.append((jour, ecart))
    return trouves


def raisons(fiche, archives, aujourdhui):
    """Événements arrivés après la dernière relecture de la fiche."""
    ident, relue = fiche["id"], fiche["verifie_le"]
    liste = []
    points = serie(archives, ident, offre_totale)
    # L'archive d'un jour est écrite juste après minuit : elle montre ce qui s'est passé la veille.
    for jour, ecart in inhabituels(points, SEUIL_OFFRE):
        if jour > relue:
            liste.append((jour, f"offre totale {pourcent(ecart)} en un jour, vu le {en_clair(jour)} (lu on-chain)"))
    depuis = [p for p in points if p[0] >= relue]
    if len(depuis) > 1:
        cumul = depuis[-1][1] / depuis[0][1] - 1
        if abs(cumul) >= SEUIL_CUMUL:
            liste.append((depuis[-1][0], f"offre totale {pourcent(cumul)} depuis le {en_clair(depuis[0][0])} (lu on-chain)"))
    for jour, ecart in inhabituels(serie(archives, ident, circulation), SEUIL_CIRCULATION, confirmer=True):
        if jour > relue:
            liste.append((jour, f"tokens en circulation {pourcent(ecart)}, vu le {en_clair(jour)} (CoinGecko)"))
    annoncees = {}
    for texte in textes(fiche):
        for jour in dates(texte):
            if date.fromisoformat(relue) < jour < aujourdhui:
                annoncees.setdefault(jour, texte)
    for jour, texte in annoncees.items():
        extrait = texte if len(texte) <= 160 else texte[:157].rstrip() + "…"
        liste.append((jour.isoformat(), f"date passée, {en_clair(jour)} : « {extrait} »"))
    return [texte for _, texte in sorted(liste)]


def en_panne(archives, ident):
    """Le token a un lecteur, mais aucune offre lue sur les derniers jours d'archive : le contrôle est aveugle."""
    presents = [fiches[ident] for _, fiches in archives if ident in fiches][-JOURS_PANNE:]
    return (len(presents) == JOURS_PANNE and presents[-1].get("lecteur") != "aucun"
            and all(offre_totale(lecture) is None for lecture in presents))


def rapport(fiches, items, archives, aujourdhui):
    montants = {item[4]: item[12] or 0 for item in items}
    connus = {f["gecko_id"] for f in fiches}
    gros_dabord = sorted(fiches, key=lambda f: (-montants.get(f["gecko_id"], 0), f["nom"]))
    changees = [(f, r) for f in gros_dabord if (r := raisons(f, archives, aujourdhui))]
    limite = (aujourdhui - timedelta(days=AGE_MAX)).isoformat()
    vieilles = [f for f in gros_dabord if f["verifie_le"] < limite]
    sans_fiche = sorted((i for i in items if i[4] not in connus), key=lambda i: -(i[12] or 0))
    suivis = archives[-1][1] if archives else {}
    pannes = [f for f in gros_dabord if en_panne(archives, f["id"])]
    absentes = [f for f in gros_dabord if f["id"] not in suivis]
    muettes = [f for f in gros_dabord if suivis.get(f["id"], {}).get("lecteur") == "aucun"]

    lignes = ["# Fiches à relire", "",
              "Liste écrite par le robot (`archivage/a_relire.py`), les plus gros montants sur 30 jours d'abord. "
              "Une ligne n'est pas une erreur : c'est quelque chose à vérifier. Le robot ne modifie jamais une fiche.", "",
              f"Dernière archive comparée : {en_clair(archives[-1][0]) if archives else 'aucune'}."]

    def section(titre, contenu, vide):
        lignes.extend(["", f"## {titre} ({len(contenu)})", "", *(contenu or [vide])])

    section("Il s'est passé quelque chose depuis la relecture",
            [f"- **{f['nom']}** (relue le {en_clair(f['verifie_le'])}) : " + " ; ".join(r) for f, r in changees], "Rien.")
    section("Tokens sans fiche", [f"- **{i[0]}** ({i[1]}) : {(i[12] or 0) / 1000:.0f} k$ sur 30 jours" for i in sans_fiche], "Aucun.")
    section(f"Pas relues depuis plus de {AGE_MAX} jours",
            [f"- {f['nom']} : {en_clair(f['verifie_le'])}" for f in vieilles], "Aucune.")
    section("Contrôle impossible",
            [f"- {f['nom']} : aucune offre lue depuis {JOURS_PANNE} jours" for f in pannes]
            + [f"- {f['nom']} : absente de `archivage/sources.json`" for f in absentes]
            + [f"- {f['nom']} : pas de lecture on-chain prévue, circulation CoinGecko seulement" for f in muettes], "Aucun.")
    return "\n".join(lignes) + "\n"


def charger():
    racine = ICI.parent
    lire = lambda chemin: json.loads(chemin.read_text(encoding="utf-8"))
    chemins = sorted((ICI / "jours").glob("????-??-??.json"))
    archives = [(c.stem, {f["id"]: f for f in lire(c)["fiches"]}) for c in chemins]
    return lire(racine / "fiches.json")["fiches"], lire(racine / "data.json")["items"], archives


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--afficher", action="store_true")
    options = parser.parse_args()
    fiches, items, archives = charger()
    # Le jour de référence est celui de l'archive : relancer le script plus tard donne le même résultat.
    aujourdhui = date.fromisoformat(archives[-1][0]) if archives else date.today()
    texte = rapport(fiches, items, archives, aujourdhui)
    if options.afficher:
        print(texte)
    else:
        SORTIE.write_text(texte, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
