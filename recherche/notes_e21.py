"""Génère notes_e21.json, le fichier lu par index.html pour afficher la grille E2.1.

Aucune requête réseau. Entrées :
- recherche/pilote_v3_resultats.json : revenus DefiLlama, montants retenus, taux, sauts de la série
  CoinGecko et circulation retenue pour le facteur de dilution (série CoinGecko, ou circulation
  reconstituée nommée dans recherche/pilote_v3_projets.json), calculés par pilote_v3.py ;
- recherche/pilote_v3_retenu.json : règles des montants retenus (doivent être celles utilisées par
  pilote_v3_resultats.json, sinon relancer pilote_v3.py --recalculer) ;
- recherche/pilote_v3_projets.json : réglages (slug, circulation reconstituée, date de lancement), qui
  doivent eux aussi être ceux du calcul : la circulation retenue est recalculée et comparée ;
- les fichiers de circulation reconstituée (ex. recherche/circulation_hyperliquid.json), relus pour
  vérifier qu'ils n'ont pas changé depuis le calcul du pilote ;
- recherche/notes_e21_saisie.json : ce qui est établi à la main pour chaque projet (source de
  la circulation, sauts expliqués ou non, textes bilingues, sources, date de vérification) ;
- fiches.json : identifiants des projets du site.

Règles appliquées (grille E2.1) :
- score = part des revenus retenue sur 365 jours × facteur de dilution : repris de
  pilote_v3_resultats.json, après contrôle de cohérence ;
- statut « note » si la circulation vient de notre outil ou d'une API officielle,
  « en_verification » si elle vient de CoinGecko ;
- rachats gardés sans rien de compté (décision du 16/12/2026) : si le montant retenu sur 365 jours vaut
  0 et que des rachats ont été gardés pendant ces 365 jours (montant gardé > 0), le projet prend le
  statut « rachats_gardes » : pas de note affichée (score null), le calcul ne change pas ; le montant
  gardé (garde_usd ; celui d'une source, « constate », si DefiLlama ne fait que l'estimer) et le bloc
  « qui peut retirer » (garde, obligatoire) sont affichés. Un projet
  partiellement gardé (montant retenu > 0) garde sa note ;
- quand la série CoinGecko sert au facteur de dilution, chacun de ses sauts détectés par le pilote
  doit être déclaré dans la saisie, expliqué ou non (sinon arrêt) ;
- règle de transition (règle 7) : s'il reste des sauts de circulation non expliqués, la note
  est recalculée sans les hausses non expliquées, puis sans les baisses non expliquées ; si
  les deux notes, arrondies au dixième comme sur le site, diffèrent, le projet passe
  « hors_notation » avec la fourchette. Si les hausses non expliquées dépassent l'offre de fin (offre
  nulle ou négative une fois retirées), la borne « sans les hausses » ne mesure plus aucune dilution :
  elle prend le facteur 1, le plafond de la grille (fin_sans_hausses = null) ;
- sauts communs (décision du 28/12/2026) : aux dates de SAUTS_COMMUNS, la circulation CoinGecko de tokens
  sans lien entre eux saute puis revient (preuve : recherche/sauts_communs.json). Un tel aller-retour est
  déclaré expliqué ("commun": true dans la saisie) si son solde fait moins de SOLDE_COMMUN_MAX % de la
  circulation d'avant, et seulement dans ce cas ; la règle est la même pour tous : ne pas le déclarer ainsi
  arrête le script. Au-delà du seuil, il reste non expliqué ;
- circulation reconstituée : source api_officielle (API du projet) ou outil (notre lecture on-chain,
  ex. offre totale non créable de PulseX), pas de sauts CoinGecko, et la note doit
  prendre le facteur prudent (borne la moins favorable) s'il change la note au dixième ;
- donnée manquante d'après le pilote (revenus du protocole, montant reversé ou circulation, dans cet
  ordre) : « hors_notation » avec ce motif, sans note ni fourchette ; la raison est écrite à la main
  (champ hors_notation de la saisie). Le motif vient des données, jamais d'un choix : une raison
  écrite alors que rien ne manque, ou une donnée manquante sans raison écrite, arrête le script.
  Une donnée compte aussi comme manquante quand une source montre que DefiLlama n'en compte qu'une
  partie (donnees_incompletes dans pilote_v3_retenu.json : revenus ou montants reversés, raison,
  source) ; cette source doit figurer dans les sources de la saisie, pour être visible sur le site ;
- token lancé pendant la période (date sourcée dans pilote_v3_projets.json) : dilution mesurée depuis
  son premier jour (calculée par le pilote), champ jeunesse pour le badge « Moins d'un an » ;
- début de mesure de la circulation choisi (debut_circulation dans pilote_v3_projets.json : date,
  raison {fr, en}, source ; ex. premier chiffre fiable après une correction de CoinGecko) : dilution
  mesurée depuis ce jour (calculée par le pilote), sauts de ce jour ou d'avant sans effet donc non
  déclarés, raison et source affichées (circulation.debut_choisi) ;
- programme commencé pendant la période (date sourcée dans pilote_v3_retenu.json, premier jour de DefiLlama ou précédée de jours à 0) : montant reversé
  compté 0 avant cette date (calculé par le pilote), date affichée (champ debut_programme) ;
- protocole lancé pendant la période (debut_protocole dans pilote_v3_projets.json, date sourcée) : revenus
  et montants reversés comptés 0 avant ses premières données DefiLlama, au plus 3 jours après le lancement
  (calculé par le pilote), date affichée (champ debut_protocole) ;
- jours sans donnée isolés (règle du 29/12/2026, la même pour tous, calculée par le pilote : jours_acceptes()) :
  jusqu'à 3 jours sans donnée DefiLlama sur 365 ne bloquent plus la note s'ils ne peuvent pas changer la
  part reversée de plus d'un point ; ils sont comptés au désavantage du projet (revenus du plus gros des 15
  jours voisins, rien de reversé). Les jours et le montant ajouté sont affichés (champ jours_sans_donnee) ;
- rachats gardés (réserve, trésorerie…) : champ garde de la saisie, facultatif, recopié tel quel après
  contrôle du format : pour chaque adresse, qui peut retirer les tokens, délai, rôle de contournement,
  verrou (code, declaration ou aucun), date de vérification et sources. Obligatoire quand une période
  de rachats gardés tombe dans les 365 jours (periodes_gardees de pilote_v3_retenu.json).

Format de notes_e21.json :
{"grille": "E2.1", "publie": bool, "maj": date, "date_debut": date, "date_fin": date,
 "notes": {id de fiche: {"statut", "motif" (null, sauts, revenus, montants_reverses ou circulation),
   "score" (ou null), "fourchette" ([min, max] si motif = sauts, sinon null),
   "motif_detail" ({fr, en} si une donnée manque, sinon null),
   "taux", "facteur_dilution", "revenus_usd", "retenu_usd" ({"365j", "90j", "30j"}),
   "exclu_usd" (ou null), "garde_usd" (rachats gardés sur 365 jours, inclus dans exclu_usd ; null
   s'il n'y a pas de période gardée), "raison_exclusion" ({fr, en} ou null), "debut_programme" (date ou null),
   "debut_protocole" (null ou {"date", "premier_jour" = premières données de DefiLlama}),
   "jours_sans_donnee" (null ou {"dates", "revenus_ajoutes" = dollars ajoutés aux revenus sur 365 j}),
   "jeunesse" ({"lancement", "depuis", "jours"} ou null), "mecanisme" ({fr, en}),
   "garde" (null ou [{"adresse", "chaine", "lien", "contrat", "qui_peut_retirer", "delai" ({fr, en}),
     "contournement" ({fr, en} ou null), "verrou", "verifie_le", "sources"}]),
   "circulation": {"source", "date_debut", "debut", "debut_choisi" (null ou {"date" = date_debut,
     "raison" {fr, en}, "source"}), "date_fin", "fin", "note", "sauts":
     [{"dates", "variation", "explique", "texte", "sources"}], "regle_transition" (null, ou
     {"fin_sans_hausses" (null si l'offre serait nulle ou négative), "fin_sans_baisses",
      "score_sans_hausses", "score_sans_baisses"})},
   "sources": [{"label": {fr, en}, "url"}], "verifie_le": date}}}
Statut « rachats_gardes » : score, fourchette et motif null, retenu_usd["365j"] = 0, garde_usd > 0, garde
renseignée ; les autres chiffres sont présents comme pour un projet noté.
Quand une donnée manque, taux, facteur_dilution, revenus_usd, retenu_usd, exclu_usd, garde_usd, raison_exclusion,
debut_programme, debut_protocole, jours_sans_donnee, jeunesse et circulation valent null.

Usage : python recherche/notes_e21.py              écrit notes_e21.json
        python recherche/notes_e21.py --verifier   vérifie que notes_e21.json est à jour
"""
import json
import math
import re
import sys
from urllib.parse import urlsplit
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
SORTIE = RACINE / "notes_e21.json"
DUREES = ("365j", "90j", "30j")
STATUT_PAR_SOURCE = {"outil": "note", "api_officielle": "note", "coingecko": "en_verification"}
MOTIFS_MANQUE = ("revenus", "montants_reverses", "circulation")  # dans l'ordre où on les cherche
CHIFFRES = ("taux", "facteur_dilution", "revenus_usd", "retenu_usd", "exclu_usd", "garde_usd", "raison_exclusion",
            "debut_programme", "debut_protocole", "jours_sans_donnee", "jeunesse", "circulation")  # null quand une donnée manque
STATUTS = ("note", "en_verification", "rachats_gardes", "hors_notation")
CLES_NOTE = ("statut", "motif", "score", "fourchette", "motif_detail", *CHIFFRES[:-1], "mecanisme", "garde",
             "circulation", "sources", "verifie_le")
SAISIE_NOTE = {"mecanisme", "garde", "circulation", "sauts", "exclusion", "sources", "verifie_le"}
SAISIE_HORS_NOTATION = {"mecanisme", "garde", "hors_notation", "sources", "verifie_le"}
# Garde des rachats gardés (réserve, trésorerie…) : qui peut retirer les tokens, vérifié on-chain.
CLES_GARDE = ("adresse", "chaine", "lien", "contrat", "qui_peut_retirer", "delai", "contournement", "verrou",
              "verifie_le", "sources")
TEXTES_GARDE = ("contrat", "qui_peut_retirer", "delai")
VERROUS = ("code", "declaration", "aucun")  # verrou écrit dans le code, simple déclaration, rien
ADRESSE = re.compile(r"^[A-Za-z0-9._:-]{3,128}$")
TOLERANCE = 1e-9
# Sauts communs de CoinGecko : {première date: dates de retour constatées}.
SAUTS_COMMUNS = {"2026-01-01": ("2026-05-26",), "2026-02-10": ("2026-02-11", "2026-02-12"),
                 "2026-03-12": ("2026-03-13",), "2026-04-22": ("2026-04-23",),
                 "2026-06-27": ("2026-06-28", "2026-06-30"), "2026-07-10": ("2026-08-13",)}
SOLDE_COMMUN_MAX = 3  # % de la circulation d'avant : le seuil de saut sur un jour du pilote
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def lien_valide(url):
    """Lien https complet (avec un nom de site, sans espace ni numéro de port), plus strict que urlFor()
    dans index.html : tout lien accepté ici l'est aussi par la page."""
    try:
        morceaux = urlsplit(url) if isinstance(url, str) else None
        return (morceaux is not None and url.startswith("https://") and not any(c.isspace() for c in url)
                and bool(morceaux.hostname) and morceaux.port is None)
    except ValueError:
        return False


class ErreurNotes(ValueError):
    """Entrée incohérente : on s'arrête plutôt que de publier une note fausse."""


def lire(chemin):
    return json.loads(chemin.read_text(encoding="utf-8"))


def affiche(valeur):
    """Note arrondie au dixième comme sur le site (moitié vers le haut)."""
    return Decimal(valeur).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def proche(a, b):
    return abs(a - b) <= TOLERANCE * max(1, abs(a), abs(b))


def chiffre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def verifier_date(valeur, ou):
    if not isinstance(valeur, str) or not DATE.match(valeur):
        raise ErreurNotes(f"{ou} : date attendue au format AAAA-MM-JJ, reçu {valeur!r}")
    try:
        date.fromisoformat(valeur)
    except ValueError:
        raise ErreurNotes(f"{ou} : date impossible {valeur!r}") from None
    return valeur


def verifier_texte(valeur, ou, facultatif=False):
    if valeur is None and facultatif:
        return None
    if (not isinstance(valeur, dict) or set(valeur) != {"fr", "en"}
            or not all(isinstance(valeur[k], str) and valeur[k].strip() for k in ("fr", "en"))):
        raise ErreurNotes(f"{ou} : texte bilingue {{fr, en}} attendu")
    return {"fr": valeur["fr"], "en": valeur["en"]}


def verifier_sources(liste, ou):
    if not isinstance(liste, list):
        raise ErreurNotes(f"{ou} : liste de sources attendue")
    for i, source in enumerate(liste):
        verifier_texte(source.get("label"), f"{ou}[{i}].label")
        if not lien_valide(source.get("url")):
            raise ErreurNotes(f"{ou}[{i}] : lien https attendu")
    return [{"label": s["label"], "url": s["url"]} for s in liste]


def verifier_garde(valeur, ou):
    """Liste des adresses qui gardent des rachats, ou None (champ absent). Ton factuel : seulement ce
    qui a été vérifié on-chain ou dans une source citée."""
    if valeur is None:
        return None
    if not isinstance(valeur, list) or not valeur:
        raise ErreurNotes(f"{ou} : liste non vide attendue (retirer le champ s'il n'y a rien à afficher)")
    garde = []
    for i, g in enumerate(valeur):
        ici = f"{ou}[{i}]"
        if not isinstance(g, dict) or set(g) != set(CLES_GARDE):
            raise ErreurNotes(f"{ici} : champs attendus {', '.join(CLES_GARDE)}")
        if not isinstance(g["adresse"], str) or not ADRESSE.match(g["adresse"]):
            raise ErreurNotes(f"{ici} : adresse attendue (lettres, chiffres, . _ : -)")
        if not isinstance(g["chaine"], str) or not g["chaine"].strip() or len(g["chaine"]) > 40:
            raise ErreurNotes(f"{ici} : nom de la blockchain attendu")
        if not lien_valide(g["lien"]):
            raise ErreurNotes(f"{ici} : lien https vers l'adresse attendu")
        if g["verrou"] not in VERROUS:
            raise ErreurNotes(f"{ici} : verrou = {', '.join(VERROUS)}")
        if not g["sources"]:
            raise ErreurNotes(f"{ici} : au moins une source")
        garde.append({
            "adresse": g["adresse"], "chaine": g["chaine"], "lien": g["lien"],
            **{k: verifier_texte(g[k], f"{ici} / {k}") for k in TEXTES_GARDE},
            "contournement": verifier_texte(g["contournement"], f"{ici} / contournement", facultatif=True),
            "verrou": g["verrou"],
            "verifie_le": verifier_date(g["verifie_le"], f"{ici} / verifie_le"),
            "sources": verifier_sources(g["sources"], f"{ici} / sources")})
    return garde


def variation(saut, evenements, ou):
    """Variation de la circulation (en tokens) sur les dates du saut."""
    if "variation" in saut:
        return saut["variation"]
    total = 0
    for jour in saut["dates"]:
        trouves = [e for e in evenements if e["date"] == jour and e["jours"] == 1]
        if len(trouves) != 1:
            raise ErreurNotes(f"{ou} : saut du {jour} absent des sauts CoinGecko du pilote ; "
                              "donner sa variation à la main")
        total += trouves[0]["apres"] - trouves[0]["avant"]
    return total


def est_commun(dates, evenements):
    """Vrai si ces dates forment un aller-retour commun de CoinGecko au solde inférieur au seuil."""
    if len(dates) != 2 or dates[1] not in SAUTS_COMMUNS.get(dates[0], ()):
        return False
    un_jour = {e["date"]: e for e in evenements if e["jours"] == 1}
    if not all(j in un_jour for j in dates):
        return False
    premiere, seconde = (un_jour[j]["apres"] - un_jour[j]["avant"] for j in dates)
    return premiere * seconde < 0 and abs(premiere + seconde) * 100 < SOLDE_COMMUN_MAX * un_jour[dates[0]]["avant"]


def verifier_communs(ident, sauts, evenements, debut_mesure):
    """Règle des sauts communs : la même pour tous les projets, dans les deux sens."""
    dates = [j for s in sauts for j in s["dates"]]
    if len(dates) != len(set(dates)):
        raise ErreurNotes(f"{ident} : une même date figure dans deux sauts")
    paires = [[debut, fin] for debut, fins in SAUTS_COMMUNS.items() for fin in fins]
    declares = []
    for s in sauts:
        commun = s.get("commun", False)
        if commun not in (True, False) or commun and not (
                s["explique"] and "variation" not in s and est_commun(s["dates"], evenements)):
            raise ErreurNotes(f"{ident} : saut {s['dates']} déclaré commun sans respecter la règle (dates de "
                              f"SAUTS_COMMUNS, solde sous {SOLDE_COMMUN_MAX} %, expliqué)")
        if s["explique"] and not commun and s["dates"] in paires:
            raise ErreurNotes(f"{ident} : aller-retour commun {s['dates']} expliqué sans \"commun\": true "
                              "(la règle du solde s'applique)")
        if commun:
            declares.append(s["dates"])
    for paire in paires:
        if paire[0] > debut_mesure and est_commun(paire, evenements) and paire not in declares:
            raise ErreurNotes(f"{ident} : aller-retour commun {paire} non déclaré comme tel ; "
                              "un seul saut avec ces deux dates et \"commun\": true")


def regle_transition(debut, fin, taux, sauts):
    """Règle 7 : note sans les hausses non expliquées, puis sans les baisses non expliquées."""
    non_expliques = [s["variation"] for s in sauts if not s["explique"]]
    if not non_expliques:
        return None
    fin_sans_hausses = fin - math.fsum(v for v in non_expliques if v > 0)
    fin_sans_baisses = fin - math.fsum(v for v in non_expliques if v < 0)
    # Hausses non expliquées plus grandes que l'offre de fin : sans elles, plus aucune dilution mesurable,
    # la borne prend le facteur 1 (plafond de la grille) au lieu d'une offre nulle ou négative.
    positive = fin_sans_hausses > 0
    return {
        "fin_sans_hausses": fin_sans_hausses if positive else None,
        "fin_sans_baisses": fin_sans_baisses,
        "score_sans_hausses": pilote.score(taux, pilote.dilution(debut, fin_sans_hausses) if positive else 1),
        "score_sans_baisses": pilote.score(taux, pilote.dilution(debut, fin_sans_baisses)),
    }


def statut_et_score(source, score_mesure, regle):
    """(statut, motif, score, fourchette) d'un projet dont les données sont complètes."""
    if source not in STATUT_PAR_SOURCE:
        raise ErreurNotes(f"source de circulation inconnue : {source!r}")
    if regle:
        hausses, baisses = regle["score_sans_hausses"], regle["score_sans_baisses"]
        if affiche(hausses) != affiche(baisses):
            return "hors_notation", "sauts", None, [min(hausses, baisses), max(hausses, baisses)]
    return STATUT_PAR_SOURCE[source], None, score_mesure, None


def donnee_manquante(p):
    """Première donnée qui manque pour noter le projet, d'après les résultats du pilote :
    (motif, détail pour le message) ou None. Revenus : pas de slug DefiLlama, ou Revenue incomplet
    ou nul sur 365 jours, ou déclaré incomplet ; montant reversé : champ manque du montant retenu
    (Holders Revenue incomplet), ou déclaré incomplet ; circulation : champ manque de la circulation
    retenue (introuvable au début ou à la fin). Déclaré incomplet = donnees_incompletes dans la règle
    du montant retenu (source montrant que DefiLlama ne compte qu'une partie, sans jour manquant)."""
    declare = (p["retenu"].get("regle") or {}).get("donnees_incompletes")
    if not p["slug"]:
        return "revenus", "DefiLlama ne suit pas le projet (pas de slug)"
    revenu = p["defillama"][p["slug"]]["Revenue"]["365j"]
    protocole = p.get("debut_protocole") or {}  # jours d'avant le lancement comptés pour 0 : ils ne manquent pas
    accepte = protocole.get("premier_jour") or p.get("jours_acceptes")  # quelques jours isolés : voir pilote_v3.py
    if (revenu["jours_manquants"] and not accepte) or not chiffre(revenu["somme"]) or revenu["somme"] <= 0:
        return "revenus", f"Revenue de DefiLlama incomplet ou nul sur 365 j ({revenu['jours_manquants']} j sans donnée)"
    if declare and declare["donnee"] == "revenus":
        return "revenus", f"déclaré incomplet : {declare['raison']} (source : {declare['source']})"
    if p["retenu"].get("manque"):
        return "montants_reverses", p["retenu"]["manque"]
    if declare and declare["donnee"] == "montants_reverses":
        return "montants_reverses", f"déclaré incomplet : {declare['raison']} (source : {declare['source']})"
    if p["circulation_retenue"].get("manque"):
        return "circulation", p["circulation_retenue"]["manque"]
    return None


def verifier_calcul(ident, p, retenu_saisi, reglage, date_fin):
    """Les règles (pilote_v3_retenu.json), les réglages (pilote_v3_projets.json) et les fichiers de
    circulation reconstituée doivent être ceux du calcul du pilote, et sans erreur de saisie."""
    if p["retenu"]["regle"] != retenu_saisi:
        raise ErreurNotes(f"{ident} : pilote_v3_retenu.json a changé depuis le calcul ; "
                          "relancer python recherche/pilote_v3.py --recalculer")
    if p["slug"] != reglage["defillama"] or pilote.circulation_retenue(reglage, p["coingecko"], date_fin) != p["circulation_retenue"]:
        raise ErreurNotes(f"{ident} : pilote_v3_projets.json ou le fichier de circulation reconstituée a changé "
                          "depuis le calcul du pilote ; relancer python recherche/pilote_v3.py --recalculer")
    if p["slug"]:
        mesures, protocole = pilote.depuis_debut_protocole(p["defillama"][p["slug"]], reglage, date.fromisoformat(date_fin))
        if protocole != p.get("debut_protocole"):
            raise ErreurNotes(f"{ident} : debut_protocole (pilote_v3_projets.json) a changé depuis le calcul ; "
                              "relancer python recherche/pilote_v3.py --recalculer")
        if protocole and protocole.get("erreur"):
            raise ErreurNotes(f"{ident} : {protocole['erreur']}")
        if pilote.jours_acceptes(mesures, retenu_saisi, date.fromisoformat(date_fin))[1] != p.get("jours_acceptes"):
            raise ErreurNotes(f"{ident} : jours sans donnée acceptés différents de ceux du calcul ; "
                              "relancer python recherche/pilote_v3.py --recalculer")
    if p["retenu"].get("erreur"):
        raise ErreurNotes(f"{ident} : montant retenu : {p['retenu']['erreur']}")
    if p["circulation_retenue"].get("erreur"):
        raise ErreurNotes(f"{ident} : circulation retenue par le pilote : {p['circulation_retenue']['erreur']}")


def revenus_utilises(p, duree):
    """Revenus qui servent au taux : ceux de DefiLlama, plus le montant prudent des jours sans donnée acceptés,
    moins les montants payés par des tiers (revenus_exclus), plus ceux que DefiLlama a oubliés (revenus_oublies)."""
    periode = p["defillama"][p["slug"]]["Revenue"][duree]
    ajout = periode["trous"]["plafond"] if p.get("jours_acceptes") and periode["jours_manquants"] else 0
    return pilote.revenu_retenu(periode["somme"] + ajout if chiffre(periode["somme"]) else None, p["retenu"], duree)


def controler(ident, p):
    """Vérifie que les chiffres du pilote sont cohérents entre eux avant de les publier."""
    for d in DUREES:
        revenu, retenu, taux = revenus_utilises(p, d), p["retenu"][f"retenu_{d}"], p[f"taux_retenu_{d}"]
        if not all(isinstance(v, (int, float)) for v in (revenu, retenu, taux)) or revenu <= 0:
            raise ErreurNotes(f"{ident} : revenu, retenu ou taux manquant sur {d}")
        if not proche(retenu / revenu, taux):
            raise ErreurNotes(f"{ident} : taux {d} incohérent avec retenu ÷ revenu")
    c = p["circulation_retenue"]
    if not (all(chiffre(c.get(k)) and c[k] > 0 for k in ("debut", "fin"))
            and chiffre(c.get("facteur_dilution")) and chiffre(p.get("score_E21"))):
        raise ErreurNotes(f"{ident} : circulation, facteur de dilution ou score manquant dans les résultats du pilote")
    if not proche(pilote.dilution(c["debut"], c["fin"]), c["facteur_dilution"]):
        raise ErreurNotes(f"{ident} : facteur de dilution incohérent")
    if not proche(pilote.score(p["taux_retenu_365j"], c["facteur_dilution"]), p["score_E21"]):
        raise ErreurNotes(f"{ident} : score E2.1 incohérent avec taux × facteur")


def verifier_circulation(ident, p, source, sauts):
    """Série CoinGecko : chacun de ses sauts détectés par le pilote doit être déclaré dans la saisie
    (expliqué ou non), pour qu'aucun saut ne soit ignoré sans bruit. Circulation reconstituée (fichier
    nommé dans pilote_v3_projets.json, relu par verifier_calcul) : pas de sauts CoinGecko. Source
    api_officielle ou outil, ou coingecko si le fichier déclare "regle": "coingecko" (règle de CoinGecko
    appliquée on-chain à des jours qu'il ne publie pas, cas de nest) : la note reste alors « En vérification »."""
    c = p["circulation_retenue"]
    if c["serie"] == "coingecko":
        declares = {jour for s in sauts for jour in s["dates"]}
        # Début de mesure choisi : les sauts de ce jour-là ou d'avant ne comptent pas dans la mesure.
        avant = c["date_debut"] if c.get("debut_circulation") else ""
        oublies = sorted(e["date"] for e in p["coingecko"]["evenements"] if e["date"] not in declares and e["date"] > avant)
        if oublies:
            raise ErreurNotes(f"{ident} : sauts de circulation CoinGecko non déclarés dans la saisie "
                              f"({', '.join(oublies)}) : les déclarer, expliqués ou non")
        return c
    if (source == "coingecko") != (c.get("regle") == "coingecko"):
        raise ErreurNotes(f"{ident} : une circulation reconstituée exige la source api_officielle ou outil, ou "
                          "coingecko si son fichier déclare la règle de CoinGecko (regle)")
    if sauts:
        raise ErreurNotes(f"{ident} : pas de sauts CoinGecko avec une circulation reconstituée")
    return c


def sources_automatiques(p, gecko_id):
    liens = []
    if p["slug"]:
        liens.append({"label": {"fr": "DefiLlama : revenus du protocole (Revenue et Holders Revenue)",
                                "en": "DefiLlama: protocol revenue (Revenue and Holders Revenue)"},
                      "url": f"https://defillama.com/protocol/{p['slug']}"})
    liens.append({"label": {"fr": "CoinGecko : offre en circulation", "en": "CoinGecko: circulating supply"},
                  "url": f"https://www.coingecko.com/en/coins/{gecko_id}"})
    return liens


def note_hors_notation(ident, saisie, p, gecko_id, motif, detail):
    """Projet auquel il manque une donnée : pas de note, motif tiré des données, raison écrite à la main."""
    if "hors_notation" not in saisie:
        raise ErreurNotes(f"{ident} : donnée manquante ({motif} : {detail}) : le projet est hors notation ; "
                          "écrire la raison dans la saisie (hors_notation {fr, en})")
    en_trop = sorted(set(saisie) - SAISIE_HORS_NOTATION)
    if en_trop:
        raise ErreurNotes(f"{ident} : projet hors notation faute de données : la saisie ne garde que "
                          f"{', '.join(sorted(SAISIE_HORS_NOTATION))} (en trop : {', '.join(en_trop)})")
    garde = verifier_garde(saisie.get("garde"), f"{ident} / garde")
    sources = verifier_sources(saisie.get("sources", []), f"{ident} / sources")
    declare = ((p.get("retenu") or {}).get("regle") or {}).get("donnees_incompletes")
    if declare and declare["source"] not in [s["url"] for s in sources]:
        raise ErreurNotes(f"{ident} : donnée déclarée incomplète ({declare['donnee']}) : ajouter sa source "
                          f"{declare['source']} aux sources de la saisie, pour qu'elle soit visible sur le site")
    if (p.get("retenu") or {}).get("periodes_365j") and garde is None:
        raise ErreurNotes(f"{ident} : des rachats sont gardés pendant la période : indiquer qui peut les retirer "
                          "(champ garde de la saisie), même hors notation")
    return dict(
        dict.fromkeys(CLES_NOTE), statut="hors_notation", motif=motif,
        motif_detail=verifier_texte(saisie["hors_notation"], f"{ident} / hors_notation"),
        mecanisme=verifier_texte(saisie.get("mecanisme"), f"{ident} / mecanisme"),
        garde=garde,
        sources=sources_automatiques(p, gecko_id) + sources,
        verifie_le=verifier_date(saisie.get("verifie_le"), f"{ident} / verifie_le"))


def note_projet(ident, saisie, p, gecko_id, retenu_saisi, reglage, date_fin):
    if not isinstance(saisie, dict):
        raise ErreurNotes(f"{ident} : objet de saisie attendu")
    verifier_calcul(ident, p, retenu_saisi, reglage, date_fin)
    manque = donnee_manquante(p)
    if manque:
        return note_hors_notation(ident, saisie, p, gecko_id, *manque)
    if retenu_saisi is None:
        raise ErreurNotes(f"{ident} : absent de pilote_v3_retenu.json")
    if "hors_notation" in saisie:
        raise ErreurNotes(f"{ident} : raison hors_notation dans la saisie, mais aucune donnée ne manque : la retirer")
    inconnus = sorted(set(saisie) - SAISIE_NOTE)
    absents = sorted({"mecanisme", "circulation", "sauts", "verifie_le"} - set(saisie))
    if inconnus or absents:
        raise ErreurNotes(f"{ident} : saisie : champs inconnus {inconnus}, champs absents {absents}")
    controler(ident, p)
    c = p["coingecko"]
    inconnus = sorted(set(saisie["circulation"]) - {"source", "note"})
    if inconnus:
        raise ErreurNotes(f"{ident} / circulation : champs inconnus {inconnus} (une circulation reconstituée "
                          "se règle dans recherche/pilote_v3_projets.json)")
    sauts = []
    for i, s in enumerate(saisie["sauts"]):
        ou = f"{ident} / saut {i + 1}"
        if not s.get("dates") or not isinstance(s.get("explique"), bool):
            raise ErreurNotes(f"{ou} : dates et explique (vrai ou faux) obligatoires")
        dates = [verifier_date(j, ou) for j in s["dates"]]
        if s["explique"]:
            texte = verifier_texte(s.get("explication"), f"{ou} / explication")
        else:
            texte = verifier_texte(s.get("note"), f"{ou} / note", facultatif=True)
        sauts.append({"dates": dates, "variation": variation(s, c["evenements"], ou),
                      "explique": s["explique"], "texte": texte,
                      "sources": verifier_sources(s.get("sources", []), f"{ou} / sources")})
    if p["circulation_retenue"]["serie"] == "coingecko":
        verifier_communs(ident, saisie["sauts"], c["evenements"], p["circulation_retenue"]["date_debut"])
    source = saisie["circulation"]["source"]
    retenue = verifier_circulation(ident, p, source, sauts)
    regle = regle_transition(retenue["debut"], retenue["fin"], p["taux_retenu_365j"], sauts)
    score_mesure, facteur = p["score_E21"], retenue["facteur_dilution"]
    if retenue["facteur_dilution_prudent"] is not None:
        prudent = pilote.score(p["taux_retenu_365j"], retenue["facteur_dilution_prudent"])
        if affiche(prudent) != affiche(score_mesure):
            # Décision du 17/12/2026 : la note prend la borne la moins favorable de la reconstitution
            # (exemple : Hyperliquid, 98,7 avec l'estimation centrale, 98,6 avec la borne prudente).
            score_mesure, facteur = prudent, retenue["facteur_dilution_prudent"]
    statut, motif, score, fourchette = statut_et_score(source, score_mesure, regle)
    exclusion = verifier_texte(saisie.get("exclusion"), f"{ident} / exclusion", facultatif=True)
    exclu = p["retenu"]["exclu_365j"]
    datees = p["retenu"].get("exclusions_365j")  # absent pour une règle manuelle
    gardees = p["retenu"].get("periodes_365j") or []  # rachats gardés pendant une période (holders_revenue)
    # Quelque chose est exclu : une exclusion datée ou une période de rachats gardés dans les 365 jours
    # (règle holders_revenue), une part versée aux détenteurs d'un autre token, ou un montant exclu différent de 0 (règle manuelle ; null = montant exclu
    # pas encore chiffré).
    exclut = bool(datees) or bool(gardees) or bool(p["retenu"].get("parts_365j")) if datees is not None else exclu != 0
    if exclut and exclusion is None:
        raise ErreurNotes(f"{ident} : un montant est exclu sans explication")
    if exclusion is not None and not exclut:
        raise ErreurNotes(f"{ident} : texte d'exclusion dans la saisie, mais rien n'est exclu dans les 365 jours "
                          "(pilote_v3_retenu.json) : retirer le texte ou ajouter l'exclusion")
    garde = verifier_garde(saisie.get("garde"), f"{ident} / garde")
    if gardees and garde is None:
        raise ErreurNotes(f"{ident} : des rachats sont gardés pendant la période : indiquer qui peut les retirer "
                          "(champ garde de la saisie)")
    # Montant vraiment dépensé d'après une source (constate) s'il est saisi, sinon celui de DefiLlama.
    garde_usd = math.fsum(g.get("constate", g["montant"]) for g in gardees) if gardees else None
    if p["retenu"]["retenu_365j"] == 0 and garde_usd:
        # Rien n'est compté et des rachats sont gardés : statut « Rachats gardés » au lieu d'un 0 nu.
        statut, motif, score, fourchette = "rachats_gardes", None, None, None
    automatiques = sources_automatiques(p, gecko_id)
    jeunesse = None
    if retenue.get("lancement"):
        depuis = retenue["date_debut"]
        jeunesse = {"lancement": retenue["lancement"], "depuis": depuis,
                    "jours": (date.fromisoformat(date_fin) - date.fromisoformat(depuis)).days + 1}
        automatiques.append({"label": {"fr": "Date de lancement du token", "en": "Token launch date"},
                             "url": reglage["lancement"]["source"]})
    debut_choisi = None
    if retenue.get("debut_circulation"):
        choisi = reglage["debut_circulation"]
        debut_choisi = {"date": retenue["date_debut"], "raison": verifier_texte(choisi["raison"], f"{ident} / debut_circulation"),
                        "source": choisi["source"]}
        automatiques.append({"label": {"fr": "Début de la mesure de l'offre en circulation",
                                       "en": "Start of the circulating supply measurement"}, "url": choisi["source"]})
    protocole = p.get("debut_protocole")
    if protocole and not protocole["premier_jour"]:
        protocole = None  # aucun jour compté pour 0 : rien à signaler
    if protocole:
        protocole = {"date": protocole["date"], "premier_jour": protocole["premier_jour"]}
        if reglage["debut_protocole"]["source"] not in [s["url"] for s in automatiques]:  # même lien que le token : une fois
            automatiques.append({"label": {"fr": "Date de lancement du protocole", "en": "Protocol launch date"},
                                 "url": reglage["debut_protocole"]["source"]})
    acceptes = p.get("jours_acceptes")
    debut_programme = p["retenu"].get("debut_programme")
    if debut_programme:
        automatiques.append({"label": {"fr": "Date de début du programme", "en": "Program start date"},
                             "url": retenu_saisi["debut_programme"]["source"]})
    return {
        "statut": statut,
        "motif": motif,
        "score": score,
        "fourchette": fourchette,
        "motif_detail": None,
        "taux": {d: p[f"taux_retenu_{d}"] for d in DUREES},
        "facteur_dilution": facteur,
        "revenus_usd": {d: revenus_utilises(p, d) for d in DUREES},
        "retenu_usd": {d: p["retenu"][f"retenu_{d}"] for d in DUREES},
        "exclu_usd": exclu,
        "garde_usd": garde_usd,
        "raison_exclusion": exclusion,
        "debut_programme": debut_programme,
        "debut_protocole": protocole,
        "jours_sans_donnee": {k: acceptes[k] for k in ("dates", "revenus_ajoutes")} if acceptes else None,
        "jeunesse": jeunesse,
        "mecanisme": verifier_texte(saisie.get("mecanisme"), f"{ident} / mecanisme"),
        "garde": garde,
        "circulation": {
            "source": source,
            "date_debut": verifier_date(retenue["date_debut"], f"{ident} / circulation"),
            "debut": retenue["debut"],
            "debut_choisi": debut_choisi,
            "date_fin": date_fin,
            "fin": retenue["fin"],
            "note": verifier_texte(saisie["circulation"].get("note"), f"{ident} / circulation", facultatif=True),
            "sauts": sauts,
            "regle_transition": regle,
        },
        "sources": automatiques + verifier_sources(saisie.get("sources", []), f"{ident} / sources"),
        "verifie_le": verifier_date(saisie.get("verifie_le"), f"{ident} / verifie_le"),
    }


def construire(resultats, retenus, saisie, fiches, reglages):
    ordre = [f["id"] for f in fiches["fiches"]]
    gecko = {f["id"]: f["gecko_id"] for f in fiches["fiches"]}
    inconnus = sorted(set(saisie["projets"]) - set(ordre))
    if inconnus:
        raise ErreurNotes(f"projets absents de fiches.json : {', '.join(inconnus)}")
    if not isinstance(saisie.get("publie"), bool):
        raise ErreurNotes("publie doit valoir true ou false")
    manquants = [i for i in ordre if i not in saisie["projets"]]
    if saisie["publie"] and manquants:
        raise ErreurNotes(f"publication impossible : {len(manquants)} projets sans note E2.1 "
                          f"({', '.join(manquants)})")
    date_fin = verifier_date(resultats["date_fin"], "pilote_v3_resultats.json")
    notes = {}
    for ident in (i for i in ordre if i in saisie["projets"]):
        if ident not in resultats["projets"]:
            raise ErreurNotes(f"{ident} : absent des résultats du pilote ; lancer python recherche/pilote_v3.py")
        notes[ident] = note_projet(ident, saisie["projets"][ident], resultats["projets"][ident], gecko[ident],
                                   retenus.get(ident), reglages[ident], date_fin)
    debut = (date.fromisoformat(date_fin) - timedelta(days=364)).isoformat()
    return {
        "grille": "E2.1",
        "publie": saisie["publie"],
        "maj": max(n["verifie_le"] for n in notes.values()),
        "date_debut": debut,
        "date_fin": date_fin,
        "notes": notes,
    }


def valider(objet):
    """Mêmes contrôles que validNotes() dans index.html : la page refuse un fichier qui échoue ici."""
    def exiger(condition, message):
        if not condition:
            raise ErreurNotes(f"format de notes_e21.json : {message}")

    def nombre(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    def est_date(v):  # vraie date du calendrier (2026-99-99 refusée), comme isDate() dans index.html
        return isinstance(v, str) and bool(DATE.match(v)) and pilote.date_valide(v)

    def texte(v):
        return isinstance(v, dict) and all(isinstance(v.get(k), str) and v[k] for k in ("fr", "en"))

    def liens(v):
        return isinstance(v, list) and all(
            isinstance(s, dict) and texte(s.get("label")) and lien_valide(s.get("url"))
            for s in v)

    def periodes(v):
        return isinstance(v, dict) and all(nombre(v.get(d)) and v[d] >= 0 for d in DUREES)

    def garde(v):
        return v is None or (isinstance(v, list) and len(v) > 0 and all(
            isinstance(g, dict) and set(g) == set(CLES_GARDE)
            and isinstance(g["adresse"], str) and ADRESSE.match(g["adresse"]) is not None
            and isinstance(g["chaine"], str) and g["chaine"].strip() != "" and len(g["chaine"]) <= 40
            and lien_valide(g["lien"]) and all(texte(g[k]) for k in TEXTES_GARDE)
            and (g["contournement"] is None or texte(g["contournement"])) and g["verrou"] in VERROUS
            and est_date(g["verifie_le"]) and liens(g["sources"]) and len(g["sources"]) > 0 for g in v))

    def note_sur_100(v):
        return nombre(v) and 0 <= v <= 100

    def jours_entre(debut, fin):
        return (date.fromisoformat(fin) - date.fromisoformat(debut)).days

    exiger(objet.get("grille") == "E2.1", "grille ≠ E2.1")
    exiger(isinstance(objet.get("publie"), bool), "publie doit être true ou false")
    exiger(all(est_date(objet.get(k)) for k in ("maj", "date_debut", "date_fin")), "dates générales")
    exiger(isinstance(objet.get("notes"), dict), "notes doit être un objet")
    for ident, n in objet["notes"].items():
        ou = f"note {ident}"
        exiger(re.fullmatch(r"[-a-z0-9]+", ident) is not None, f"{ou} : identifiant")
        exiger(isinstance(n, dict) and set(n) == set(CLES_NOTE), f"{ou} : champs")
        exiger(n["statut"] in STATUTS, f"{ou} : statut")
        exiger(texte(n["mecanisme"]), f"{ou} : mécanisme")
        exiger(liens(n["sources"]) and est_date(n["verifie_le"]), f"{ou} : sources ou date")
        exiger(garde(n["garde"]), f"{ou} : garde")
        if n["motif"] in MOTIFS_MANQUE:  # donnée manquante : raison écrite, aucun chiffre
            exiger(n["statut"] == "hors_notation" and n["score"] is None and n["fourchette"] is None
                   and texte(n["motif_detail"]) and all(n[k] is None for k in CHIFFRES), f"{ou} : donnée manquante")
            continue
        exiger(n["motif_detail"] is None, f"{ou} : raison sans donnée manquante")
        g = n.get("garde_usd")
        exiger(g is None or (nombre(g) and g >= 0), f"{ou} : montant gardé")
        retenu = n.get("retenu_usd")
        tout_garde = isinstance(retenu, dict) and retenu.get("365j") == 0 and g is not None and g > 0
        exiger((n["statut"] == "rachats_gardes") == tout_garde,
               f"{ou} : statut rachats_gardes ⇔ montant retenu nul sur 365 j et rachats gardés")
        if n["statut"] == "rachats_gardes":
            exiger(n["motif"] is None and n["score"] is None and n["fourchette"] is None and n["garde"] is not None,
                   f"{ou} : rachats gardés")
        elif n["statut"] == "hors_notation":
            f = n["fourchette"]
            exiger(n["motif"] == "sauts" and n["score"] is None and isinstance(f, list) and len(f) == 2
                   and all(note_sur_100(v) for v in f) and f[0] <= f[1], f"{ou} : fourchette")
            exiger(isinstance(n["circulation"], dict) and n["circulation"].get("regle_transition") is not None,
                   f"{ou} : fourchette sans règle de transition")
        else:
            exiger(n["motif"] is None and note_sur_100(n["score"]) and n["fourchette"] is None, f"{ou} : score")
        exiger(all(periodes(n.get(k)) for k in ("taux", "revenus_usd", "retenu_usd")), f"{ou} : montants")
        d = n["debut_programme"]
        exiger(d is None or (est_date(d) and objet["date_debut"] < d <= objet["date_fin"]), f"{ou} : début du programme")
        d = n["debut_protocole"]
        exiger(d is None or (isinstance(d, dict) and set(d) == {"date", "premier_jour"} and est_date(d["date"])
                             and est_date(d["premier_jour"]) and d["date"] <= d["premier_jour"]
                             and objet["date_debut"] < d["premier_jour"] <= objet["date_fin"]
                             and jours_entre(d["date"], d["premier_jour"]) <= pilote.TOLERANCE_DEBUT),
               f"{ou} : début du protocole")
        d = n["jours_sans_donnee"]
        exiger(d is None or (isinstance(d, dict) and set(d) == {"dates", "revenus_ajoutes"} and isinstance(d["dates"], list)
                             and 0 < len(d["dates"]) <= pilote.JOURS_ACCEPTES and d["dates"] == sorted(set(d["dates"]))
                             and all(est_date(j) and objet["date_debut"] < j < objet["date_fin"] for j in d["dates"])
                             and nombre(d["revenus_ajoutes"]) and d["revenus_ajoutes"] >= 0), f"{ou} : jours sans donnée")
        exiger(nombre(n.get("facteur_dilution")) and 0 < n["facteur_dilution"] <= 1, f"{ou} : facteur")
        exiger(n.get("exclu_usd") is None or (nombre(n["exclu_usd"]) and n["exclu_usd"] >= 0), f"{ou} : exclu")
        exiger(n.get("raison_exclusion") is None or texte(n["raison_exclusion"]), f"{ou} : raison")
        c = n.get("circulation")
        exiger(isinstance(c, dict) and c.get("source") in STATUT_PAR_SOURCE, f"{ou} : source de circulation")
        exiger(est_date(c.get("date_debut")) and est_date(c.get("date_fin"))
               and nombre(c.get("debut")) and c["debut"] > 0 and nombre(c.get("fin")) and c["fin"] > 0,
               f"{ou} : circulation")
        exiger(c.get("note") is None or texte(c["note"]), f"{ou} : note de circulation")
        d = c.get("debut_choisi", False)
        exiger(d is None or (isinstance(d, dict) and set(d) == {"date", "raison", "source"} and d["date"] == c["date_debut"]
                             and texte(d["raison"]) and lien_valide(d["source"])), f"{ou} : début de mesure choisi")
        exiger(isinstance(c.get("sauts"), list), f"{ou} : sauts")
        for s in c["sauts"]:
            exiger(isinstance(s.get("dates"), list) and s["dates"] and all(est_date(j) for j in s["dates"])
                   and nombre(s.get("variation")) and isinstance(s.get("explique"), bool)
                   and (s.get("texte") is None or texte(s["texte"])) and (not s["explique"] or texte(s.get("texte")))
                   and liens(s.get("sources")), f"{ou} : saut {s.get('dates')}")
        j = n["jeunesse"]
        exiger(j is None or (isinstance(j, dict) and set(j) == {"lancement", "depuis", "jours"}
                             and est_date(j["lancement"]) and j["depuis"] == c["date_debut"]
                             and objet["date_debut"] <= j["lancement"] <= j["depuis"] <= c["date_fin"]
                             and j["jours"] == jours_entre(j["depuis"], c["date_fin"]) + 1), f"{ou} : jeunesse")
        r = c.get("regle_transition")
        exiger(r is None or (isinstance(r, dict)
                             and (r.get("fin_sans_hausses") is None or (nombre(r["fin_sans_hausses"]) and r["fin_sans_hausses"] > 0))
                             and nombre(r.get("fin_sans_baisses")) and r["fin_sans_baisses"] > 0
                             and all(note_sur_100(r.get(k)) for k in ("score_sans_hausses", "score_sans_baisses"))),
               f"{ou} : règle de transition")
    return objet


def texte_json(objet):
    return json.dumps(objet, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def reglages_du_depot(fiches):
    return {i: r for i, _, r in pilote.projets_a_calculer(fiches, lire(ICI / "pilote_v3_projets.json"))}


def generer():
    fiches = lire(RACINE / "fiches.json")
    return valider(construire(lire(ICI / "pilote_v3_resultats.json"), lire(ICI / "pilote_v3_retenu.json")["projets"],
                              lire(ICI / "notes_e21_saisie.json"), fiches, reglages_du_depot(fiches)))


def main(arguments):
    contenu = texte_json(generer())
    if "--verifier" in arguments:
        if not SORTIE.exists() or SORTIE.read_text(encoding="utf-8") != contenu:
            print("notes_e21.json n'est pas à jour : lancer python recherche/notes_e21.py")
            return 1
        print("notes_e21.json est à jour.")
        return 0
    SORTIE.write_text(contenu, encoding="utf-8", newline="\n")  # mêmes fins de ligne sous Windows
    notes = json.loads(contenu)["notes"]
    for ident, n in notes.items():
        valeur = (f"{affiche(n['score'])}" if n["score"] is not None
                  else f"gardé : {n['garde_usd']:,.0f} $" if n["statut"] == "rachats_gardes"
                  else f"{affiche(n['fourchette'][0])} à {affiche(n['fourchette'][1])}" if n["fourchette"]
                  else f"motif : {n['motif']}")
        print(f"{ident:12} {n['statut']:16} {valeur}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
