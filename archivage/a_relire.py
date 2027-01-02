"""Liste les fiches à relire, d'après les archives quotidiennes, fiches.json et data.json.

Le robot ne corrige jamais une fiche : il écrit seulement archivage/a_relire.md. Même règle pour tous les projets.
Une alerte disparaît quand la fiche est relue, c'est-à-dire quand sa date « verifie_le » est au moins celle de l'alerte.
Ne pas dater une relecture du jour d'une échéance attendue : elle ne sonnerait plus.

Ce contrôle ne voit pas : un vote ou une règle qui change sans toucher au nombre de tokens, un transfert vers une
adresse de burn (l'offre totale ne bouge pas), ce qui se passe sur les autres chaînes d'un token multichaîne, un
changement de moins de 0,1 % de l'offre en un jour.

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
SEUIL_CIRCULATION = 0.05  # tokens en circulation chez CoinGecko : 5 % en un jour, encore visibles au relevé suivant…
CUMUL_CIRCULATION = 0.10  # … ou 10 % depuis la relecture, sur deux relevés de suite
AGE_MAX = 30             # jours avant une relecture complète
JOURS_PANNE = 3          # jours de suite sans lecture

MOIS = {"janv": 1, "fev": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "aout": 8, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
# « 25/12/2026 », « 27 déc. 2026 », « 1er mai 2027 », « fin nov. 2027 », « 1er trimestre 2027 », « mi-2028 », « jusqu'en 2029 ».
DATES = re.compile(
    r"\b(?P<jj>\d{1,2})/(?P<mm>\d{1,2})/(?P<aaaa>20\d\d)\b"
    r"|\b(?P<trim>[1-4])(?:er|e)\s+trimestre\s+(?P<ant>20\d\d)\b"
    r"|\b(?P<bout>mi-|fin\s+|jusqu['’]en\s+)(?P<ana>20\d\d)\b"
    r"|(?:\b(?P<jour>\d{1,2})(?:er)?\s+|\b(?P<moment>mi-|fin\s+))?\b(?P<mois>[a-zéûA-Z]{3,9})\.?\s+(?P<an>20\d\d)\b", re.IGNORECASE)
# « du 16/12/2025 au » : la date qui suit finit une période déjà mesurée. « jusqu'au » reste une échéance.
PERIODE = re.compile(r"\bdu\s+\S+(?:\s+\S+){0,2}\s+au\s+$", re.IGNORECASE)
# « lus le 01/01/2027 », « sur 30 jours au 01/01/2027 » : jour d'une mesure déjà faite, pas une échéance. Seulement dans la semaine
# qui suit la relecture : plus loin, la phrase peut annoncer une vraie échéance (« le quorum est mesuré le 15/02/2027 »).
JOURS_MESURE = 7
MESURE = re.compile(r"(?<!sera )(?<!seront )(?<!être )\b(?:lue?s?|mesurée?s?|vérifiée?s?)\s+le\s+$|\bsur\s+\d+\s+jours\s+au\s+$", re.IGNORECASE)
# Un mois sans jour, écrit pendant ce même mois : échéance seulement si le texte l'annonce (« vote prévu en décembre »).
ANNONCE = re.compile(r"prévu|prochain|à partir|d['’]ici|jusqu|\bde\s+\S+(?:\s+\S+)?\s+à\s+$", re.IGNORECASE)


def pourcent(v):
    return f"{v * 100:+.{1 if abs(v) >= .1 else 2}f} %".replace(".", ",").replace("-", "−")


def en_clair(jour):
    return date.fromisoformat(str(jour)).strftime("%d/%m/%Y")


def fin_de_mois(an, mois):
    return date(an, mois, calendar.monthrange(an, mois)[1])


def dates(texte):
    """[(jour, position, mois_seul)] des dates d'un texte français ; ce qui n'est pas une date est ignoré.

    Un mois ou une année sans jour compte à son dernier jour, « mi- » au milieu.
    """
    trouvees = []
    for m in DATES.finditer(texte):
        if PERIODE.search(texte[:m.start()]):
            continue
        mois_seul = False
        try:
            if m["jj"]:
                jour = date(int(m["aaaa"]), int(m["mm"]), int(m["jj"]))
            elif m["trim"]:
                jour = fin_de_mois(int(m["ant"]), int(m["trim"]) * 3)
            elif m["bout"]:
                jour = date(int(m["ana"]), 6, 30) if m["bout"].lower() == "mi-" else date(int(m["ana"]), 12, 31)
            else:
                nom = m["mois"].lower().replace("é", "e").replace("û", "u")
                numero = next((n for debut, n in MOIS.items() if nom.startswith(debut)), None)
                if numero is None:
                    continue
                an = int(m["an"])
                if m["jour"]:
                    jour = date(an, numero, int(m["jour"]))
                elif (m["moment"] or "").lower() == "mi-":
                    jour = date(an, numero, 15)
                else:
                    jour, mois_seul = fin_de_mois(an, numero), not m["moment"]
        except ValueError:
            continue
        trouvees.append((jour, m.start(), mois_seul))
    return trouvees


def echeances(texte, relue):
    """Dates du texte qui étaient encore à venir quand la fiche a été relue."""
    for jour, position, mois_seul in dates(texte):
        if jour <= relue or (jour <= relue + timedelta(days=JOURS_MESURE) and MESURE.search(texte[:position])):
            continue
        if mois_seul and (jour.year, jour.month) == (relue.year, relue.month) and not ANNONCE.search(texte[max(0, position - 40):position]):
            continue
        yield jour, position


def extrait(texte, position, taille=150):
    """Morceau du texte autour de la date."""
    debut = max(0, min(position - taille // 2, len(texte) - taille))
    fin = min(len(texte), debut + taille)
    return ("…" if debut else "") + texte[debut:fin].strip() + ("…" if fin < len(texte) else "")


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
    equity = fiche.get("equity")
    yield francais(equity.get("note") if isinstance(equity, dict) else equity)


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
    """[(jour, valeur)] des jours où la valeur est connue, depuis le dernier changement de contrat ou de lecteur."""
    points, identite = [], None
    for jour, lectures in archives:
        if ident not in lectures:
            continue
        lecture = lectures[ident]
        actuelle = tuple(lecture.get(c) for c in ("chaine", "contrat", "lecteur"))
        if identite not in (None, actuelle):
            points = []
        identite = actuelle
        valeur = lire(lecture)
        if valeur is not None:
            points.append((jour, valeur))
    return points


def changements_de_contrat(archives, ident):
    # Un contrat absent, puis lu, est un réglage de notre archivage : seul un vrai remplacement compte.
    connus = [(jour, str(lectures[ident]["contrat"]).lower()) for jour, lectures in archives
              if ident in lectures and lectures[ident].get("contrat")]
    return [jour for (_, avant), (jour, apres) in zip(connus, connus[1:]) if avant != apres]


def jours_entre(debut, fin):
    return (date.fromisoformat(fin) - date.fromisoformat(debut)).days


def inhabituels(points, seuil, confirmer=False):
    """[(jour, écart, nombre de jours)] des écarts au-dessus du seuil et de l'habitude du token.

    Une baisse de l'offre totale (des tokens détruits) sonne dès le premier jour ; une hausse, après l'apprentissage.
    Un écart qui a déjà sonné n'entre dans l'habitude que s'il se répète : un gros burn ne cache pas le suivant,
    mais une création chaque semaine finit par se taire.
    confirmer : l'écart doit encore être là au relevé suivant, et l'apprentissage vaut dans les deux sens (CoinGecko
    fait des allers-retours) ; le jour rendu est alors celui de la confirmation.
    """
    trouves, passes = [], []  # passes : (écart par jour, a sonné)
    for i, ((veille, avant), (jour, valeur)) in enumerate(zip(points, points[1:])):
        ecart, duree = valeur / avant - 1, jours_entre(veille, jour)
        fenetre = passes[-HABITUDE:]
        repetes = [abs(e) for e, sonne in fenetre if sonne and e * ecart > 0]
        habitude = max([abs(e) for e, sonne in fenetre if not sonne] + (repetes if len(repetes) > 1 else []), default=0)
        sonne = abs(ecart) >= duree * max(seuil, RATIO_HABITUDE * habitude)
        if i < APPRENTISSAGE and (ecart > 0 or confirmer):
            sonne = False
        vu = jour
        if sonne and confirmer:
            if i + 2 >= len(points):
                break  # le relevé suivant n'existe pas encore
            vu, suivante = points[i + 2]
            confirme = suivante / avant - 1
            sonne = abs(confirme) >= seuil and confirme * ecart > 0
        passes.append((ecart / duree, sonne))
        if sonne:
            trouves.append((vu, ecart, duree))
    return trouves


def cumul(points, relue, seuil):
    """(jour de départ, dernier jour, écart) si les deux derniers relevés sont au-delà du seuil depuis la relecture."""
    depuis = [p for p in points if p[0] >= relue]
    if len(depuis) < 3:
        return None
    ecarts = [valeur / depuis[0][1] - 1 for _, valeur in depuis[-2:]]
    if min(abs(e) for e in ecarts) < seuil or ecarts[0] * ecarts[1] < 0:
        return None
    return depuis[0][0], depuis[-1][0], ecarts[1]


def raisons(fiche, archives, aujourdhui):
    """Événements arrivés après la dernière relecture de la fiche."""
    ident, relue = fiche["id"], fiche["verifie_le"]
    liste = [(jour, f"contrat du token changé, vu le {en_clair(jour)}")
             for jour in changements_de_contrat(archives, ident) if jour > relue]
    # L'archive d'un jour est écrite juste après minuit : elle montre ce qui s'est passé la veille.
    for lire, seuil, seuil_cumul, confirmer, nom, source in (
            (offre_totale, SEUIL_OFFRE, SEUIL_CUMUL, False, "offre totale", "lu on-chain"),
            (circulation, SEUIL_CIRCULATION, CUMUL_CIRCULATION, True, "tokens en circulation", "CoinGecko")):
        points = serie(archives, ident, lire)
        vus = [v for v in inhabituels(points, seuil, confirmer) if v[0] > relue]
        for jour, ecart, duree in vus:
            liste.append((jour, f"{nom} {pourcent(ecart)} en {'un jour' if duree == 1 else f'{duree} jours'}, "
                                f"vu le {en_clair(jour)} ({source})"))
        total = cumul(points, relue, seuil_cumul)
        if total and not any(abs(ecart) >= seuil_cumul for _, ecart, _ in vus):
            depart, jour, ecart = total
            liste.append((jour, f"{nom} {pourcent(ecart)} depuis le {en_clair(depart)} ({source})"))
    annoncees = {}
    for texte in textes(fiche):
        for jour, position in echeances(texte, date.fromisoformat(relue)):
            if jour < aujourdhui:
                annoncees.setdefault(jour, extrait(texte, position))
    for jour, morceau in annoncees.items():
        liste.append((jour.isoformat(), f"date passée, {en_clair(jour)} : « {morceau} »"))
    return [texte for _, texte in sorted(liste)]


def limites(fiche, archives, prevues, aujourdhui):
    """Pourquoi le contrôle de cette fiche est partiel ou impossible."""
    presents = [lectures[fiche["id"]] for _, lectures in archives if fiche["id"] in lectures][-JOURS_PANNE:]
    if not presents:
        return ["première lecture à la prochaine archive" if fiche["id"] in prevues else "absente de `archivage/sources.json`"]
    trouvees = []
    if presents[-1].get("lecteur") == "aucun":
        trouvees.append("offre totale pas lue on-chain, seulement la circulation de CoinGecko")
    elif len(presents) == JOURS_PANNE and all(offre_totale(p) is None for p in presents):
        trouvees.append(f"aucune offre totale lue depuis {JOURS_PANNE} jours")
    if len(presents) == JOURS_PANNE and all(circulation(p) is None for p in presents):
        trouvees.append("circulation absente chez CoinGecko")
    if fiche["verifie_le"] > (aujourdhui + timedelta(days=2)).isoformat():
        trouvees.append(f"date de relecture dans le futur ({en_clair(fiche['verifie_le'])}), alertes muettes")
    return trouvees


def rapport(fiches, items, archives, aujourdhui, prevues=(), problemes=()):
    montants = {item[4]: item[12] or 0 for item in items}
    connus = {f.get("gecko_id") for f in fiches}
    gros_dabord = sorted(fiches, key=lambda f: (-montants.get(f.get("gecko_id"), 0), str(f.get("nom"))))
    seuil_age = (aujourdhui - timedelta(days=AGE_MAX)).isoformat()
    changees, vieilles, partielles, jeunes = [], [], [f"- {p}" for p in problemes], 0
    for f in gros_dabord:
        nom = f.get("nom") or f.get("id") or "Fiche sans nom"
        try:
            relue = en_clair(f["verifie_le"])
            if evenements := raisons(f, archives, aujourdhui):
                changees.append(f"- **{nom}** (relue le {relue}) : " + " ; ".join(evenements))
            if f["verifie_le"] < seuil_age:
                vieilles.append(f"- {nom} : {relue}")
            partielles.extend(f"- {nom} : {limite}" for limite in limites(f, archives, prevues, aujourdhui))
            jeunes += 0 < len(serie(archives, f["id"], offre_totale)) <= APPRENTISSAGE
        except Exception as exc:  # une fiche abîmée ne doit pas cacher les autres
            partielles.append(f"- {nom} : fiche illisible ({type(exc).__name__} : {exc})")
    sans_fiche = [f"- **{i[0]}** ({i[1]})" for i in sorted(items, key=lambda i: -(i[12] or 0)) if i[4] not in connus]

    lignes = ["# Fiches à relire", "",
              "Liste écrite par le robot (`archivage/a_relire.py`), les plus gros montants sur 30 jours d'abord. "
              "Une ligne n'est pas une erreur : c'est quelque chose à vérifier. Le robot ne modifie jamais une fiche.", "",
              "Pour effacer une ligne : vérifier, corriger la fiche si besoin, puis mettre sa date `verifie_le` au jour de la relecture.", "",
              "« Vu le 26/12 » : l'archive est écrite juste après minuit, donc le changement date surtout de la veille.", "",
              f"Dernière archive comparée : {en_clair(archives[-1][0]) if archives else 'aucune'}."]

    def section(titre, contenu, vide, note=None):
        lignes.extend(["", f"## {titre} ({len(contenu)})", "", *(contenu or [vide])])
        if note:
            lignes.extend(["", note])

    section("Il s'est passé quelque chose depuis la relecture", changees, "Rien.")
    section("Tokens sans fiche", sans_fiche, "Aucun.")
    section(f"Pas relues depuis plus de {AGE_MAX} jours", vieilles, "Aucune.")
    section("Contrôle partiel ou impossible", partielles, "Aucun.",
            f"{jeunes} fiches sont suivies depuis une semaine ou moins : une hausse du nombre de tokens n'y sonne qu'à partir de "
            f"{SEUIL_CUMUL * 100:.0f} % depuis la relecture, le temps d'apprendre ce qui est habituel." if jeunes else None)
    lignes.extend(["", "## Ce que le robot ne voit pas", "",
                   "- Un vote ou une règle qui change sans toucher au nombre de tokens.",
                   "- Des tokens envoyés à une adresse de burn : ils existent encore dans l'offre totale.",
                   "- Ce qui se passe sur les autres blockchains d'un token présent sur plusieurs.",
                   "- Un changement de moins de 0,1 % de l'offre en un jour."])
    return "\n".join(lignes) + "\n"


def charger():
    """Une archive ou une ligne de données abîmée est écartée et signalée, jamais bloquante."""
    racine, problemes, archives = ICI.parent, [], []
    lire = lambda chemin: json.loads(chemin.read_text(encoding="utf-8"))
    for chemin in sorted((ICI / "jours").glob("????-??-??.json")):
        try:
            date.fromisoformat(chemin.stem)
            archives.append((chemin.stem, {f["id"]: f for f in lire(chemin)["fiches"]}))
        except (ValueError, KeyError, TypeError) as exc:
            problemes.append(f"Archive `{chemin.name}` illisible ({type(exc).__name__})")
    items = lire(racine / "data.json")["items"]
    bons = [i for i in items if isinstance(i, list) and len(i) > 12]
    if len(bons) < len(items):
        problemes.append(f"`data.json` : {len(items) - len(bons)} lignes illisibles")
    prevues = {f["id"] for f in lire(ICI / "sources.json")}
    return lire(racine / "fiches.json")["fiches"], bons, archives, prevues, problemes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--afficher", action="store_true")
    options = parser.parse_args()
    fiches, items, archives, prevues, problemes = charger()
    # Le jour de référence est celui de l'archive : relancer le script plus tard donne le même résultat.
    aujourdhui = date.fromisoformat(archives[-1][0]) if archives else date.today()
    texte = rapport(fiches, items, archives, aujourdhui, prevues, problemes)
    if options.afficher:
        print(texte)
    else:
        SORTIE.write_text(texte, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
