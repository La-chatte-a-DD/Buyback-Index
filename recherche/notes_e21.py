"""Génère notes_e21.json, le fichier lu par index.html pour afficher la grille E2.1.

Aucune requête réseau. Entrées :
- recherche/pilote_v3_resultats.json : revenus DefiLlama, montants retenus, taux, sauts de la série
  CoinGecko et circulation retenue pour le facteur de dilution (série CoinGecko, ou circulation
  reconstituée nommée dans recherche/pilote_v3_projets.json), calculés par pilote_v3.py ;
- recherche/pilote_v3_retenu.json : règles des montants retenus (doivent être celles utilisées par
  pilote_v3_resultats.json, sinon relancer pilote_v3.py --recalculer) ;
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
- quand la série CoinGecko sert au facteur de dilution, chacun de ses sauts détectés par le pilote
  doit être déclaré dans la saisie, expliqué ou non (sinon arrêt) ;
- règle de transition (règle 7) : s'il reste des sauts de circulation non expliqués, la note
  est recalculée sans les hausses non expliquées, puis sans les baisses non expliquées ; si
  les deux notes, arrondies au dixième comme sur le site, diffèrent, le projet passe
  « hors_notation » avec la fourchette ;
- circulation reconstituée : source api_officielle, pas de sauts CoinGecko, et la note doit
  rester la même au dixième avec le facteur prudent (sinon arrêt, à trancher à la main).

Format de notes_e21.json :
{"grille": "E2.1", "publie": bool, "maj": date, "date_debut": date, "date_fin": date,
 "notes": {id de fiche: {"statut", "score" (ou null), "fourchette" ([min, max] ou null),
   "taux", "revenus_usd", "retenu_usd" ({"365j", "90j", "30j"}), "facteur_dilution",
   "exclu_usd" (ou null), "raison_exclusion" ({fr, en} ou null), "mecanisme" ({fr, en}),
   "circulation": {"source", "date_debut", "debut", "date_fin", "fin", "note", "sauts":
     [{"dates", "variation", "explique", "texte", "sources"}], "regle_transition"},
   "sources": [{"label": {fr, en}, "url"}], "verifie_le": date}}}

Usage : python recherche/notes_e21.py              écrit notes_e21.json
        python recherche/notes_e21.py --verifier   vérifie que notes_e21.json est à jour
"""
import json
import math
import re
import sys
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
SORTIE = RACINE / "notes_e21.json"
DUREES = ("365j", "90j", "30j")
STATUT_PAR_SOURCE = {"outil": "note", "api_officielle": "note", "coingecko": "en_verification"}
TOLERANCE = 1e-9
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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
    date.fromisoformat(valeur)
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
        if not str(source.get("url", "")).startswith("https://"):
            raise ErreurNotes(f"{ou}[{i}] : lien https attendu")
    return [{"label": s["label"], "url": s["url"]} for s in liste]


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


def regle_transition(debut, fin, taux, sauts):
    """Règle 7 : note sans les hausses non expliquées, puis sans les baisses non expliquées."""
    non_expliques = [s["variation"] for s in sauts if not s["explique"]]
    if not non_expliques:
        return None
    fin_sans_hausses = fin - sum(v for v in non_expliques if v > 0)
    fin_sans_baisses = fin - sum(v for v in non_expliques if v < 0)
    if fin_sans_hausses <= 0:
        raise ErreurNotes("circulation négative une fois les hausses retirées")
    return {
        "fin_sans_hausses": fin_sans_hausses,
        "fin_sans_baisses": fin_sans_baisses,
        "score_sans_hausses": pilote.score(taux, pilote.dilution(debut, fin_sans_hausses)),
        "score_sans_baisses": pilote.score(taux, pilote.dilution(debut, fin_sans_baisses)),
    }


def statut_et_score(source, score_mesure, regle):
    if source not in STATUT_PAR_SOURCE:
        raise ErreurNotes(f"source de circulation inconnue : {source!r}")
    if regle:
        hausses, baisses = regle["score_sans_hausses"], regle["score_sans_baisses"]
        if affiche(hausses) != affiche(baisses):
            return "hors_notation", None, [min(hausses, baisses), max(hausses, baisses)]
    return STATUT_PAR_SOURCE[source], score_mesure, None


def controler(ident, p, retenu_saisi):
    """Vérifie que les chiffres du pilote sont cohérents entre eux avant de les publier."""
    if p["retenu"]["regle"] != retenu_saisi:
        raise ErreurNotes(f"{ident} : pilote_v3_retenu.json a changé depuis le calcul ; "
                          "relancer python recherche/pilote_v3.py --recalculer")
    if p["retenu"].get("erreur"):
        raise ErreurNotes(f"{ident} : montant retenu : {p['retenu']['erreur']}")
    revenus = p["defillama"][p["slug"]]["Revenue"]
    for d in DUREES:
        revenu, retenu, taux = revenus[d]["somme"], p["retenu"][f"retenu_{d}"], p[f"taux_retenu_{d}"]
        if not all(isinstance(v, (int, float)) for v in (revenu, retenu, taux)) or revenu <= 0:
            raise ErreurNotes(f"{ident} : revenu, retenu ou taux manquant sur {d}")
        if not proche(retenu / revenu, taux):
            raise ErreurNotes(f"{ident} : taux {d} incohérent avec retenu ÷ revenu")
    c = p["circulation_retenue"]
    if "erreur" in c:
        raise ErreurNotes(f"{ident} : circulation retenue par le pilote : {c['erreur']}")
    if not (all(chiffre(c.get(k)) and c[k] > 0 for k in ("debut", "fin"))
            and chiffre(c.get("facteur_dilution")) and chiffre(p.get("score_E21"))):
        raise ErreurNotes(f"{ident} : circulation, facteur de dilution ou score manquant dans les résultats du pilote")
    if not proche(pilote.dilution(c["debut"], c["fin"]), c["facteur_dilution"]):
        raise ErreurNotes(f"{ident} : facteur de dilution incohérent")
    if not proche(pilote.score(p["taux_retenu_365j"], c["facteur_dilution"]), p["score_E21"]):
        raise ErreurNotes(f"{ident} : score E2.1 incohérent avec taux × facteur")


def circulation_du_pilote(ident, p, source, sauts, date_fin):
    """Circulation retenue par le pilote pour le facteur de dilution.
    - Série CoinGecko : elle doit être celle du pilote, et chacun de ses sauts détectés doit être
      déclaré dans la saisie (expliqué ou non), pour qu'aucun saut ne soit ignoré sans bruit.
    - Circulation reconstituée (fichier nommé dans pilote_v3_projets.json) : source api_officielle,
      pas de sauts CoinGecko, et le fichier relu doit être celui utilisé par le pilote."""
    c, cg = p["circulation_retenue"], p["coingecko"]
    if c["serie"] == "coingecko":
        attendu = {"date_debut": cg["date_debut_utilisee"], "debut": cg["circulation_debut"],
                   "fin": cg["circulation_fin"], "facteur_dilution": cg["facteur_dilution"],
                   "facteur_dilution_prudent": None}
        if any(c.get(k) != v for k, v in attendu.items()):
            raise ErreurNotes(f"{ident} : circulation retenue différente de la série CoinGecko du pilote")
        declares = {jour for s in sauts for jour in s["dates"]}
        oublies = sorted(e["date"] for e in cg["evenements"] if e["date"] not in declares)
        if oublies:
            raise ErreurNotes(f"{ident} : sauts de circulation CoinGecko non déclarés dans la saisie "
                              f"({', '.join(oublies)}) : les déclarer, expliqués ou non")
        return c
    if source != "api_officielle":
        raise ErreurNotes(f"{ident} : une circulation reconstituée exige la source api_officielle")
    if sauts:
        raise ErreurNotes(f"{ident} : pas de sauts CoinGecko avec une circulation reconstituée")
    try:
        r = pilote.lire_reconstitution(c["serie"], cg["date_debut_utilisee"], date_fin)
    except (OSError, ValueError) as erreur:
        raise ErreurNotes(f"{ident} : {erreur}") from erreur
    if any(c.get(k) != r[k] for k in ("date_debut", "debut", "fin", "facteur_dilution", "facteur_dilution_prudent")):
        raise ErreurNotes(f"{ident} : {c['serie']} a changé depuis le calcul du pilote ; "
                          "relancer python recherche/pilote_v3.py --recalculer")
    return c


def note_projet(ident, saisie, p, gecko_id, retenu_saisi, date_fin):
    controler(ident, p, retenu_saisi)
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
    source = saisie["circulation"]["source"]
    retenue = circulation_du_pilote(ident, p, source, sauts, date_fin)
    regle = regle_transition(retenue["debut"], retenue["fin"], p["taux_retenu_365j"], sauts)
    score_mesure = p["score_E21"]
    if retenue["facteur_dilution_prudent"] is not None:
        prudent = pilote.score(p["taux_retenu_365j"], retenue["facteur_dilution_prudent"])
        if affiche(prudent) != affiche(score_mesure):
            raise ErreurNotes(f"{ident} : le facteur prudent donne une autre note au dixième "
                              f"({affiche(prudent)} au lieu de {affiche(score_mesure)}) : à trancher à la main")
    statut, score, fourchette = statut_et_score(source, score_mesure, regle)
    exclusion = verifier_texte(saisie.get("exclusion"), f"{ident} / exclusion", facultatif=True)
    exclu = p["retenu"]["exclu_365j"]
    datees = p["retenu"].get("exclusions_365j")  # absent pour une règle manuelle
    # Quelque chose est exclu : une exclusion datée dans les 365 jours (règle holders_revenue), ou un
    # montant exclu différent de 0 (règle manuelle ; null = montant exclu pas encore chiffré).
    exclut = bool(datees) if datees is not None else exclu != 0
    if exclut and exclusion is None:
        raise ErreurNotes(f"{ident} : un montant est exclu sans explication")
    if exclusion is not None and not exclut:
        raise ErreurNotes(f"{ident} : texte d'exclusion dans la saisie, mais rien n'est exclu dans les 365 jours "
                          "(pilote_v3_retenu.json) : retirer le texte ou ajouter l'exclusion")
    automatiques = [
        {"label": {"fr": "DefiLlama : revenus du protocole (Revenue et Holders Revenue)",
                   "en": "DefiLlama: protocol revenue (Revenue and Holders Revenue)"},
         "url": f"https://defillama.com/protocol/{p['slug']}"},
        {"label": {"fr": "CoinGecko : offre en circulation", "en": "CoinGecko: circulating supply"},
         "url": f"https://www.coingecko.com/en/coins/{gecko_id}"},
    ]
    return {
        "statut": statut,
        "score": score,
        "fourchette": fourchette,
        "taux": {d: p[f"taux_retenu_{d}"] for d in DUREES},
        "facteur_dilution": retenue["facteur_dilution"],
        "revenus_usd": {d: p["defillama"][p["slug"]]["Revenue"][d]["somme"] for d in DUREES},
        "retenu_usd": {d: p["retenu"][f"retenu_{d}"] for d in DUREES},
        "exclu_usd": exclu,
        "raison_exclusion": exclusion,
        "mecanisme": verifier_texte(saisie.get("mecanisme"), f"{ident} / mecanisme"),
        "circulation": {
            "source": source,
            "date_debut": verifier_date(retenue["date_debut"], f"{ident} / circulation"),
            "debut": retenue["debut"],
            "date_fin": date_fin,
            "fin": retenue["fin"],
            "note": verifier_texte(saisie["circulation"].get("note"), f"{ident} / circulation", facultatif=True),
            "sauts": sauts,
            "regle_transition": regle,
        },
        "sources": automatiques + verifier_sources(saisie.get("sources", []), f"{ident} / sources"),
        "verifie_le": verifier_date(saisie.get("verifie_le"), f"{ident} / verifie_le"),
    }


def construire(resultats, retenus, saisie, fiches):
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
        if ident not in retenus:
            raise ErreurNotes(f"{ident} : absent de pilote_v3_retenu.json")
        notes[ident] = note_projet(ident, saisie["projets"][ident], resultats["projets"][ident], gecko[ident],
                                   retenus[ident], date_fin)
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

    def est_date(v):
        return isinstance(v, str) and bool(DATE.match(v))

    def texte(v):
        return isinstance(v, dict) and all(isinstance(v.get(k), str) and v[k] for k in ("fr", "en"))

    def liens(v):
        return isinstance(v, list) and all(
            isinstance(s, dict) and texte(s.get("label")) and str(s.get("url", "")).startswith("https://")
            for s in v)

    def periodes(v):
        return isinstance(v, dict) and all(nombre(v.get(d)) and v[d] >= 0 for d in DUREES)

    def note_sur_100(v):
        return nombre(v) and 0 <= v <= 100

    exiger(objet.get("grille") == "E2.1", "grille ≠ E2.1")
    exiger(isinstance(objet.get("publie"), bool), "publie doit être true ou false")
    exiger(all(est_date(objet.get(k)) for k in ("maj", "date_debut", "date_fin")), "dates générales")
    exiger(isinstance(objet.get("notes"), dict), "notes doit être un objet")
    for ident, n in objet["notes"].items():
        ou = f"note {ident}"
        exiger(re.fullmatch(r"[-a-z0-9]+", ident) is not None, f"{ou} : identifiant")
        exiger(n.get("statut") in ("note", "en_verification", "hors_notation"), f"{ou} : statut")
        if n["statut"] == "hors_notation":
            f = n.get("fourchette")
            exiger(n.get("score") is None and isinstance(f, list) and len(f) == 2
                   and all(note_sur_100(v) for v in f) and f[0] <= f[1], f"{ou} : fourchette")
        else:
            exiger(note_sur_100(n.get("score")) and n.get("fourchette") is None, f"{ou} : score")
        exiger(all(periodes(n.get(k)) for k in ("taux", "revenus_usd", "retenu_usd")), f"{ou} : montants")
        exiger(nombre(n.get("facteur_dilution")) and 0 < n["facteur_dilution"] <= 1, f"{ou} : facteur")
        exiger(n.get("exclu_usd") is None or (nombre(n["exclu_usd"]) and n["exclu_usd"] >= 0), f"{ou} : exclu")
        exiger(n.get("raison_exclusion") is None or texte(n["raison_exclusion"]), f"{ou} : raison")
        exiger(texte(n.get("mecanisme")), f"{ou} : mécanisme")
        exiger(liens(n.get("sources")) and est_date(n.get("verifie_le")), f"{ou} : sources ou date")
        c = n.get("circulation")
        exiger(isinstance(c, dict) and c.get("source") in STATUT_PAR_SOURCE, f"{ou} : source de circulation")
        exiger(est_date(c.get("date_debut")) and est_date(c.get("date_fin"))
               and nombre(c.get("debut")) and c["debut"] > 0 and nombre(c.get("fin")) and c["fin"] > 0,
               f"{ou} : circulation")
        exiger(c.get("note") is None or texte(c["note"]), f"{ou} : note de circulation")
        exiger(isinstance(c.get("sauts"), list), f"{ou} : sauts")
        for s in c["sauts"]:
            exiger(isinstance(s.get("dates"), list) and s["dates"] and all(est_date(j) for j in s["dates"])
                   and nombre(s.get("variation")) and isinstance(s.get("explique"), bool)
                   and (s.get("texte") is None or texte(s["texte"])) and (not s["explique"] or texte(s.get("texte")))
                   and liens(s.get("sources")), f"{ou} : saut {s.get('dates')}")
        r = c.get("regle_transition")
        exiger(r is None or (isinstance(r, dict)
                             and all(nombre(r.get(k)) and r[k] > 0 for k in ("fin_sans_hausses", "fin_sans_baisses"))
                             and all(note_sur_100(r.get(k)) for k in ("score_sans_hausses", "score_sans_baisses"))),
               f"{ou} : règle de transition")
    return objet


def texte_json(objet):
    return json.dumps(objet, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def generer():
    return valider(construire(lire(ICI / "pilote_v3_resultats.json"), lire(ICI / "pilote_v3_retenu.json")["projets"],
                              lire(ICI / "notes_e21_saisie.json"), lire(RACINE / "fiches.json")))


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
                  else f"{affiche(n['fourchette'][0])} à {affiche(n['fourchette'][1])}")
        print(f"{ident:12} {n['statut']:16} {valeur}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
