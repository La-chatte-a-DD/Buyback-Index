"""Simulation des règles de notation, version 3 (31/12/2026), sur tous les projets notés : note actuelle et note simulée.

Ce script ne change AUCUNE note du site : il sert à repérer les cas surprenants avant les mesures on-chain.

Calcul simulé, pour chaque projet, sur les 365 jours de la fenêtre du pilote :
- revenus = revenus actuels − primes de tiers (règle A1 bis) + travail payé que DefiLlama laisse hors des revenus (règle A2)
  + part versée à un autre token que DefiLlama laisse hors des revenus (règle A1) ;
- reversé = reversé actuel − primes de tiers + corrections écrites dans simulation_regles_entrees.json ;
- montant compté = le plus petit de (reversé, revenus) × (1 − part reçue par le projet) (règles R4 et B3) ;
- facteur = offre au début ÷ (offre au début + tokens entrés en circulation) (règles C1 et R2) ;
- note = montant compté ÷ revenus × facteur × 100.
Exemple : 100 $ de revenus dont 20 $ de primes de tiers, 60 $ reversés dont ces 20 $, la moitié au projet, offre de 90 plus 10
entrés : (40 × 0,5) ÷ 80 × 0,9 = 22,5.

Un token racheté puis versé aux détenteurs n'est ni sorti ni entré : l'offre ne change pas (Sky, Pendle, Origin). La part du projet
s'applique au total reversé : pour un projet qui brûle et distribue, la saisir en proportion de ce total.

Tokens entrés = offre à la fin − offre au début + tokens sortis pendant la période et retirés de l'offre de fin (brûlés avec les
revenus : montants de chaque jour ÷ prix du jour chez CoinGecko). Jamais moins de 0. CoinGecko ne garde que 365 jours : pour les
premiers jours de la fenêtre, on prend son premier prix (« premier_prix » dans le résultat).

Variante « intermédiaires » : note si les commissions des intermédiaires (parrains, interfaces, créateurs de tokens, plateformes), que
DefiLlama laisse hors des revenus, restaient elles aussi dans les revenus. La règle A2 ne tranche pas ce cas.

Fiabilité de chaque entrée : « lu » (blockchain, script ou fichier du dépôt cité), « defillama », « estime », « a_mesurer »
(un effet n'est pas encore compté, le plus souvent la part du projet, qui ne peut que baisser la note). La note simulée prend la
fiabilité de la moins sûre de ses entrées.

Usage : python recherche/simulation_regles.py --lire   (télécharge DefiLlama et CoinGecko, environ 3 minutes ; écrit
        simulation_regles_lectures.json)
        python recherche/simulation_regles.py          (calcule ; écrit simulation_regles.json et simulation_regles.md)
        python recherche/simulation_regles.py --verifier
"""
import json
import math
import sys
from datetime import datetime, timedelta, timezone

import pilote_v3 as pilote

ICI = pilote.ICI
ENTREES, LECTURES = ICI / "simulation_regles_entrees.json", ICI / "simulation_regles_lectures.json"
SORTIE, TABLEAU = ICI / "simulation_regles.json", ICI / "simulation_regles.md"
NOTES = ICI.parent / "notes_e21.json"
FIABILITES = ("lu", "defillama", "estime", "a_mesurer")  # de la plus sûre à la moins sûre
FAMILLES = ("primes_revenus", "primes_reverse", "travail", "autre_token", "intermediaires")  # libellés de DefiLlama


def somme(libelles, valeurs):
    """Somme des libellés demandés ; un libellé absent est une erreur de saisie, pas un 0."""
    absents = [x for x in libelles if x not in valeurs]
    if absents:
        raise ValueError(f"libellés absents de DefiLlama : {absents}")
    montants = [valeurs[x] for x in libelles]
    # fsum : même résultat avec toutes les versions de Python ; un total d'entiers reste un entier
    return math.fsum(montants) if any(isinstance(m, float) for m in montants) else sum(montants)


def tokens_sortis(montants, prix, part=1.0):
    """(tokens, nombre de jours sans prix) : dollars de chaque jour ÷ prix du jour ; premier prix connu pour les jours d'avant."""
    if not prix:
        raise ValueError("aucun prix")
    premier, total, sans = min(prix), 0.0, 0
    for jour, dollars in montants.items():
        if jour in prix:
            valeur = prix[jour]
        elif jour < premier:
            valeur, sans = prix[premier], sans + 1
        else:
            valeur = prix[max(j for j in prix if j < jour)]
        total += dollars / valeur
    return total * part, sans


def facteur(debut, entres):
    if not debut > 0 or entres < 0:
        raise ValueError("offre de départ nulle ou entrées négatives")
    return debut / (debut + entres)


def note(revenus, reverse, part_projet, f):
    if not revenus > 0 or reverse < 0 or not 0 <= part_projet <= 1 or not 0 < f <= 1:
        raise ValueError("revenus, reversé, part du projet ou facteur impossible")
    return min(reverse, revenus) * (1 - part_projet) / revenus * f * 100


def pire(fiabilites):
    return max(fiabilites, key=FIABILITES.index)


def simuler(entree, actuelle, lecture, offre_actuelle):
    """entree : réglage du projet ; actuelle : sa note E2.1 ; lecture : DefiLlama et prix ; offre_actuelle : (début, fin)."""
    libelles = {t: lecture["libelles"].get(t) or {} for t in ("Revenue", "HoldersRevenue", "SupplySideRevenue")}
    lu = lambda famille, type_: somme(entree.get(famille, []), libelles[type_])
    revenus, reverse = actuelle["revenus_usd"]["365j"], actuelle["retenu_usd"]["365j"]
    primes_revenus = entree["primes_usd"]["revenus"] if "primes_usd" in entree else lu("primes_revenus", "Revenue")
    primes_reverse = entree["primes_usd"]["reverse"] if "primes_usd" in entree else lu("primes_reverse", "HoldersRevenue")
    travail, autre = lu("travail", "SupplySideRevenue"), lu("autre_token", "SupplySideRevenue")
    travail += entree.get("travail_usd", 0)
    corrections = sum(c["montant"] for c in entree.get("corrections_reverse", []))
    r = revenus - primes_revenus + travail + autre
    h = reverse - primes_reverse + corrections
    offre, sans_prix = entree.get("offre", {}), 0
    debut, fin = offre.get("debut", offre_actuelle[0]), offre.get("fin", offre_actuelle[1])
    sortis = offre.get("sortis", 0)
    if "sortis_usd" in offre:
        montants = lecture["sortis_par_jour"]
        if not any(montants.values()):
            raise ValueError("aucun montant pour les tokens sortis")
        sortis, sans_prix = tokens_sortis(montants, lecture["prix"], offre["sortis_usd"].get("part", 1))
    entres = offre["entres"] if "entres" in offre else max(0.0, fin - debut + sortis)
    f = facteur(debut, entres)
    part = entree.get("part_projet", {"valeur": 0, "fiabilite": "lu"})  # absente : projet qui brûle, rien à déduire (règle B5)
    fiabilites = [part["fiabilite"], offre.get("fiabilite", "defillama"), entree.get("fiabilite_revenus", "defillama"),
                  *(c.get("fiabilite", "lu") for c in entree.get("corrections_reverse", []))]
    resultat = {
        "actuelle": actuelle["score"], "revenus_usd": r, "reverse_usd": h, "primes_retirees_usd": primes_reverse,
        "travail_ajoute_usd": travail, "autre_token_ajoute_usd": autre, "part_projet": part["valeur"],
        "offre_debut": debut, "tokens_entres": entres, "tokens_sortis": sortis, "facteur": f,
        "facteur_actuel": actuelle["facteur_dilution"], "premier_prix": sans_prix, "fiabilite": pire(fiabilites),
    }
    if entree.get("hors_notation"):
        return resultat | {"simulee": None, "avec_intermediaires": None, "motif": entree["hors_notation"]}
    resultat["simulee"] = note(r, h, part["valeur"], f)
    inter = lu("intermediaires", "SupplySideRevenue")
    resultat["avec_intermediaires"] = note(r + inter, h, part["valeur"], f) if inter else None
    resultat["intermediaires_usd"] = inter
    return resultat


def calculer(entrees, notes, lectures, resultats):
    notees = {i: n for i, n in notes["notes"].items() if n["score"] is not None}
    if set(entrees["projets"]) != set(notees):
        raise ValueError(f"entrées à revoir : {sorted(set(entrees['projets']) ^ set(notees))}")
    if lectures["date_fin"] != notes["date_fin"] or resultats["date_fin"] != notes["date_fin"]:
        raise ValueError("fenêtres différentes : relancer --lire")
    projets = {}
    for ident, entree in entrees["projets"].items():
        c = resultats["projets"][ident]["circulation_retenue"]
        try:
            projets[ident] = simuler(entree, notees[ident], lectures["projets"][ident], (c["debut"], c["fin"])) | {"remarque": entree["remarque"]}
        except (ValueError, KeyError) as e:
            raise ValueError(f"{ident} : {e!r}") from e
    return {"a_propos": "Simulation des règles de notation, version 3. Méthode : en-tête de recherche/simulation_regles.py. Aucune note du site n'est changée.",
            "date_debut": notes["date_debut"], "date_fin": notes["date_fin"], "projets": projets}


def un(v):
    return "Hors notation" if v is None else f"{v:.1f}".replace(".", ",")


def markdown(rapport, noms):
    lignes = ["# Simulation des règles de notation, version 3", "", f"Période : {rapport['date_debut']} → {rapport['date_fin']}. Aucune note du site n'est changée.",
              "Fiabilité : « lu » sur la blockchain, « defillama », « estime », « a_mesurer » (un effet n'est pas encore compté, le plus souvent la part du projet, qui ne peut que baisser la note).", "",
              "| Projet | Note actuelle | Note simulée | Avec les intermédiaires | Facteur actuel → simulé | Part du projet | Fiabilité | Remarque |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for ident, p in sorted(rapport["projets"].items(), key=lambda x: (x[1]["simulee"] is None, -(x[1]["simulee"] or 0))):
        inter = "" if p["avec_intermediaires"] is None else un(p["avec_intermediaires"])
        lignes.append(f"| {noms[ident]} | {un(p['actuelle'])} | {un(p['simulee'])} | {inter} | {p['facteur_actuel']:.3f} → {p['facteur']:.3f} | "
                      f"{p['part_projet'] * 100:.0f} % | {p['fiabilite']} | {p['remarque']} |")
    return "\n".join(lignes) + "\n"


def telecharger(entrees, reglages, date_fin):
    debut, projets, anomalies = datetime.fromisoformat(date_fin) - timedelta(364), {}, []
    dans = lambda points: {j: v for j, v in points.items() if str(debut.date()) <= j <= date_fin}
    for ident, entree in entrees["projets"].items():
        slug, ligne = reglages[ident]["defillama"], {"libelles": {}}
        for t in ("Revenue", "HoldersRevenue", "SupplySideRevenue"):
            d = pilote.obtenir(f"https://api.llama.fi/v2/chart/fees/protocol/{slug}/label-breakdown?dataType=daily{t}", f"{slug} {t}", anomalies)
            totaux, jours = {}, {}
            for instant, valeurs in d or []:
                jours[str(datetime.fromtimestamp(instant, timezone.utc).date())] = valeurs or {}
            for valeurs in dans(jours).values():
                for nom, v in valeurs.items():
                    totaux[nom] = totaux.get(nom, 0) + v
            ligne["libelles"][t] = {k: round(v, 2) for k, v in sorted(totaux.items())}
            sortis = entree.get("offre", {}).get("sortis_usd")
            if t == "HoldersRevenue" and sortis and sortis.get("libelles"):
                ligne["sortis_par_jour"] = {j: round(sum(v.get(x, 0) for x in sortis["libelles"]), 2) for j, v in sorted(dans(jours).items())}
        if entree.get("offre", {}).get("sortis_usd"):
            if "sortis_par_jour" not in ligne:
                d = pilote.obtenir(f"https://api.llama.fi/summary/fees/{slug}?dataType=dailyHoldersRevenue", slug, anomalies)
                ligne["sortis_par_jour"] = dans({str(datetime.fromtimestamp(a, timezone.utc).date()): b for a, b in d["totalDataChart"]})
            d = pilote.obtenir(pilote.url_coingecko(entree["offre"]["sortis_usd"]["coingecko"]), ident, anomalies, gecko=True)
            ligne["prix"] = dans({str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in d["prices"] if t % 86_400_000 == 0 and p})
        projets[ident] = ligne
        print(ident, flush=True)
    return {"a_propos": "Données téléchargées par recherche/simulation_regles.py --lire : totaux par libellé de DefiLlama sur la fenêtre, "
                        "montants des tokens sortis et prix de chaque jour.", "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "date_fin": date_fin, "anomalies": anomalies, "projets": projets}


def texte(objet):
    return json.dumps(objet, indent=1, ensure_ascii=False) + "\n"


def main(arguments):
    notes, entrees = pilote.lire(NOTES), pilote.lire(ENTREES)
    if "--lire" in arguments:
        lectures = telecharger(entrees, pilote.lire(ICI / "pilote_v3_projets.json")["projets"], notes["date_fin"])
        LECTURES.write_text(texte(lectures), encoding="utf-8", newline="\n")
        return 0
    rapport = calculer(entrees, notes, pilote.lire(LECTURES), pilote.lire(pilote.RESULTATS))
    noms = {f["id"]: f["nom"] for f in pilote.lire(ICI.parent / "fiches.json")["fiches"]}
    sorties = {SORTIE: texte(rapport), TABLEAU: markdown(rapport, noms)}
    if "--verifier" in arguments:
        faux = [f.name for f, t in sorties.items() if not f.exists() or f.read_text(encoding="utf-8") != t]
        print("à jour" if not faux else f"à relancer : {faux}")
        return 1 if faux else 0
    for fichier, contenu in sorties.items():
        fichier.write_text(contenu, encoding="utf-8", newline="\n")
    print(TABLEAU.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
