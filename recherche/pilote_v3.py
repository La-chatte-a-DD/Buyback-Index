"""Pilote E2.1 : revenus DefiLlama et circulation de chaque fiche, sans écriture dans les fichiers du site.

Entrées :
- fiches.json : projets du site (identifiant, nom, identifiant CoinGecko, note v2) ;
- recherche/pilote_v3_projets.json : réglages de chaque fiche (slug DefiLlama, slugs calculés pour
  comparaison, circulation reconstituée, date de lancement d'un token de moins d'un an), une entrée
  obligatoire par fiche ;
- recherche/pilote_v3_retenu.json : règle du montant retenu de chaque fiche (Holders Revenue de
  DefiLlama moins des exclusions datées et la part versée aux détenteurs d'un autre token (parts_exclues,
  ex. stakers de cvxCRV pour Convex), avec la date de début du programme s'il a commencé pendant la
  période, ou montants écrits à la main pour une fenêtre) ; le pilote calcule le montant sur chaque
  période, fiche sans règle = « à compléter » ;
- les fichiers de circulation reconstituée nommés dans les réglages (ex. circulation_hyperliquid.json).

Formules (grille E2.1) : taux = montant ÷ revenus de la période ; facteur de dilution = circulation du
début ÷ circulation de la fin, au plus 1 ; note = taux (au plus 100 %) × 100 × facteur. Circulation :
série CoinGecko, ou circulation reconstituée si les réglages en nomment une (CoinGecko reste alors un
contrôle). Fenêtre : 365 jours finissant la veille du téléchargement (UTC).
Token lancé pendant la fenêtre (date de lancement sourcée dans les réglages) : la circulation du début
est celle de son premier jour chez CoinGecko. Début de mesure choisi (debut_circulation : date, raison
bilingue et source dans les réglages, ex. edgeX : premier chiffre fiable après une correction de
CoinGecko) : la circulation du début est celle de ce jour-là, le badge garde la date de lancement.
Token lancé pendant la fenêtre avec une circulation reconstituée (ex. up : CoinGecko a d'abord publié toute
l'offre créée) : elle commence le premier jour de CoinGecko, au plus 3 jours après le lancement.
Programme commencé pendant la fenêtre (date de début
sourcée dans la règle) : les jours sans Holders Revenue avant cette date comptent pour 0.
Protocole lancé pendant la fenêtre (debut_protocole : date sourcée dans les réglages) : les jours sans
donnée DefiLlama avant son premier jour de données comptent pour 0 (frais, revenus et Holders Revenue),
si ce premier jour tombe entre le lancement et 3 jours après.
Jours sans donnée isolés (règle du 29/12/2026, la même pour tous) : jusqu'à 3 jours sans donnée DefiLlama sur
365, au milieu de la série, sont acceptés s'ils ne peuvent pas changer la part reversée de plus d'un point ;
ces jours sont comptés avec le plus gros revenu des 15 jours voisins et rien de reversé, donc au
désavantage du projet (voir jours_acceptes()).
Donnée manquante (circulation introuvable, Holders Revenue incomplet) : champ « manque » ; saisie
incohérente : champ « erreur ». notes_e21.py met le projet « Hors notation » dans le premier cas et
s'arrête dans le second. Donnée que DefiLlama ne compte qu'en partie d'après une source, sans jour
manquant (ex. SUN : burns comptés seulement depuis mai 2026) : donnees_incompletes dans la règle du
montant retenu, recopiée dans les résultats ; notes_e21.py met aussi le projet « Hors notation ».

Usage :
  python recherche/pilote_v3.py               télécharge les données de toutes les fiches, puis calcule
  python recherche/pilote_v3.py --recalculer  recalcule sans réseau, avec les données déjà téléchargées
  python recherche/pilote_v3.py --ajouter a b télécharge seulement les fiches a et b, sur la fenêtre déjà
                                              enregistrée, sans retélécharger les autres
  python recherche/pilote_v3.py --revenus a b relit seulement les montants DefiLlama des fiches a et b (chiffres
                                              révisés par DefiLlama), même fenêtre ; circulation CoinGecko gardée
  python recherche/pilote_v3.py --verifier    vérifie que les résultats enregistrés sont à jour
Après un téléchargement, la fenêtre a changé : lancer python recherche/circulation_hyperliquid.py, puis
pilote_v3.py --recalculer, puis python recherche/notes_e21.py.

L'API publique de CoinGecko ne donne que les 365 derniers jours : pour une fiche ajoutée après coup, les
premiers jours de la fenêtre peuvent être lus dans recherche/circulation_points.json (prix et market cap
CoinGecko d'un jour, avec leur source). Un point n'est utilisé que si l'API n'a pas ce jour ; il est alors
noté dans les résultats (points_ajoutes).

Sorties : recherche/pilote_v3_resultats.json et .md. Dans le JSON : date_calcul = téléchargement,
date_recalcul = dernier recalcul sans réseau (null sinon), anomalies = anomalies du téléchargement,
non_telecharges = fiches sans données téléchargées valables pour les réglages actuels.
"""
import json
import math
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
RESULTATS = ICI / "pilote_v3_resultats.json"
RAPPORT = ICI / "pilote_v3_resultats.md"
POINTS = ICI / "circulation_points.json"
DUREES = (365, 90, 30)
MESURES = ("Fees", "Revenue", "HoldersRevenue")
COLONNES = ("score_v2", "score_E2_brut", "score_E21")
NC = "non calculable"
ATTENTE = "à compléter"
JOUR = timedelta(days=1)
TOLERANCE = 1e-9
REGLAGES = {"defillama", "comparaison", "reconstitution", "lancement", "debut_circulation", "debut_protocole", "note"}
VIDE = {"regle": None, "retenu_365j": None, "retenu_90j": None, "retenu_30j": None, "exclu_365j": None}
REGLES = ("holders_revenue", "manuel")
MONTANTS_MANUELS = tuple(f"retenu_{n}j" for n in DUREES) + ("exclu_365j",)
EXCLUSION = {"date", "montant", "dans_holders_revenue", "raison"}
PERIODE_GARDEE = {"du", "au", "raison", "source"}  # rachats gardés (ni brûlés ni distribués) pendant une période
MONTANT_CONSTATE = {"date_fin", "montant", "raison", "source"}  # facultatif : dollars vraiment dépensés d'après une source
# « libelle » en plus (facultatif) : seul le montant de ce libellé DefiLlama est gardé (ex. dYdX : les rachats sont
# gardés, les récompenses des stakers sont versées).
# Part d'un libellé DefiLlama versée aux détenteurs d'un autre token (ex. Convex : stakers de cvxCRV).
PART_EXCLUE = {"libelle", "part", "sur", "raison", "source"}
ECART_LIBELLES = 1e-3  # écart relatif permis entre la somme des libellés et le Holders Revenue (arrondis au dollar)
# Règle manuelle : montants comptés dans les revenus de DefiLlama mais payés par des tiers aux détenteurs d'un autre
# token (ex. Curve : primes Votium, versées aux CVX bloqués) : retirés des revenus aussi, pas seulement du reversé.
REVENUS_EXCLUS = {*(f"{n}j" for n in DUREES), "raison", "source"}
REVENU_OUBLIE = {"date", "montant", "raison", "source"}
# Donnée incomplète chez DefiLlama, montrée par une source (ex. rachats non comptés avant une date) :
# notes_e21.py met alors le projet « Hors notation » avec ce motif, même si aucun jour ne manque.
DONNEES_INCOMPLETES = {"donnee", "raison", "source"}
DONNEES_DECLARABLES = ("revenus", "montants_reverses")
DATE_SOURCEE = {"date", "source"}  # lancement (pilote_v3_projets.json), debut_programme (pilote_v3_retenu.json)
RACINE_REGLAGES = {"a_propos", "projets"}  # clés permises à la racine de pilote_v3_projets.json et pilote_v3_retenu.json
# Écart relatif toléré entre deux sommes des mêmes jours additionnés dans un ordre différent (Holders
# Revenue de la période et Holders Revenue des jours gardés, quand toute la période est gardée) :
# exemple réel, Jupiter le 17/12/2026, 36 240 751,54 $ contre 36 240 751,54000001 $.
ARRONDI = 1e-9
JOURS_ACCEPTES = 3  # jours sans donnée sur 365, voir jours_acceptes()
VOISINS = 15  # jours avant et après un jour sans donnée, pour borner ce qui a pu s'y passer
ECART_ACCEPTE = 0.01  # part reversée : un point au plus entre les deux cas extrêmes
TOLERANCE_DEBUT = 3  # jours : la circulation du début peut être prise jusqu'à 3 jours après le premier jour voulu ; même délai entre le lancement d'un protocole et ses premières données DefiLlama


def nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def fini(v):
    """Nombre utilisable : ni NaN ni infini (json.load accepte NaN et Infinity), ni entier trop grand."""
    try:
        return nombre(v) and math.isfinite(v)
    except OverflowError:
        return False


def tout_fini(objet):
    """Vrai si tous les nombres de l'objet (dictionnaires et listes compris) sont finis : sinon
    l'écriture des résultats (allow_nan=False) échouerait."""
    if isinstance(objet, dict):
        return all(tout_fini(v) for v in objet.values())
    if isinstance(objet, list):
        return all(tout_fini(v) for v in objet)
    return not nombre(objet) or fini(objet)


def montant_ou_null(v):
    return v is None or fini(v) and v >= 0


def date_valide(v):
    try:
        return isinstance(v, str) and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


def date_sourcee(v):
    """{"date": "AAAA-MM-JJ", "source": "https://…"} : date de lancement d'un token ou de début d'un
    programme, avec le lien de la source officielle qui la confirme."""
    return (isinstance(v, dict) and set(v) == DATE_SOURCEE and date_valide(v["date"])
            and isinstance(v["source"], str) and v["source"].startswith("https://")
            and len(v["source"]) > len("https://") and not any(c.isspace() for c in v["source"]))


def texte_bilingue(v):
    return (isinstance(v, dict) and set(v) == {"fr", "en"}
            and all(isinstance(v[k], str) and v[k].strip() for k in ("fr", "en")))


def debut_circulation_valide(v, lancement):
    """{"date", "source", "raison": {fr, en}} : jour à partir duquel la circulation est mesurée (premier
    chiffre fiable), forcément après le lancement s'il y en a un."""
    return (isinstance(v, dict) and set(v) == DATE_SOURCEE | {"raison"}
            and date_sourcee({k: v[k] for k in DATE_SOURCEE}) and texte_bilingue(v["raison"])
            and (not date_sourcee(lancement) or v["date"] > lancement["date"]))


def lien_https(v):
    return isinstance(v, str) and v.startswith("https://") and len(v) > len("https://") and not any(c.isspace() for c in v)


def donnees_incompletes_valides(v):
    """{"donnee": "revenus" ou "montants_reverses", "raison", "source" (lien https)} : donnée que DefiLlama
    ne compte qu'en partie, d'après la source (ex. SUN : burns non comptés avant mai 2026)."""
    return (isinstance(v, dict) and set(v) == DONNEES_INCOMPLETES and v["donnee"] in DONNEES_DECLARABLES
            and isinstance(v["raison"], str) and v["raison"].strip() != "" and lien_https(v["source"]))


def parts_valides(parts):
    """parts_exclues = [{libelle, part, sur, raison, source}] : la fraction part ÷ sur du montant que
    DefiLlama range sous ce libellé est retirée (ex. 10 sur 14,5). Un libellé une seule fois."""
    return (isinstance(parts, list) and len(parts) > 0
            and all(isinstance(e, dict) and set(e) == PART_EXCLUE
                    and all(isinstance(e[c], str) and e[c].strip() for c in ("libelle", "raison"))
                    and nombre(e["part"]) and nombre(e["sur"]) and 0 < e["part"] <= e["sur"]
                    and lien_https(e["source"]) for e in parts)
            and len({e["libelle"] for e in parts}) == len(parts))


def revenus_exclus_valides(v):
    """revenus_exclus = {"365j", "90j", "30j" (dollars, positifs), "raison", "source" (lien https)}."""
    return (isinstance(v, dict) and set(v) == REVENUS_EXCLUS and lien_https(v["source"])
            and isinstance(v["raison"], str) and v["raison"].strip() != ""
            and all(fini(v[f"{n}j"]) and v[f"{n}j"] >= 0 for n in DUREES))


def revenus_oublies_valides(v):
    """revenus_oublies = [{date, montant (dollars à ajouter, positif), raison, source (lien https)}], une date une seule fois."""
    return (isinstance(v, list) and len(v) > 0
            and all(isinstance(e, dict) and set(e) == REVENU_OUBLIE and date_valide(e["date"]) and fini(e["montant"])
                    and e["montant"] > 0 and isinstance(e["raison"], str) and e["raison"].strip() and lien_https(e["source"]) for e in v)
            and len({e["date"] for e in v}) == len(v))


def constate_valide(v):
    return (isinstance(v, dict) and set(v) == MONTANT_CONSTATE and date_valide(v["date_fin"]) and fini(v["montant"])
            and v["montant"] > 0 and isinstance(v["raison"], str) and bool(v["raison"].strip()) and lien_https(v["source"]))


def periodes_valides(periodes):
    """periodes_gardees = [{du, au (date ou null = jusqu'à la fin de la fenêtre), raison, source}],
    dans l'ordre des dates et sans chevauchement (un jour ne peut être retiré deux fois). « libelle »
    facultatif : seul le montant que DefiLlama range sous ce libellé est gardé. « constate » facultatif
    {date_fin, montant, raison, source} : dollars vraiment dépensés en rachats sur les 365 jours finissant à
    date_fin d'après une source, quand DefiLlama les estime (ex. Maple : part fixe des revenus supposée) ; il
    demande une seule période gardée, sur toute la fenêtre (contrôlé au calcul)."""
    if not isinstance(periodes, list) or not periodes:
        return False
    precedent = None
    for g in periodes:
        if not (isinstance(g, dict) and set(g) - {"libelle", "constate"} == PERIODE_GARDEE and date_valide(g["du"])
                and ("constate" not in g or constate_valide(g["constate"]))
                and (isinstance(g.get("libelle", "-"), str) and g.get("libelle", "-").strip())
                and (g["au"] is None or date_valide(g["au"])) and isinstance(g["raison"], str)
                and g["raison"].strip() and lien_https(g["source"])):
            return False
        if g["au"] is not None and g["au"] < g["du"]:
            return False
        if precedent is not None and (precedent["au"] is None or g["du"] <= precedent["au"]):
            return False
        precedent = g
    return True


def dilution(debut, fin):
    if not debut or not fin:
        return NC
    return min(1, debut / fin)


def taux(montant, revenu, retenu=False):
    if montant is None and retenu:
        return ATTENTE
    if not revenu or montant is None:
        return NC
    resultat = montant / revenu
    return resultat if fini(resultat) else NC  # débordement (revenu quasi nul) : non calculable


def score(ratio, facteur):
    if isinstance(ratio, str):
        return ratio
    if facteur == NC:
        return NC
    return min(100, ratio * 100) * facteur


def fenetre(points, fin, duree, label, anomalies):
    """Somme d'une période de `duree` jours finissant à `fin`, nombre de jours sans donnée, premier
    jour qui a une donnée et premier jour qui a une donnée non nulle (pour vérifier la date de début
    d'un programme). S'il manque 1 à 3 jours : leurs dates et la somme de leurs plafonds, un plafond étant
    la plus grosse valeur des 15 jours d'avant et des 15 jours d'après (trous, voir jours_acceptes())."""
    valeurs = [points.get(fin - i * JOUR) for i in range(duree)]
    manque = valeurs.count(None)
    if manque:
        anomalies.append(f"{label} ({duree} j) — {manque} j sans donnée")
    total = math.fsum(v for v in valeurs if v is not None) if manque < duree else None
    premier = next((fin - i * JOUR for i in range(duree - 1, -1, -1) if valeurs[i] is not None), None)
    non_nul = next((fin - i * JOUR for i in range(duree - 1, -1, -1) if valeurs[i]), None)
    resultat = {"somme": total, "jours_manquants": manque, "premier_jour": str(premier) if premier else None,
                "premier_non_nul": str(non_nul) if non_nul else None}
    if 0 < manque <= JOURS_ACCEPTES and premier:
        absents = [fin - i * JOUR for i in range(duree - 1, -1, -1) if valeurs[i] is None]
        plafonds = [max((points[jour + k * JOUR] for k in range(-VOISINS, VOISINS + 1)
                         if points.get(jour + k * JOUR) is not None), default=0) for jour in absents]
        resultat["trous"] = {"dates": [str(jour) for jour in absents], "plafond": math.fsum(plafonds)}
    return resultat


def obtenir(url, label, anomalies, gecko=False):
    """Réponse JSON, ou {} après une erreur (chaque erreur est notée dans anomalies). Nouvel essai en
    cas de « trop de requêtes » (429), de panne passagère du serveur (5xx) ou de coupure réseau :
    6 essais en tout pour CoinGecko (60 s d'attente après un 429 : le 16/12/2026, sur 38 fiches,
    deux téléchargements n'ont réussi qu'au 4e essai), 4 sinon (10 s d'attente). Les autres erreurs
    (ex. 400, pas de données) ne sont pas réessayées."""
    requete = Request(url, headers={"User-Agent": "buyback-pilote/1.0"})
    essais = 6 if gecko else 4
    for tentative in range(essais):
        dernier = tentative == essais - 1
        try:
            with urlopen(requete, timeout=30) as reponse:
                return json.load(reponse)
        except HTTPError as erreur:
            anomalies.append(f"{label} — {erreur}")
            erreur.close()  # libère la réponse d'erreur (sinon ResourceWarning avec Python 3.14)
            if (erreur.code == 429 or 500 <= erreur.code <= 599) and not dernier:
                time.sleep(60 if gecko and erreur.code == 429 else 10)
                continue
            break
        except ValueError as erreur:  # réponse qui n'est pas du JSON
            anomalies.append(f"{label} — {erreur}")
            break
        except OSError as erreur:  # coupure réseau, délai dépassé
            anomalies.append(f"{label} — {erreur}")
            if not dernier:
                time.sleep(10)
                continue
            break
    return {}


def serie(points, unite=1):
    """Série {jour: valeur}. Une valeur absente ou inutilisable (NaN, infini, texte) compte comme un
    jour sans donnée."""
    return {datetime.fromtimestamp(ts / unite, timezone.utc).date(): v
            for ts, v in points if fini(v)}


def libelles_llama(slug, fin, anomalies, par_jour=False):
    """Holders Revenue de DefiLlama par libellé (« CRV Revenue », « Bribes Revenue »…) sur 365, 90 et 30 jours :
    {"url", "365j": {libellé: somme}, ...}. par_jour : garde aussi les montants jour par jour des 365 jours,
    {"par_jour": {libellé: {jour: montant}}} (fiches dont un seul libellé est gardé). Sans réponse utilisable
    (ex. panne), ValueError : telecharger() laisse alors la fiche à retélécharger, au lieu d'enregistrer des
    montants vides."""
    url = f"https://api.llama.fi/v2/chart/fees/protocol/{slug}/label-breakdown?dataType=dailyHoldersRevenue"
    jours = [(datetime.fromtimestamp(ts, timezone.utc).date(), montants)
             for ts, montants in obtenir(url, f"{slug} / libellés", anomalies) or []]
    if not jours:
        raise ValueError(f"{slug} : montants par libellé non reçus de DefiLlama")
    resultat = {"url": url}
    for n in DUREES:
        valeurs = {}
        for jour, montants in jours:
            if fin - (n - 1) * JOUR <= jour <= fin:
                for libelle, v in montants.items():
                    if fini(v):
                        valeurs.setdefault(libelle, []).append(v)
        resultat[f"{n}j"] = {libelle: math.fsum(v) for libelle, v in sorted(valeurs.items())}
    if par_jour:
        detail = {}
        for jour, montants in jours:
            if fin - 364 * JOUR <= jour <= fin:
                for libelle, v in montants.items():
                    if fini(v):
                        detail.setdefault(libelle, {})[jour.isoformat()] = v
        resultat["par_jour"] = {libelle: dict(sorted(v.items())) for libelle, v in sorted(detail.items())}
    return resultat


def llama(slug, fin, anomalies, par_jour=False):
    """Fees, Revenue et Holders Revenue de DefiLlama sur 365, 90 et 30 jours. par_jour : garde aussi le
    Holders Revenue jour par jour des 365 jours (fiches qui ont des périodes de rachats gardés)."""
    mesures = {}
    for nom in MESURES:
        url = f"https://api.llama.fi/summary/fees/{slug}?dataType=daily{nom}"
        label = f"{slug} / {nom}"
        data = obtenir(url, label, anomalies)
        points = serie(data.get("totalDataChart") or [])
        mesures[nom] = {
            "url": url, "methodology": data.get("methodology"),
            **{f"{n}j": fenetre(points, fin, n, label, anomalies) for n in DUREES},
        }
        if par_jour and nom == "HoldersRevenue":
            debut = fin - 364 * JOUR
            mesures[nom]["par_jour"] = {str(j): v for j, v in sorted(points.items()) if debut <= j <= fin}
    return mesures


def url_coingecko(ident):
    return (f"https://api.coingecko.com/api/v3/coins/{ident}/market_chart"
            "?vs_currency=usd&days=365&interval=daily")


def points_valides(points):
    """circulation_points.json : {"a_propos", "points": {identifiant CoinGecko: {"source" (lien https),
    "jours": {AAAA-MM-JJ: {"prix", "market_cap"}}}}}, montants positifs."""
    return (isinstance(points, dict) and set(points) == {"a_propos", "points"} and isinstance(points["points"], dict)
            and all(isinstance(g, dict) and set(g) == {"source", "jours"} and lien_https(g["source"])
                    and isinstance(g["jours"], dict) and g["jours"]
                    and all(date_valide(j) and isinstance(v, dict) and set(v) == {"prix", "market_cap"}
                            and all(fini(x) and x > 0 for x in v.values()) for j, v in g["jours"].items())
                    for g in points["points"].values()))


def lire_points():
    points = lire(POINTS) if POINTS.exists() else {"a_propos": "", "points": {}}
    if not points_valides(points):
        raise ValueError("circulation_points.json : {a_propos, points: {identifiant CoinGecko: {source (lien https), "
                         "jours: {AAAA-MM-JJ: {prix, market_cap}}}}} attendu")
    return points["points"]


def circulation(ident, fin, anomalies, jour=None, points=None):
    """points : jours relevés à la main ({AAAA-MM-JJ: {prix, market_cap}}), utilisés seulement quand
    l'API n'a pas ces jours (elle s'arrête aux 365 derniers)."""
    url = url_coingecko(ident)
    label = f"{ident} / CoinGecko"
    data = obtenir(url, label, anomalies, gecko=True)
    prix = serie(data.get("prices", []), 1000)
    caps = serie(data.get("market_caps", []), 1000)
    debut = fin - 365 * JOUR
    offre = {j: caps[j] / p for j, p in prix.items()
             if debut <= j <= fin and p > 0 and caps.get(j, 0) > 0}
    ajoutes = {j: v["market_cap"] / v["prix"] for t, v in (points or {}).items()
               if debut <= (j := date.fromisoformat(t)) <= fin and j not in offre}
    offre.update(ajoutes)
    debut = next((debut + i * JOUR for i in range(TOLERANCE_DEBUT + 1) if debut + i * JOUR in offre), None)
    if debut is None:
        anomalies.append(f"{label} — circulation initiale introuvable jusqu’à J+3")
    if fin not in offre:
        anomalies.append(f"{label} — circulation absente le {fin}")
    brutes = alertes(offre)
    sauts, derives = evenements(brutes)
    premier = min(offre) if offre else None  # premier jour de la série (token lancé pendant la fenêtre)
    return {"url": url, "circulation_debut": offre.get(debut),
            "date_debut_utilisee": str(debut) if debut else "introuvable",
            "premier_jour": str(premier) if premier else None, "circulation_premier_jour": offre.get(premier),
            "alertes": brutes, "evenements": sauts, "derives_lentes": derives,
            "circulation_fin": offre.get(fin), "jours_manquants": 366 - len(offre),
            "facteur_dilution": dilution(offre.get(debut), offre.get(fin)),
            **({"points_ajoutes": [str(j) for j in sorted(ajoutes)]} if ajoutes else {}),
            **({"circulation_jour": {"date": str(jour), "valeur": offre.get(jour)}} if jour else {})}


def alertes(offre):
    resultat = []
    for jour, apres in sorted(offre.items()):
        for n, seuil in ((1, 3), (7, 5), (30, 10)):
            avant = offre.get(jour - n * JOUR)
            if avant and abs(apres - avant) * 100 > seuil * avant:
                resultat.append({"date": str(jour), "jours": n, "avant": avant,
                                 "apres": apres, "variation_pct": (apres - avant) * 100 / avant})
    return resultat


def evenements(brutes):
    """Chaque fenêtre longue compte pour tous les sauts qu’elle contient."""
    sauts = {date.fromisoformat(a["date"]): dict(a, alertes_7j=0, alertes_30j=0)
             for a in brutes if a["jours"] == 1}
    fenetres = []
    for a in brutes:
        n = a["jours"]
        if n == 1:
            continue
        fin = date.fromisoformat(a["date"])
        debut = fin - n * JOUR
        inclus = [s for jour, s in sauts.items() if debut <= jour <= fin]
        for saut in inclus:
            saut[f"alertes_{n}j"] += 1
        if not inclus:
            fenetres.append((debut, fin, a))

    derives = []
    fin_groupe = None
    for debut, fin, alerte in sorted(fenetres, key=lambda f: f[0]):
        if fin_groupe is None or debut > fin_groupe:
            derives.append({"premiere_alerte": alerte["date"], "derniere_alerte": alerte["date"],
                            "variation_pct": alerte["variation_pct"], "nombre_alertes": 0})
            fin_groupe = fin
        groupe = derives[-1]
        fin_groupe = max(fin_groupe, fin)
        groupe["premiere_alerte"] = min(groupe["premiere_alerte"], alerte["date"])
        groupe["derniere_alerte"] = str(fin_groupe)
        groupe["nombre_alertes"] += 1
        if abs(alerte["variation_pct"]) > abs(groupe["variation_pct"]):
            groupe["variation_pct"] = alerte["variation_pct"]
    return list(sauts.values()), derives


def revenu_retenu(revenu, retenu, cle):
    """Revenus d'une période (cle = "365j"…), sans les montants payés par des tiers aux détenteurs d'un autre
    token (revenus_exclus, règle manuelle), et avec ceux que DefiLlama a oubliés d'après notre lecture on-chain
    (revenus_oublies). None si les revenus manquent."""
    exclus = ((retenu.get("regle") or {}).get("revenus_exclus") or {}).get(cle, 0)
    return None if revenu is None else revenu - exclus + (retenu.get("revenus_oublies") or {}).get(cle, 0)


def calculs(mesures, retenu, facteur):
    """part_frais, taux_HR et score_E2_brut : chiffres de DefiLlama tels quels ; taux_retenu et score_E21 :
    montants retenus ÷ revenus retenus."""
    resultat = {}
    for n in DUREES:
        cle = f"{n}j"
        revenu = mesures["Revenue"][cle]
        hr = mesures["HoldersRevenue"][cle]
        denom = None if revenu["jours_manquants"] else revenu["somme"]
        frais = mesures["Fees"][cle]
        resultat[f"part_frais_{cle}"] = taux(denom, None if frais["jours_manquants"] else frais["somme"])
        montant = None if hr["jours_manquants"] else hr["somme"]
        resultat[f"taux_HR_{cle}"] = taux(montant, denom)
        resultat[f"taux_retenu_{cle}"] = taux(retenu[f"retenu_{cle}"], revenu_retenu(denom, retenu, cle), True)
    resultat["score_E2_brut"] = score(resultat["taux_HR_365j"], facteur)
    resultat["score_E21"] = score(resultat["taux_retenu_365j"], facteur)
    return resultat


def depuis_debut_protocole(mesures, reglage, fin):
    """Protocole lancé pendant la fenêtre (debut_protocole, date sourcée ; règle du 27/12/2026) : les jours
    sans donnée d'avant le premier jour de DefiLlama comptent pour 0. Ce premier jour doit tomber entre le
    lancement et 3 jours après (même délai que pour la circulation) ; un jour sans donnée ensuite, ou des
    données qui commencent plus tard, restent une donnée manquante ; une valeur non nulle avant le
    lancement contredit la date (erreur). Lancement au plus 3 jours avant une période : la règle vaut aussi pour ses
    premiers jours sans donnée. Si DefiLlama affiche 0 avant le lancement, premier_jour = la date de
    lancement. Renvoie les mesures à utiliser et ce qui a été appliqué :
    (mesures, None) sans réglage ou si le lancement est plus de 3 jours avant la fenêtre, sinon (mesures, {date,
    premier_jour des revenus sur 365 j, jours_a_zero}) ou (mesures, {date, erreur})."""
    choisi = reglage.get("debut_protocole")
    lance = date.fromisoformat(choisi["date"]) if choisi else None
    if lance is None or not fin - (364 + TOLERANCE_DEBUT) * JOUR <= lance <= fin:
        return mesures, None
    retenues, applique = {}, {"date": lance.isoformat(), "premier_jour": None, "jours_a_zero": 0}
    for nom, mesure in mesures.items():
        retenues[nom] = dict(mesure)
        for n in DUREES:
            cle, debut = f"{n}j", fin - (n - 1) * JOUR
            periode = mesure[cle]
            non_nul = periode.get("premier_non_nul")
            if non_nul and non_nul < lance.isoformat():
                return mesures, {"date": lance.isoformat(),
                                 "erreur": f"début du protocole ({lance}) : DefiLlama a déjà des données non nulles "
                                           f"le {non_nul} ({nom}), avant la date déclarée"}
            premier = date.fromisoformat(periode["premier_jour"]) if periode.get("premier_jour") else None
            if (premier is None or not debut < premier <= lance + TOLERANCE_DEBUT * JOUR
                    or periode["jours_manquants"] != (premier - debut).days):
                continue
            retenues[nom][cle] = dict(periode, jours_manquants=0, premier_jour=str(debut))
            if nom == "Revenue" and n == 365:
                applique.update(premier_jour=str(max(premier, lance)), jours_a_zero=periode["jours_manquants"])
    return retenues, applique


def jours_acceptes(mesures, regle, fin):
    """Jours sans donnée isolés (règle du 29/12/2026) : 1 à 3 jours sur 365 où DefiLlama n'a publié ni revenus
    ni Holders Revenue, au milieu de la série (ni le premier ni le dernier jour de la fenêtre). Ce jour-là, chaque
    montant était entre 0 et la plus grosse valeur des 15 jours voisins, son plafond. On compare la part
    reversée la plus basse possible (revenus au plafond, rien de reversé) et la plus haute (montant reversé à son
    plafond, revenus égaux à ce montant ; 0 si les rachats de ces jours sont gardés, donc jamais comptés, ou si le
    montant est écrit à la main). Écart d'un point au plus : les jours sont acceptés, avec la part la plus basse.
    Sinon, la donnée reste manquante.
    Renvoie (mesures à utiliser, {dates, revenus_ajoutes, ecart}) ou (mesures, None)."""
    revenu, hr = mesures["Revenue"]["365j"], mesures["HoldersRevenue"]["365j"]
    trous, trous_hr = revenu.get("trous"), hr.get("trous")
    if (regle is None or not trous or not trous_hr or trous["dates"] != trous_hr["dates"]
            or revenu["premier_jour"] != str(fin - 364 * JOUR) or fin.isoformat() in trous["dates"]):
        return mesures, None
    retenues = {nom: dict(mesure) for nom, mesure in mesures.items()}
    for n in DUREES:
        for nom in ("Revenue", "HoldersRevenue"):
            periode = mesures[nom][f"{n}j"]
            if periode["jours_manquants"]:
                ajout = periode["trous"]["plafond"] if nom == "Revenue" else 0
                retenues[nom][f"{n}j"] = dict(periode, somme=periode["somme"] + ajout, jours_manquants=0)
    retenu = retenu_calcule(regle, retenues["HoldersRevenue"], fin)
    reverse, revenus = retenu["retenu_365j"], revenu_retenu(revenu["somme"], retenu, "365j")
    if reverse is None or revenus <= 0 or trous["plafond"] < 0:
        return mesures, None
    gardes = [g for g in regle.get("periodes_gardees", []) if "libelle" not in g]
    jamais_compte = regle["regle"] == "manuel" or all(
        any(g["du"] <= jour <= (g["au"] or jour) for g in gardes) for jour in trous["dates"])
    plafond = 0 if jamais_compte else max(0, trous_hr["plafond"])
    ecart = min(1, (reverse + plafond) / (revenus + plafond)) - min(1, reverse / (revenus + trous["plafond"]))
    if ecart > ECART_ACCEPTE:
        return mesures, None
    return retenues, {"dates": trous["dates"], "revenus_ajoutes": trous["plafond"], "ecart": ecart}


def mesures_absentes():
    """Mesures d'un projet sans slug DefiLlama : aucun jour de donnée, donc taux non calculables."""
    return {m: {f"{n}j": {"somme": None, "jours_manquants": n, "premier_jour": None} for n in DUREES} for m in MESURES}


def projets_a_calculer(fiches, reglages):
    """Fiches à calculer, dans l'ordre des réglages : [(identifiant, fiche, réglage)]. Chaque fiche du
    site doit avoir un réglage et chaque réglage une fiche : aucun projet n'est oublié sans bruit."""
    par_id = {f["id"]: f for f in fiches["fiches"]}
    projets = reglages.get("projets") if isinstance(reglages, dict) else None
    if (not isinstance(projets, dict) or set(reglages) - RACINE_REGLAGES
            or not all(isinstance(r, dict) for r in projets.values())):
        raise ValueError("pilote_v3_projets.json : un objet « projets » avec un objet de réglages par fiche est attendu")
    manquants = [i for i in par_id if i not in projets]
    inconnus = [i for i in projets if i not in par_id]
    if manquants or inconnus:
        raise ValueError(f"pilote_v3_projets.json : fiches sans réglage {manquants}, réglages sans fiche {inconnus}")
    for ident, r in projets.items():
        slug, comparaison, fichier = r.get("defillama", ""), r.get("comparaison", []), r.get("reconstitution")
        erreurs = []
        if set(r) - REGLAGES:
            erreurs.append(f"champs inconnus {sorted(set(r) - REGLAGES)}")
        if not (slug is None or isinstance(slug, str) and slug):
            erreurs.append("defillama : slug ou null attendu")
        if (not isinstance(comparaison, list) or not all(isinstance(s, str) and s for s in comparaison)
                or (comparaison and not slug) or slug in comparaison or len(set(comparaison)) != len(comparaison)):
            erreurs.append("comparaison : liste de slugs différents, sans le slug principal")
        if fichier is not None and not (isinstance(fichier, str) and fichier.endswith(".json")
                                        and Path(fichier).name == fichier):
            erreurs.append("reconstitution : nom d'un fichier .json de recherche/ attendu")
        if "lancement" in r and not date_sourcee(r["lancement"]):
            erreurs.append("lancement : {date (AAAA-MM-JJ), source (lien https officiel)} attendu")
        if "debut_circulation" in r and not debut_circulation_valide(r["debut_circulation"], r.get("lancement")):
            erreurs.append("debut_circulation : {date (AAAA-MM-JJ, après le lancement), source (lien https), "
                           "raison {fr, en}} attendu")
        if "debut_protocole" in r and not (slug and date_sourcee(r["debut_protocole"])):
            erreurs.append("debut_protocole : {date (AAAA-MM-JJ), source (lien https)} attendu, avec un slug DefiLlama")
        if "debut_circulation" in r and fichier is not None:
            erreurs.append("debut_circulation avec une circulation reconstituée : pas prévu")
        if erreurs:
            raise ValueError(f"pilote_v3_projets.json / {ident} : {' ; '.join(erreurs)}")
    return [(i, par_id[i], projets[i]) for i in projets]


def verifier_retenus(retenus, liste):
    """Règles des montants retenus (pilote_v3_retenu.json), contrôlées AVANT le téléchargement (environ
    20 minutes) pour qu'une faute de saisie n'arrête pas le calcul après coup. Seulement des fiches
    connues (une faute dans un identifiant laisserait sinon la fiche « à compléter » sans prévenir).
    Par fiche : regle = holders_revenue avec exclusions [{date, montant (positif ou null = à
    chiffrer), dans_holders_revenue (vrai ou faux), raison}] et, si le programme a commencé pendant la
    période, debut_programme {date, source} (aucune exclusion comptée dans le Holders Revenue avant
    cette date), et si des rachats comptés par DefiLlama sont gardés (ni brûlés ni distribués),
    periodes_gardees [{du, au (ou null), raison, source, libelle (facultatif), constate (facultatif)}] ; si une part d'un libellé de DefiLlama revient
    aux détenteurs d'un autre token, parts_exclues [{libelle, part, sur, raison, source}] ; si notre lecture on-chain montre un
    jour où DefiLlama a oublié des revenus, revenus_oublies [{date, montant à ajouter, raison, source}] ; ou regle = manuel avec date_fin et
    retenu_365j, retenu_90j, retenu_30j, exclu_365j (positifs ou null), et si des tiers paient aussi les
    détenteurs d'un autre token, revenus_exclus {365j, 90j, 30j, raison, source}. Pour les deux règles, si une source
    montre que DefiLlama ne compte qu'une partie des revenus ou des montants reversés :
    donnees_incompletes {donnee (revenus ou montants_reverses), raison, source}. Champs libres : statut,
    sources. Renvoie les règles par fiche."""
    projets = retenus.get("projets") if isinstance(retenus, dict) else None
    if not isinstance(projets, dict) or set(retenus) - RACINE_REGLAGES:
        raise ValueError("pilote_v3_retenu.json : un objet avec seulement « a_propos » et « projets » (la règle "
                         "de chaque fiche) est attendu")
    inconnus = sorted(set(projets) - {i for i, _, _ in liste})
    if inconnus:
        raise ValueError(f"pilote_v3_retenu.json : fiches inconnues {inconnus}")
    for ident, r in projets.items():
        ou = f"pilote_v3_retenu.json / {ident}"
        if not isinstance(r, dict) or r.get("regle") not in REGLES:
            raise ValueError(f"{ou} : regle {' ou '.join(REGLES)} attendue")
        if r["regle"] == "manuel":
            permis = {"regle", "date_fin", *MONTANTS_MANUELS, "revenus_exclus", "donnees_incompletes", "statut", "sources"}
            if "revenus_exclus" in r and not revenus_exclus_valides(r["revenus_exclus"]):
                raise ValueError(f"{ou} : revenus_exclus = {{365j, 90j, 30j (dollars), raison, source (lien https)}} attendu")
            if not (date_valide(r.get("date_fin")) and all(c in r and montant_ou_null(r[c]) for c in MONTANTS_MANUELS)):
                raise ValueError(f"{ou} : date_fin et {', '.join(MONTANTS_MANUELS)} attendus (nombre positif ou null)")
        else:
            permis = {"regle", "exclusions", "debut_programme", "periodes_gardees", "parts_exclues", "revenus_oublies", "donnees_incompletes", "statut", "sources"}
            if "revenus_oublies" in r and not revenus_oublies_valides(r["revenus_oublies"]):
                raise ValueError(f"{ou} : revenus_oublies = liste non vide de {{date, montant (positif), raison, source (lien "
                                 "https)}}, une date une seule fois, attendue")
            exclusions = r.get("exclusions")
            if not isinstance(exclusions, list) or not all(
                    isinstance(e, dict) and set(e) == EXCLUSION and date_valide(e["date"])
                    and montant_ou_null(e["montant"]) and isinstance(e["dans_holders_revenue"], bool)
                    and isinstance(e["raison"], str) and e["raison"].strip() for e in exclusions):
                raise ValueError(f"{ou} : exclusions = liste de {{{', '.join(sorted(EXCLUSION))}}} attendue")
            if "periodes_gardees" in r and not periodes_valides(r["periodes_gardees"]):
                raise ValueError(f"{ou} : periodes_gardees = liste non vide de {{du, au (date ou null), raison, "
                                 "source (lien https), libelle (facultatif), constate (facultatif)}}, dans l'ordre des dates et sans chevauchement, attendue")
            if "parts_exclues" in r and (not parts_valides(r["parts_exclues"]) or "periodes_gardees" in r
                                         or any(e["dans_holders_revenue"] for e in exclusions)):
                raise ValueError(f"{ou} : parts_exclues = liste non vide de {{libelle, part, sur (0 < part ≤ sur), raison, "
                                 "source (lien https)}, un libellé une seule fois, attendue ; pas avec periodes_gardees ni une "
                                 "exclusion comptée dans le Holders Revenue (un montant serait retiré deux fois)")
            doubles = [e["date"] for e in exclusions if e["dans_holders_revenue"] and any(
                g["du"] <= e["date"] and (g["au"] is None or e["date"] <= g["au"]) for g in r.get("periodes_gardees", []))]
            if doubles:
                raise ValueError(f"{ou} : exclusions comptées dans le Holders Revenue pendant une période gardée "
                                 f"({', '.join(doubles)}) : ces jours sont déjà retirés, le montant le serait deux fois")
            if "debut_programme" in r:
                if not date_sourcee(r["debut_programme"]):
                    raise ValueError(f"{ou} : debut_programme = {{date (AAAA-MM-JJ), source (lien https officiel)}} attendu")
                avant = [e["date"] for e in exclusions
                         if e["dans_holders_revenue"] and e["date"] < r["debut_programme"]["date"]]
                if avant:
                    raise ValueError(f"{ou} : exclusions comptées dans le Holders Revenue avant le début du "
                                     f"programme ({', '.join(avant)}) : impossible, DefiLlama n'a pas de donnée avant")
        if "donnees_incompletes" in r and not donnees_incompletes_valides(r["donnees_incompletes"]):
            raise ValueError(f"{ou} : donnees_incompletes = {{donnee ({' ou '.join(DONNEES_DECLARABLES)}), "
                             "raison (texte), source (lien https)} attendu")
        if set(r) - permis:
            raise ValueError(f"{ou} : champs inconnus {sorted(set(r) - permis)}")
    return projets


def periode_complete(periode, n, fin, lance, erreurs, manques):
    """Vrai si le Holders Revenue de la période de n jours est utilisable. Programme commencé dans la
    période (lance, date officielle) : DefiLlama doit commencer exactement ce jour-là, ou plus tôt avec
    des valeurs toutes à 0 jusqu'à ce jour (cas Aethir : série commencée en janvier, burns depuis
    novembre) ; sinon erreur de saisie. Ensuite, aucun jour ne doit manquer après le premier jour de
    données (sinon donnée manquante) ; les jours sans donnée d'avant comptent pour 0.
    Sans début de programme dans la période, chaque jour sans donnée est une donnée manquante."""
    debut = fin - (n - 1) * JOUR
    if lance is None or not debut < lance <= fin:
        if periode["jours_manquants"] or periode["somme"] is None:
            manques.append(f"Holders Revenue incomplet sur {n} j")
            return False
        return True
    if "premier_jour" not in periode:
        erreurs.append(f"début du programme : données DefiLlama téléchargées avant sa prise en charge (sur {n} j), "
                       "relancer python recherche/pilote_v3.py")
    elif periode["premier_jour"] is None or periode["premier_jour"] > lance.isoformat():
        erreurs.append(f"début du programme ({lance}) différent du premier jour de Holders Revenue chez DefiLlama "
                       f"({periode['premier_jour'] or 'aucun'}) sur {n} j")
    elif periode["premier_jour"] < lance.isoformat() and "premier_non_nul" not in periode:
        erreurs.append(f"début du programme : données DefiLlama téléchargées avant la prise en charge des jours à 0 "
                       f"(sur {n} j), relancer python recherche/pilote_v3.py")
    elif periode["premier_jour"] < lance.isoformat() and (periode["premier_non_nul"] or "9999") < lance.isoformat():
        erreurs.append(f"début du programme ({lance}) : DefiLlama a déjà un Holders Revenue non nul le "
                       f"{periode['premier_non_nul']} sur {n} j, avant la date déclarée")
    elif periode["jours_manquants"] != (date.fromisoformat(periode["premier_jour"]) - debut).days:
        manques.append(f"Holders Revenue : jours sans donnée après le début du programme ou des données "
                       f"({periode['premier_jour']}) sur {n} j")
    else:
        return True
    return False


def retenu_calcule(regle, hr, fin):
    """Montant retenu d'une fiche sur 365, 90 et 30 jours, d'après sa règle :
    - holders_revenue : Holders Revenue de DefiLlama de la période, moins les exclusions datées dans
      la période que DefiLlama a comptées dans ce Holders Revenue (dans_holders_revenue). Le montant
      exclu affiché à part (exclu_365j) = toutes les exclusions datées dans les 365 jours, comptées
      ou non par DefiLlama (null si l'une n'est pas encore chiffrée). Programme commencé pendant la
      période (debut_programme) : les jours sans donnée avant son début comptent pour 0, voir
      periode_complete() ; sa date est alors recopiée (debut_programme). Rachats gardés
      (periodes_gardees) : le Holders Revenue des jours de chaque période gardée est aussi retiré et
      compté dans le montant exclu ; il faut pour cela le Holders Revenue jour par jour (par_jour),
      téléchargé seulement pour les fiches qui ont des périodes gardées. Si la période nomme un libellé
      DefiLlama (libelle), seul le montant de ce libellé est retiré (ex. dYdX : rachats gardés, mais
      récompenses des stakers versées) ;
      Part versée aux détenteurs d'un autre token (parts_exclues) : une fraction du montant de chaque
      libellé DefiLlama indiqué est aussi retirée, sur chaque période (libelles, téléchargés seulement
      pour ces fiches). Revenus oubliés par DefiLlama (revenus_oublies) : ajoutés aux revenus de chaque période qui
      contient leur date, jamais au montant retenu ;
    - manuel : montants écrits à la main, valables seulement pour la fenêtre qui finit à date_fin.
    Sans règle, le montant reste vide (« à compléter »). Si le calcul est impossible, le montant reste
    vide et la raison est notée : « manque » pour une donnée manquante (Holders Revenue incomplet),
    « erreur » pour une saisie à corriger (exclusion à retirer non chiffrée, exclusions plus grandes
    que le Holders Revenue, somme des exclusions qui déborde, début du programme qui ne correspond pas
    aux données). Montants en dollars, en nombres à virgule comme les anciennes saisies ; aucun
    résultat infini n'est possible."""
    resultat = dict(VIDE, regle=regle)
    if regle is None:
        return resultat
    if regle["regle"] == "manuel":
        if regle["date_fin"] != fin.isoformat():
            return dict(resultat, erreur=f"montants manuels saisis pour la fenêtre finissant le {regle['date_fin']}, "
                                         f"à refaire pour celle du {fin.isoformat()}")
        return dict(resultat, **{c: None if regle[c] is None else float(regle[c]) for c in MONTANTS_MANUELS})

    def dans(n, liste="exclusions"):
        debut = fin - (n - 1) * JOUR  # mêmes jours que fenetre() : de fin − (n − 1) jours à fin
        return [e for e in regle[liste] if debut <= date.fromisoformat(e["date"]) <= fin]

    def total(exclusions):
        """Somme des montants, ou None si l'un n'est pas chiffré."""
        return None if any(e["montant"] is None for e in exclusions) else sum(e["montant"] for e in exclusions)

    programme = regle.get("debut_programme")
    lance = date.fromisoformat(programme["date"]) if programme else None
    if regle.get("revenus_oublies"):
        resultat["revenus_oublies"] = {f"{n}j": float(sum(e["montant"] for e in dans(n, "revenus_oublies"))) for n in DUREES}
    annee = dans(365)
    resultat["exclusions_365j"] = annee
    if lance and fin - 364 * JOUR < lance <= fin:
        resultat["debut_programme"] = lance.isoformat()
    erreurs, manques = [], []
    exclu = total(annee)
    if exclu is not None and fini(exclu):
        resultat["exclu_365j"] = float(exclu)
    elif exclu is not None:  # chaque montant est fini, mais leur somme déborde
        erreurs.append("somme des exclusions trop grande sur 365 j")
    gardes = periodes_gardees(regle, hr, fin, erreurs)
    if regle.get("periodes_gardees") and gardes is None:
        resultat["exclu_365j"] = None  # montant gardé inconnu sans le Holders Revenue jour par jour
    if gardes is not None:
        resultat["periodes_365j"] = gardes["365j"]
        if resultat["exclu_365j"] is not None:  # sinon : exclusion datée non chiffrée, ou somme qui déborde (déjà notée)
            resultat["exclu_365j"] = float(resultat["exclu_365j"] + math.fsum(g.get("constate", g["montant"]) for g in gardes["365j"]))
    parts = parts_exclues(regle, hr, erreurs)
    if regle.get("parts_exclues"):
        resultat["parts_365j"] = parts["365j"] if parts else []
        resultat["exclu_365j"] = (None if parts is None or resultat["exclu_365j"] is None
                                  else float(resultat["exclu_365j"] + math.fsum(x["montant"] for x in parts["365j"])))
    for n in DUREES:
        periode = hr[f"{n}j"]
        retire = total([e for e in dans(n) if e["dans_holders_revenue"]])
        if regle.get("periodes_gardees"):
            if gardes is None:
                continue
            retire = None if retire is None else retire + math.fsum(g["montant"] for g in gardes[f"{n}j"])
        if regle.get("parts_exclues"):
            if parts is None:
                continue
            retire = None if retire is None else retire + math.fsum(x["montant"] for x in parts[f"{n}j"])
        if not periode_complete(periode, n, fin, lance, erreurs, manques):
            continue
        if retire is None:
            erreurs.append(f"exclusion à retirer du Holders Revenue non chiffrée sur {n} j")
        elif not fini(retire) or retire - periode["somme"] > ARRONDI * max(1.0, abs(periode["somme"])):
            erreurs.append(f"exclusions plus grandes que le Holders Revenue sur {n} j")
        else:  # écart d'arrondi (mêmes jours additionnés dans un autre ordre) : retenu 0, jamais négatif
            resultat[f"retenu_{n}j"] = float(max(0.0, periode["somme"] - retire))
    if erreurs:
        resultat["erreur"] = " ; ".join(erreurs)
    if manques:
        resultat["manque"] = " ; ".join(manques)
    return resultat


def periodes_gardees(regle, hr, fin, erreurs):
    """Holders Revenue des jours gardés, par période de 365, 90 et 30 jours : {"365j": [{indice (rang
    dans periodes_gardees), du, au, montant, raison}], ...}, seulement pour les périodes qui touchent
    la fenêtre (du et au = premier et dernier jours comptés). Période avec « libelle » : montant de ce
    libellé seulement ; la somme de tous les libellés doit alors redonner le Holders Revenue. Période avec
    « constate » : tout le Holders Revenue des jours gardés est retiré du montant retenu (montant), mais
    c'est le montant vraiment dépensé (constate) qui est affiché comme racheté et gardé sur 365 jours.
    None s'il n'y a pas de période gardée, ou si le détail jour par jour manque ou est incohérent (erreur)."""
    periodes = regle.get("periodes_gardees")
    if not periodes:
        return None
    par_jour = hr.get("par_jour")
    if not isinstance(par_jour, dict):
        erreurs.append("périodes gardées : Holders Revenue jour par jour absent (données téléchargées avant "
                       "que la fiche ait des périodes gardées) : relancer python recherche/pilote_v3.py")
        return None
    detail = None
    if any("libelle" in g for g in periodes):
        libelles = hr.get("libelles")
        detail = libelles.get("par_jour") if isinstance(libelles, dict) else None
        if not isinstance(detail, dict):
            erreurs.append("périodes gardées : montants par libellé jour par jour absents (données téléchargées avant "
                           "que la période nomme un libellé) : relancer python recherche/pilote_v3.py")
            return None
        somme = hr["365j"]["somme"] or 0
        if abs(math.fsum(v for m in detail.values() for v in m.values()) - somme) > max(1, abs(somme)) * ECART_LIBELLES:
            erreurs.append("périodes gardées : la somme des libellés ne redonne pas le Holders Revenue sur 365 j")
            return None
        absents = sorted({g["libelle"] for g in periodes if "libelle" in g} - set(detail))
        if absents:
            erreurs.append(f"périodes gardées : libellé absent chez DefiLlama ({', '.join(absents)})")
            return None
        # libellé renommé en cours de période : ses rachats seraient comptés comme versés, sans que le total change
        limite = (fin - 60 * JOUR).isoformat()
        arretes = sorted({g["libelle"] for g in periodes if "libelle" in g and g["au"] is None
                          and max(detail[g["libelle"]]) < limite})
        if arretes:
            erreurs.append(f"périodes gardées : libellé absent depuis 60 jours, renommé ? ({', '.join(arretes)})")
            return None
    resultat = {}
    for n in DUREES:
        debut = fin - (n - 1) * JOUR
        liste = []
        for indice, g in enumerate(periodes):
            du = max(date.fromisoformat(g["du"]), debut)
            au = min(date.fromisoformat(g["au"]), fin) if g["au"] else fin
            if du > au:
                continue
            valeurs = detail[g["libelle"]] if "libelle" in g else par_jour
            montant = math.fsum(v for jour, v in valeurs.items() if du <= date.fromisoformat(jour) <= au)
            ligne = {"indice": indice, "du": du.isoformat(), "au": au.isoformat(),
                     "montant": float(montant), "raison": g["raison"]}
            if "constate" in g and n == 365:
                if len(periodes) > 1 or du != debut or au != fin:
                    erreurs.append("périodes gardées : un montant constaté couvre les 365 jours, il demande une seule "
                                   "période gardée, sur toute la fenêtre")
                if g["constate"]["date_fin"] != fin.isoformat():
                    erreurs.append(f"périodes gardées : montant constaté saisi pour la fenêtre finissant le "
                                   f"{g['constate']['date_fin']}, à refaire pour celle du {fin.isoformat()}")
                ligne["constate"] = float(g["constate"]["montant"])
            liste.append(ligne)
        resultat[f"{n}j"] = liste
    return resultat


def parts_exclues(regle, hr, erreurs):
    """Montants versés aux détenteurs d'un autre token, par période : {"365j": [{indice, libelle, montant}], ...}.
    None sans parts_exclues, ou si les libellés manquent, si leur somme ne redonne pas le Holders Revenue
    de la période ou si un libellé attendu est absent sur 365 jours (erreur)."""
    parts = regle.get("parts_exclues")
    if not parts:
        return None
    libelles = hr.get("libelles")
    if not isinstance(libelles, dict):
        erreurs.append("parts exclues : montants par libellé absents (données téléchargées avant que la fiche ait "
                       "des parts exclues) : relancer python recherche/pilote_v3.py")
        return None
    resultat = {}
    for n in DUREES:
        montants, somme = libelles[f"{n}j"], hr[f"{n}j"]["somme"] or 0
        if abs(math.fsum(montants.values()) - somme) > max(1, abs(somme)) * ECART_LIBELLES:
            erreurs.append(f"parts exclues : la somme des libellés ne redonne pas le Holders Revenue sur {n} j")
            return None
        absents = [e["libelle"] for e in parts if n == 365 and e["libelle"] not in montants]
        if absents:
            erreurs.append(f"parts exclues : libellé absent chez DefiLlama ({', '.join(absents)})")
            return None
        resultat[f"{n}j"] = [{"indice": i, "libelle": e["libelle"],
                              "montant": float(montants.get(e["libelle"], 0) * e["part"] / e["sur"])}
                             for i, e in enumerate(parts)]
    return resultat


def slugs(reglage):
    """Slugs DefiLlama à télécharger : le slug principal d'abord, puis ceux de comparaison."""
    return [reglage["defillama"], *reglage.get("comparaison", [])] if reglage["defillama"] else []


def telecharger(liste, fin, anomalies, journaliers=frozenset(), points=None, par_libelle=frozenset(),
                libelles_gardes=frozenset()):
    """Données DefiLlama et CoinGecko de chaque fiche (environ 20 minutes pour 38 fiches, surtout à
    cause des limites de CoinGecko). Une réponse de forme inattendue pour une fiche, ou une valeur non
    finie restée dans ses données, ne fait pas perdre les autres : l'erreur est notée et la fiche
    reste à retélécharger (non_telecharges)."""
    donnees = {}
    for rang, (ident, fiche, reglage) in enumerate(liste):
        print(f"[{rang + 1}/{len(liste)}] {ident}", flush=True)
        try:
            mesures = {slug: (llama(slug, fin, anomalies, par_jour=True) if ident in journaliers and rang_slug == 0
                              else llama(slug, fin, anomalies))
                       for rang_slug, slug in enumerate(slugs(reglage))}
            if ident in par_libelle or ident in libelles_gardes:
                mesures[reglage["defillama"]]["HoldersRevenue"]["libelles"] = (
                    libelles_llama(reglage["defillama"], fin, anomalies, par_jour=ident in libelles_gardes))
            if rang:
                time.sleep(6)
            choisi = reglage.get("debut_circulation")
            jour = date.fromisoformat(choisi["date"]) if choisi else None
            projet = {"defillama": mesures, "coingecko": circulation(fiche["gecko_id"], fin, anomalies, jour,
                                                                      (points or {}).get(fiche["gecko_id"], {}).get("jours"))}
            if not tout_fini(projet):
                raise ValueError("valeur non finie (NaN ou infini) dans les données reçues")
            donnees[ident] = projet
        except Exception as erreur:  # données externes de forme imprévue : on garde les autres fiches
            anomalies.append(f"{ident} — téléchargement interrompu ({type(erreur).__name__} : {erreur}) : "
                             "fiche à retélécharger")
    return donnees


def relire_revenus(ancien, liste, fin, anomalies, journaliers=frozenset(), par_libelle=frozenset()):
    """Fiches dont on relit seulement DefiLlama, sur la même fenêtre : {identifiant: {defillama, coingecko}}, avec la
    circulation CoinGecko déjà enregistrée (son API ne donne plus les premiers jours de la fenêtre). Un jour
    qui manque dans la nouvelle réponse alors qu'il existait avant : ValueError, rien n'est remplacé."""
    donnees = {}
    for ident, _, reglage in liste:
        avant = ancien["projets"][ident]
        mesures = {slug: llama(slug, fin, anomalies, par_jour=ident in journaliers and rang == 0)
                   for rang, slug in enumerate(slugs(reglage))}
        if ident in par_libelle:
            mesures[reglage["defillama"]]["HoldersRevenue"]["libelles"] = libelles_llama(reglage["defillama"], fin, anomalies)
        for slug, mesure in mesures.items():
            for nom in MESURES:
                for n in DUREES:
                    cle = f"{n}j"
                    if mesure[nom][cle]["jours_manquants"] > avant["defillama"][slug][nom][cle]["jours_manquants"]:
                        raise ValueError(f"{ident} / {nom} ({n} j) : jours absents de la nouvelle réponse de DefiLlama")
        donnees[ident] = {"defillama": mesures, "coingecko": avant["coingecko"]}
    if not tout_fini(donnees):
        raise ValueError("valeur non finie (NaN ou infini) dans les données reçues")
    return donnees


def donnees_enregistrees(ancien, liste):
    """Données d'un précédent téléchargement encore valables pour les réglages actuels : mêmes slugs
    DefiLlama et même identifiant CoinGecko. Les autres fiches sont à retélécharger."""
    donnees = {}
    for ident, fiche, reglage in liste:
        p = ancien["projets"].get(ident)
        if p and list(p["defillama"]) == slugs(reglage) and p["coingecko"]["url"] == url_coingecko(fiche["gecko_id"]):
            donnees[ident] = {"defillama": p["defillama"], "coingecko": p["coingecko"]}
    return donnees


def debut_attendu(c, date_fin, lance=None):
    """Premier jour d'une circulation reconstituée : celui que CoinGecko a utilisé, ou, si CoinGecko n'a
    aucune circulation au début (ex. PulseX), le premier jour théorique de la fenêtre (fin − 365 jours).
    Token lancé pendant la fenêtre (lance, date sourcée) : son premier jour chez CoinGecko, comme pour une
    série CoinGecko (depuis_lancement), au plus 3 jours après le lancement. Si CoinGecko commence plus tard
    (ex. Topaz, un mois après), le lendemain du lancement à 0 h UTC : la dilution se mesure depuis le premier
    jour du token, et notre lecture on-chain le permet. ValueError si CoinGecko n'a rien, ou commence avant."""
    if lance and lance > date.fromisoformat(date_fin) - 365 * JOUR:
        premier = date.fromisoformat(c["premier_jour"]) if c.get("premier_jour") else None
        if premier is None or premier < lance:
            raise ValueError(f"premier jour CoinGecko ({premier or 'aucun'}) absent ou avant le lancement ({lance})")
        return str(premier if premier <= lance + TOLERANCE_DEBUT * JOUR else lance + JOUR)
    if c.get("date_debut_utilisee") not in (None, "introuvable"):
        return c["date_debut_utilisee"]
    return str(date.fromisoformat(date_fin) - 365 * JOUR)


def lire_reconstitution(fichier, date_debut, date_fin):
    """Circulation reconstituée (ex. circulation_hyperliquid.json), contrôlée : même fenêtre que le
    pilote (début CoinGecko utilisé et fin), circulations positives, facteur = début ÷ fin (au plus 1),
    facteur prudent entre 0 et le facteur. Lève ValueError sinon."""
    r = lire(ICI / fichier)
    if not isinstance(r, dict):
        raise ValueError(f"{fichier} : objet JSON attendu, reçu {type(r).__name__}")
    if r.get("date_debut") != date_debut or r.get("date_fin") != date_fin:
        raise ValueError(f"{fichier} porte sur {r.get('date_debut')} → {r.get('date_fin')}, pas sur la fenêtre du "
                         f"pilote ({date_debut} → {date_fin}) : relancer son script, puis pilote_v3.py --recalculer")
    if not all(fini(r.get(k)) and r[k] > 0 for k in ("debut", "fin")):
        raise ValueError(f"{fichier} : circulation de début ou de fin manquante")
    if not all(fini(r.get(k)) and 0 < r[k] <= 1 for k in ("facteur_dilution", "facteur_dilution_prudent")):
        raise ValueError(f"{fichier} : facteur de dilution manquant")
    if abs(dilution(r["debut"], r["fin"]) - r["facteur_dilution"]) > TOLERANCE:
        raise ValueError(f"{fichier} : facteur incohérent avec début ÷ fin")
    if r["facteur_dilution_prudent"] > r["facteur_dilution"] + TOLERANCE:
        raise ValueError(f"{fichier} : facteur prudent plus élevé que l'estimation")
    if r.get("regle") not in (None, "coingecko"):
        raise ValueError(f"{fichier} : regle inconnue (coingecko, ou rien)")
    return {k: r[k] for k in ("date_debut", "date_fin", "debut", "fin", "facteur_dilution", "facteur_dilution_prudent",
                              "regle") if k in r}


def depuis_lancement(lance, c, date_fin):
    """Circulation d'un token lancé pendant la fenêtre (date officielle `lance`) : celle de son premier
    jour chez CoinGecko, qui doit tomber entre le lancement et 3 jours après. Des données avant le
    lancement contredisent la date déclarée (erreur) ; une série qui commence plus tard, ou qui manque
    le dernier jour, est une donnée manquante."""
    retenue = {"serie": "coingecko", "lancement": lance.isoformat(), "date_debut": None, "debut": None,
               "fin": c["circulation_fin"], "facteur_dilution": NC, "facteur_dilution_prudent": None}
    if "premier_jour" not in c:
        return dict(retenue, erreur="date de lancement : données CoinGecko téléchargées avant sa prise en charge, "
                                    "relancer python recherche/pilote_v3.py")
    premier = date.fromisoformat(c["premier_jour"]) if c["premier_jour"] else None
    manques = []
    if premier is None:
        manques.append("aucune circulation CoinGecko sur la période")
    elif premier < lance:
        return dict(retenue, erreur=f"CoinGecko a une circulation dès le {premier}, avant la date de lancement "
                                    f"déclarée ({lance}) : date à corriger")
    elif premier > lance + TOLERANCE_DEBUT * JOUR:
        manques.append(f"première circulation CoinGecko le {premier}, plus de {TOLERANCE_DEBUT} jours après "
                       f"le lancement ({lance})")
    if c["circulation_fin"] is None:
        manques.append(f"circulation CoinGecko absente le {date_fin}")
    if manques:
        return dict(retenue, manque=" ; ".join(manques))
    return dict(retenue, date_debut=str(premier), debut=c["circulation_premier_jour"],
                facteur_dilution=dilution(c["circulation_premier_jour"], c["circulation_fin"]))


def depuis_debut_choisi(jour, lance, c, date_fin):
    """Circulation mesurée à partir d'un jour choisi (debut_circulation, sourcé) : celle de ce jour-là
    chez CoinGecko. Le jour doit tomber dans la fenêtre ; une circulation absente ce jour-là ou le dernier
    jour est une donnée manquante."""
    fin = date.fromisoformat(date_fin)
    retenue = {"serie": "coingecko", "debut_circulation": jour, "date_debut": None, "debut": None,
               "fin": c["circulation_fin"], "facteur_dilution": NC, "facteur_dilution_prudent": None}
    if lance and lance > fin - 365 * JOUR:
        retenue = {"serie": "coingecko", "lancement": lance.isoformat(), **{k: v for k, v in retenue.items() if k != "serie"}}
    if not fin - 364 * JOUR < date.fromisoformat(jour) <= fin:
        return dict(retenue, erreur=f"debut_circulation ({jour}) hors de la période (après le premier jour, "
                                    f"au plus tard le {date_fin})")
    lu = c.get("circulation_jour")
    if not lu or lu.get("date") != jour:
        return dict(retenue, erreur="debut_circulation : données CoinGecko téléchargées sans ce jour, "
                                    "relancer python recherche/pilote_v3.py")
    manques = []
    if lu["valeur"] is None:
        manques.append(f"circulation CoinGecko absente le {jour} (début de mesure choisi)")
    if c["circulation_fin"] is None:
        manques.append(f"circulation CoinGecko absente le {date_fin}")
    if manques:
        return dict(retenue, manque=" ; ".join(manques))
    return dict(retenue, date_debut=jour, debut=lu["valeur"], facteur_dilution=dilution(lu["valeur"], c["circulation_fin"]))


def circulation_retenue(reglage, c, date_fin):
    """Circulation qui sert au facteur de dilution : série CoinGecko par défaut (depuis le premier jour
    du token s'il a été lancé pendant la fenêtre, voir depuis_lancement()), ou circulation
    reconstituée nommée dans les réglages. Un fichier absent ou incohérent n'arrête pas le pilote
    (le téléchargement serait perdu) : l'erreur est notée et la note devient non calculable. Une
    circulation CoinGecko introuvable au début ou à la fin est notée comme donnée manquante (manque)."""
    fichier = reglage.get("reconstitution")
    lancement = reglage.get("lancement")
    lance = date.fromisoformat(lancement["date"]) if lancement else None
    if not fichier:
        if reglage.get("debut_circulation"):
            return depuis_debut_choisi(reglage["debut_circulation"]["date"], lance, c, date_fin)
        if lance and lance > date.fromisoformat(date_fin) - 365 * JOUR:
            return depuis_lancement(lance, c, date_fin)
        retenue = {"serie": "coingecko", "date_debut": c["date_debut_utilisee"], "debut": c["circulation_debut"],
                   "fin": c["circulation_fin"], "facteur_dilution": c["facteur_dilution"],
                   "facteur_dilution_prudent": None}
        manques = []
        if c["circulation_debut"] is None:
            manques.append(f"circulation CoinGecko introuvable au début de la période (jusqu'à {TOLERANCE_DEBUT} jours après)")
        if c["circulation_fin"] is None:
            manques.append(f"circulation CoinGecko absente le {date_fin}")
        return dict(retenue, manque=" ; ".join(manques)) if manques else retenue
    try:
        r = lire_reconstitution(fichier, debut_attendu(c, date_fin, lance), date_fin)
    except (OSError, ValueError) as erreur:
        return {"serie": fichier, "erreur": str(erreur), "facteur_dilution": NC}
    jeune = {"lancement": lance.isoformat()} if lance and lance > date.fromisoformat(date_fin) - 365 * JOUR else {}
    return {"serie": fichier, **jeune, **{k: r[k] for k in ("date_debut", "debut", "fin", "facteur_dilution",
                                                    "facteur_dilution_prudent", "regle") if k in r}}


def calculer(donnees, liste, retenus, fin):
    projets = {}
    for ident, fiche, reglage in liste:
        if ident not in donnees:
            continue
        d = donnees[ident]
        slug = reglage["defillama"]
        retenue = circulation_retenue(reglage, d["coingecko"], fin.isoformat())
        facteur = retenue["facteur_dilution"]
        mesures, protocole = depuis_debut_protocole(d["defillama"][slug] if slug else mesures_absentes(), reglage, fin)
        mesures, acceptes = jours_acceptes(mesures, retenus.get(ident), fin)
        retenu = retenu_calcule(retenus.get(ident), mesures["HoldersRevenue"], fin)
        projets[ident] = {
            "nom": fiche["nom"], "slug": slug, "gecko_id": fiche["gecko_id"], "score_v2": fiche.get("score"),
            "defillama": d["defillama"], "coingecko": d["coingecko"], "circulation_retenue": retenue,
            "retenu": retenu, **calculs(mesures, retenu, facteur),
        }
        if protocole:
            projets[ident]["debut_protocole"] = protocole
        if acceptes:
            projets[ident]["jours_acceptes"] = acceptes
        comparaisons = {}
        for autre in reglage.get("comparaison", []):
            resultat = calculs(d["defillama"][autre], VIDE, facteur)
            comparaisons[autre] = {k: v for k, v in resultat.items()
                                   if k.startswith(("taux_HR", "part_frais")) or k == "score_E2_brut"}
        if comparaisons:
            projets[ident]["comparaisons"] = comparaisons
    return projets


def rangs_parmi(valeurs):
    return {i: 1 + sum(w > v for w in valeurs.values()) for i, v in valeurs.items()}


def classement(projets):
    """Rangs parmi les projets chiffrés ; les autres gardent leur mention (non calculable, à compléter).
    Les changements de rang se comptent sur les projets chiffrés dans les deux colonnes."""
    rangs = {}
    for cle in COLONNES:
        chiffres = rangs_parmi({i: p[cle] for i, p in projets.items() if nombre(p[cle])})
        rangs[cle] = {i: chiffres.get(i, p[cle]) for i, p in projets.items()}
    changements = {}
    for a, b in (("score_v2", "score_E2_brut"), ("score_E2_brut", "score_E21")):
        communs = [i for i, p in projets.items() if nombre(p[a]) and nombre(p[b])]
        avant = rangs_parmi({i: projets[i][a] for i in communs})
        apres = rangs_parmi({i: projets[i][b] for i in communs})
        changements[f"{a} → {b}"] = {"projets_compares": len(communs),
                                     "changements": sum(avant[i] != apres[i] for i in communs)}
    return rangs, changements


def rapport_complet(donnees, liste, retenus, fin, date_calcul, date_recalcul, anomalies):
    projets = calculer(donnees, liste, retenus, fin)
    rangs, changements = classement(projets)
    return {"date_calcul": date_calcul, "date_recalcul": date_recalcul, "date_fin": fin.isoformat(),
            "date_debut_circulation": (fin - 365 * JOUR).isoformat(), "projets": projets,
            "non_telecharges": [i for i, _, _ in liste if i not in projets],
            "rangs": rangs, "changements": changements, "anomalies": anomalies}


def provisoire(donnees, fin, date_calcul, anomalies):
    """Téléchargement seul, enregistré AVANT le calcul, au format lu par recalculer() : si le calcul ou
    l'écriture des résultats échouait, les environ 20 minutes de téléchargement ne seraient pas perdues."""
    return {"provisoire": "téléchargement enregistré avant le calcul : lancer python recherche/pilote_v3.py --recalculer",
            "date_calcul": date_calcul, "date_recalcul": None, "date_fin": fin.isoformat(),
            "projets": donnees, "anomalies": anomalies}


def recalculer(ancien, liste, retenus, date_recalcul):
    """Même calcul qu'après un téléchargement, avec les données déjà téléchargées (aucun appel réseau)."""
    return rapport_complet(donnees_enregistrees(ancien, liste), liste, retenus, date.fromisoformat(ancien["date_fin"]),
                           ancien["date_calcul"], date_recalcul, ancien["anomalies"])


def afficher(v, pourcent=False):
    if v is None:
        return "—"
    if isinstance(v, str):
        return v
    return f"{v:.1%}" if pourcent else f"{v:,.1f}".replace(",", " ")


def facteur_txt(v):
    """Facteur de dilution à 4 décimales (0.9997 ne doit pas s'afficher 1.0)."""
    return f"{v:.4f}" if nombre(v) else afficher(v)


def lignes_retenu(retenu):
    """Règle du montant retenu, exclusions et erreur éventuelle, pour le rapport."""
    regle = retenu["regle"]
    if regle is None:
        lignes = ["", "Montant retenu — à compléter (pas de règle dans pilote_v3_retenu.json)"]
    elif regle["regle"] == "manuel":
        lignes = ["", f"Montant retenu — écrit à la main pour la fenêtre finissant le {regle['date_fin']}"]
        if regle.get("revenus_exclus"):
            e = regle["revenus_exclus"]
            lignes.extend(["", f"Retiré aussi des revenus — {afficher(e['365j'])} $ sur 365 j, {afficher(e['90j'])} $ sur "
                               f"90 j, {afficher(e['30j'])} $ sur 30 j : {e['raison']} · source : {e['source']}"])
    else:
        lignes = ["", "Montant retenu — Holders Revenue de DefiLlama, moins les exclusions qu'il contient"]
        for e in regle.get("revenus_oublies", []):
            lignes.extend(["", f"Ajouté aux revenus — {afficher(e['montant'])} $ le {e['date']} : {e['raison']} · source : {e['source']}"])
        if "debut_programme" in regle:
            effet = ("jours sans donnée avant cette date comptés pour 0" if retenu.get("debut_programme")
                     else "avant la période, sans effet")
            lignes.extend(["", f"Début du programme — {regle['debut_programme']['date']} ({effet}) · "
                               f"source : {regle['debut_programme']['source']}"])
        if regle["exclusions"]:
            lignes.append("")
        for e in regle["exclusions"]:
            effet = "retirée du Holders Revenue" if e["dans_holders_revenue"] else "hors Holders Revenue, affichée à part"
            dedans = "dans les 365 j" if e in retenu.get("exclusions_365j", []) else "hors des 365 j"
            lignes.append(f"- {e['date']} — {afficher(e['montant'])} $ ({effet} ; {dedans}) : {e['raison']}")
        if regle.get("periodes_gardees"):
            lignes.extend(["", "Rachats gardés (Holders Revenue retiré jour par jour) :"])
            comptes = {c["indice"]: c for c in retenu.get("periodes_365j", [])}
            for indice, g in enumerate(regle["periodes_gardees"]):
                vu = comptes.get(indice)
                montant = f"{afficher(vu['montant'])} $ du {vu['du']} au {vu['au']}" if vu else "hors des 365 j"
                if vu and "constate" in vu:
                    montant += f" ; vraiment dépensé sur 365 j : {afficher(vu['constate'])} $ ({g['constate']['raison']} · source : {g['constate']['source']})"
                seul = f" (libellé « {g['libelle']} » seulement)" if "libelle" in g else ""
                lignes.append(f"- du {g['du']} au {g['au'] or 'fin de la fenêtre'}{seul} — {montant} : {g['raison']} · "
                              f"source : {g['source']}")
        if regle.get("parts_exclues"):
            lignes.extend(["", "Part versée aux détenteurs d'un autre token (retirée du Holders Revenue) :"])
            montants = {x["indice"]: x["montant"] for x in retenu.get("parts_365j", [])}
            for indice, e in enumerate(regle["parts_exclues"]):
                lignes.append(f"- {afficher(e['part'])} sur {afficher(e['sur'])} de « {e['libelle']} » — "
                              f"{afficher(montants.get(indice))} $ sur 365 j : {e['raison']} · source : {e['source']}")
    incompletes = (regle or {}).get("donnees_incompletes")
    if incompletes:
        lignes.extend(["", f"Donnée déclarée incomplète ({incompletes['donnee']}, projet hors notation) — "
                           f"{incompletes['raison']} · source : {incompletes['source']}"])
    if retenu.get("erreur"):
        lignes.extend(["", f"Montant retenu — erreur : {retenu['erreur']}"])
    if retenu.get("manque"):
        lignes.extend(["", f"Montant retenu — donnée manquante : {retenu['manque']}"])
    return lignes


def markdown(rapport):
    lignes = ["# Pilote E2.1", "",
              f"Fin incluse (UTC) — {rapport['date_fin']} · Téléchargé le {rapport['date_calcul'][:16]} UTC", ""]
    for ident, p in rapport["projets"].items():
        c, r = p["coingecko"], p["circulation_retenue"]
        lignes.extend([f"## {p['nom']}", "",
                       f"Circulation CoinGecko ({c['date_debut_utilisee']}) — {afficher(c['circulation_debut'])} → "
                       f"{afficher(c['circulation_fin'])} · Dilution — {facteur_txt(c['facteur_dilution'])}"])
        if r.get("debut_circulation"):
            lignes.append(f"\nCirculation mesurée à partir du {r['debut_circulation']} (début choisi, voir réglages) — "
                          f"{afficher(r['debut'])} → {afficher(r['fin'])} · Dilution — {facteur_txt(r['facteur_dilution'])}")
        elif r.get("lancement"):
            lignes.append(f"\nToken lancé le {r['lancement']} : circulation retenue depuis son premier jour chez "
                          f"CoinGecko ({r['date_debut'] or '—'}) — {afficher(r['debut'])} → {afficher(r['fin'])} · "
                          f"Dilution — {facteur_txt(r['facteur_dilution'])}")
        if r["serie"] != "coingecko" and "erreur" in r:
            lignes.append(f"\nCirculation retenue ({r['serie']}) — erreur : {r['erreur']}")
        elif r["serie"] != "coingecko":
            lignes.append(f"\nCirculation retenue ({r['serie']}, {r['date_debut']}) — {afficher(r['debut'])} → "
                          f"{afficher(r['fin'])} · Dilution — {facteur_txt(r['facteur_dilution'])} (prudent — "
                          f"{facteur_txt(r['facteur_dilution_prudent'])}) · CoinGecko sert de contrôle")
        elif "erreur" in r:
            lignes.append(f"\nCirculation retenue — erreur : {r['erreur']}")
        if "manque" in r:
            lignes.append(f"\nCirculation retenue — donnée manquante : {r['manque']}")
        if c.get("points_ajoutes"):
            lignes.append(f"\nPoints CoinGecko relevés à la main (circulation_points.json) — {', '.join(c['points_ajoutes'])}")
        if p.get("debut_protocole"):
            d = p["debut_protocole"]
            effet = d.get("erreur") and f"erreur : {d['erreur']}" or (
                f"premières données DefiLlama le {d['premier_jour']}, {d['jours_a_zero']} jours d'avant comptés pour 0"
                if d["premier_jour"] else "sans effet sur les revenus des 365 jours")
            lignes.append(f"\nProtocole lancé le {d['date']} — {effet}")
        if p.get("jours_acceptes"):
            j = p["jours_acceptes"]
            lignes.append(f"\nJours sans donnée acceptés — {', '.join(j['dates'])} : {afficher(j['revenus_ajoutes'])} $ de "
                          f"revenus ajoutés et rien de reversé (écart possible sur la part reversée : {j['ecart']:.2%})")
        if not p["defillama"]:
            lignes.extend(["", "Pas de slug DefiLlama : revenus non calculables.", ""])
            continue
        lignes.extend(["", "| Slug | Jours | Fees ($) | Revenue ($) | HR ($) | Part des frais conservée | Taux HR | Retenu ($) | Taux retenu |",
                       "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for slug, mesures in p["defillama"].items():
            stats = p if slug == p["slug"] else p["comparaisons"][slug]
            for n in DUREES:
                cle = f"{n}j"
                valeurs = [afficher(mesures[m][cle]["somme"]) for m in MESURES]
                valeurs.extend([afficher(stats[f"part_frais_{cle}"], True),
                                afficher(stats[f"taux_HR_{cle}"], True),
                                afficher(p["retenu"][f"retenu_{cle}"]) if slug == p["slug"] else "—",
                                afficher(stats.get(f"taux_retenu_{cle}"), True)])
                periode = "30 (actuel)" if n == 30 else str(n)
                lignes.append("| " + " | ".join([slug, periode, *valeurs]) + " |")
        for autre, stats in p.get("comparaisons", {}).items():
            lignes.append(f"\nE2 brut de {autre} (comparaison) — {afficher(stats['score_E2_brut'])}")
        lignes.extend(lignes_retenu(p["retenu"]))
        lignes.append("")
    lignes.extend(["## Classement", "",
                   "Rangs parmi les projets chiffrés dans chaque colonne.", "",
                   "| Projet | v2 | Rang | E2 brut | Rang | E2.1 | Rang |",
                   "|---|---:|---:|---:|---:|---:|---:|"])
    for ident, p in rapport["projets"].items():
        ligne = [p["nom"]]
        for cle, rang in rapport["rangs"].items():
            ligne.extend([afficher(p[cle]), "—" if rang[ident] is None else str(rang[ident])])
        lignes.append("| " + " | ".join(ligne) + " |")
    lignes.append("")
    for comparaison, compte in rapport["changements"].items():
        lignes.append(f"- Changements de rang {comparaison} — {compte['changements']} "
                      f"(sur {compte['projets_compares']} projets chiffrés dans les deux colonnes)")
    lignes.extend(["", "## Sauts sur 1 jour", "",
                   "Chaque fenêtre de 7 ou 30 jours compte pour chaque saut inclus, bornes comprises.", "",
                   "| Projet | Date UTC | Veille | Jour même | Variation | Alertes 7 j | Alertes 30 j |",
                   "|---|---|---:|---:|---:|---:|---:|"])
    for p in rapport["projets"].values():
        for a in p["coingecko"]["evenements"]:
            lignes.append(f"| {p['nom']} | {a['date']} | {a['avant']:,.2f} | {a['apres']:,.2f} | "
                          f"{a['variation_pct']:+.2f} % | {a['alertes_7j']} | {a['alertes_30j']} |")
    lignes.extend(["", "## Dérives lentes", "",
                   "Fenêtres sans saut qui se chevauchent. Variation la plus forte en valeur absolue.", "",
                   "| Projet | Première alerte | Dernière alerte | Variation | Alertes |",
                   "|---|---|---|---:|---:|"])
    for p in rapport["projets"].values():
        for d in p["coingecko"]["derives_lentes"]:
            lignes.append(f"| {p['nom']} | {d['premiere_alerte']} | {d['derniere_alerte']} | "
                          f"{d['variation_pct']:+.2f} % | {d['nombre_alertes']} |")
    lignes.extend(["", "## Anomalies", ""])
    lignes.extend(f"- {a}" for a in rapport["anomalies"])
    for p in rapport["projets"].values():
        if "erreur" in p["circulation_retenue"]:
            lignes.append(f"- {p['nom']} / circulation retenue — {p['circulation_retenue']['erreur']}")
        if "manque" in p["circulation_retenue"]:
            lignes.append(f"- {p['nom']} / circulation retenue — donnée manquante : {p['circulation_retenue']['manque']}")
        if p["retenu"].get("erreur"):
            lignes.append(f"- {p['nom']} / montant retenu — {p['retenu']['erreur']}")
        if p["retenu"].get("manque"):
            lignes.append(f"- {p['nom']} / montant retenu — donnée manquante : {p['retenu']['manque']}")
    if rapport["non_telecharges"]:
        lignes.append("- Pas de données téléchargées valables pour les réglages actuels (lancer python "
                      f"recherche/pilote_v3.py) — {', '.join(rapport['non_telecharges'])}")
    return "\n".join(lignes) + "\n"


def lire(chemin):
    return json.loads(chemin.read_text(encoding="utf-8"))


def texte_json(objet):
    return json.dumps(objet, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def ecrire(rapport):
    # newline="\n" : mêmes fins de ligne sous Windows
    RESULTATS.write_text(texte_json(rapport), encoding="utf-8", newline="\n")
    RAPPORT.write_text(markdown(rapport), encoding="utf-8", newline="\n")


def a_jour(liste, retenus):
    """Les résultats enregistrés sont-ils ceux que donne le calcul avec le code et les entrées
    d'aujourd'hui ? Compare le JSON et le rapport, sans réseau."""
    ancien = lire(RESULTATS)
    rapport = recalculer(ancien, liste, retenus, ancien.get("date_recalcul"))
    return (RESULTATS.read_text(encoding="utf-8") == texte_json(rapport)
            and RAPPORT.read_text(encoding="utf-8") == markdown(rapport))


def main(arguments):
    liste = projets_a_calculer(lire(RACINE / "fiches.json"), lire(ICI / "pilote_v3_projets.json"))
    retenus = verifier_retenus(lire(ICI / "pilote_v3_retenu.json"), liste)
    if "--verifier" in arguments:
        if a_jour(liste, retenus):
            print("pilote_v3_resultats.json et .md sont à jour.")
            return 0
        print("Résultats du pilote pas à jour : lancer python recherche/pilote_v3.py --recalculer")
        return 1
    instant = datetime.now(timezone.utc)
    if "--ajouter" in arguments:
        ancien = lire(RESULTATS)
        voulus = arguments[arguments.index("--ajouter") + 1:]
        inconnus = sorted(set(voulus) - {i for i, _, _ in liste})
        if not voulus or inconnus:
            print(f"--ajouter : identifiants de fiches attendus (inconnus : {', '.join(inconnus) or 'aucun'})")
            return 1
        fin, anomalies = date.fromisoformat(ancien["date_fin"]), []
        journaliers = frozenset(i for i, r in retenus.items() if r.get("periodes_gardees"))
        par_libelle = frozenset(i for i, r in retenus.items() if r.get("parts_exclues"))
        libelles_gardes = frozenset(i for i, r in retenus.items() if any("libelle" in g for g in r.get("periodes_gardees", [])))
        donnees = telecharger([l for l in liste if l[0] in voulus], fin, anomalies, journaliers, lire_points(), par_libelle,
                              libelles_gardes)
        if set(donnees) != set(voulus):
            print("Téléchargement incomplet : résultats précédents gardés. Anomalies :", *anomalies[:10], sep="\n- ")
            return 1
        ancien["projets"].update(donnees)
        # Fiche déjà ajoutée : ses anciennes lignes sont remplacées, pas empilées.
        ancien["anomalies"] = [a for a in ancien["anomalies"] if not any(
            a.startswith(f"{i} — fiche téléchargée après") for i in voulus)] + [f"{i} — fiche téléchargée après les autres, le {instant.date()}, sur la même fenêtre"
                                for i in voulus] + anomalies
        rapport = recalculer(ancien, liste, retenus, instant.isoformat())
    elif "--revenus" in arguments:
        ancien = lire(RESULTATS)
        voulus = arguments[arguments.index("--revenus") + 1:]
        connus = {i for i, _, reglage in liste if reglage["defillama"] and i in ancien["projets"]}
        if not voulus or set(voulus) - connus:
            print("--revenus : identifiants de fiches déjà téléchargées et suivies par DefiLlama attendus (refusés : "
                  f"{', '.join(sorted(set(voulus) - connus)) or 'aucun'})")
            return 1
        fin, anomalies = date.fromisoformat(ancien["date_fin"]), []
        try:
            donnees = relire_revenus(ancien, [l for l in liste if l[0] in voulus], fin, anomalies,
                                     frozenset(i for i, r in retenus.items() if r.get("periodes_gardees")),
                                     frozenset(i for i, r in retenus.items() if r.get("parts_exclues")))
        except ValueError as erreur:
            print(f"Lecture incomplète : résultats précédents gardés. {erreur}")
            return 1
        for i in voulus:  # montant déjà corrigé par DefiLlama = retiré deux fois
            if any(e["dans_holders_revenue"] for e in retenus.get(i, {}).get("exclusions", [])):
                print(f"ATTENTION {i} : des exclusions sont retirées du Holders Revenue ; vérifier que DefiLlama ne les a "
                      "pas déjà retirées de ses chiffres révisés (pilote_v3_retenu.json)")
        ancien["projets"].update(donnees)
        ancien["anomalies"] = [a for a in ancien["anomalies"] if not any(
            a.startswith(f"{i} — montants DefiLlama relus") for i in voulus)] + [
            f"{i} — montants DefiLlama relus le {instant.date()}, sur la même fenêtre (chiffres révisés)" for i in voulus] + anomalies
        rapport = recalculer(ancien, liste, retenus, instant.isoformat())
    elif "--recalculer" in arguments:
        rapport = recalculer(lire(RESULTATS), liste, retenus, instant.isoformat())
    else:
        fin = instant.date() - JOUR
        anomalies = []
        journaliers = frozenset(i for i, r in retenus.items() if r.get("periodes_gardees"))
        par_libelle = frozenset(i for i, r in retenus.items() if r.get("parts_exclues"))
        libelles_gardes = frozenset(i for i, r in retenus.items() if any("libelle" in g for g in r.get("periodes_gardees", [])))
        donnees = telecharger(liste, fin, anomalies, journaliers, lire_points(), par_libelle,
                              libelles_gardes)
        if not donnees:  # réseau coupé par exemple : on ne remplace pas les résultats déjà enregistrés
            print("Aucune fiche téléchargée : résultats précédents gardés. Anomalies :", *anomalies[:10], sep="\n- ")
            return 1
        RESULTATS.write_text(texte_json(provisoire(donnees, fin, instant.isoformat(), anomalies)),
                             encoding="utf-8", newline="\n")
        rapport = rapport_complet(donnees, liste, retenus, fin, instant.isoformat(), None, anomalies)
    ecrire(rapport)
    for ident, p in rapport["projets"].items():
        print(f"{ident:24} E2.1 {afficher(p['score_E21']):>14}   E2 brut {afficher(p['score_E2_brut'])}")
    if rapport["non_telecharges"]:
        print(f"Pas de données téléchargées : {', '.join(rapport['non_telecharges'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
