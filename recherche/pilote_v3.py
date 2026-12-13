"""Pilote E2.1, sans écriture dans les fichiers du site."""
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ICI = Path(__file__).resolve().parent
IDS = ("hyperliquid", "uniswap", "pump-fun", "thorchain", "meteora")
DUREES = (365, 90, 30)
MESURES = ("Fees", "Revenue", "HoldersRevenue")
NC = "non calculable"
ATTENTE = "à compléter"
JOUR = timedelta(days=1)


def dilution(debut, fin):
    if not debut or not fin:
        return NC
    return min(1, debut / fin)


def taux(montant, revenu, retenu=False):
    if montant is None and retenu:
        return ATTENTE
    if not revenu or montant is None:
        return NC
    return montant / revenu


def score(ratio, facteur):
    if isinstance(ratio, str):
        return ratio
    if facteur == NC:
        return NC
    return min(100, ratio * 100) * facteur


def fenetre(points, fin, duree, label, anomalies):
    valeurs = [points.get(fin - i * JOUR) for i in range(duree)]
    manque = valeurs.count(None)
    if manque:
        anomalies.append(f"{label} ({duree} j) — {manque} j sans donnée")
    total = sum(v for v in valeurs if v is not None) if manque < duree else None
    return {"somme": total, "jours_manquants": manque}


def obtenir(url, label, anomalies, gecko=False):
    requete = Request(url, headers={"User-Agent": "buyback-pilote/1.0"})
    for tentative in range(4):
        try:
            with urlopen(requete, timeout=30) as reponse:
                return json.load(reponse)
        except HTTPError as erreur:
            anomalies.append(f"{label} — {erreur}")
            if gecko and erreur.code == 429 and tentative < 3:
                time.sleep(60)
                continue
            break
        except (OSError, ValueError) as erreur:
            anomalies.append(f"{label} — {erreur}")
            break
    return {}


def serie(points, unite=1):
    return {datetime.fromtimestamp(ts / unite, timezone.utc).date(): v
            for ts, v in points if v is not None}


def llama(slug, fin, anomalies):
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
    return mesures


def circulation(ident, fin, anomalies):
    url = (f"https://api.coingecko.com/api/v3/coins/{ident}/market_chart"
           "?vs_currency=usd&days=365&interval=daily")
    label = f"{ident} / CoinGecko"
    data = obtenir(url, label, anomalies, gecko=True)
    prix = serie(data.get("prices", []), 1000)
    caps = serie(data.get("market_caps", []), 1000)
    debut = fin - 365 * JOUR
    offre = {j: caps[j] / p for j, p in prix.items()
             if debut <= j <= fin and p > 0 and caps.get(j, 0) > 0}
    debut = next((debut + i * JOUR for i in range(4) if debut + i * JOUR in offre), None)
    if debut is None:
        anomalies.append(f"{label} — circulation initiale introuvable jusqu’à J+3")
    if fin not in offre:
        anomalies.append(f"{label} — circulation absente le {fin}")
    brutes = alertes(offre)
    sauts, derives = evenements(brutes)
    return {"url": url, "circulation_debut": offre.get(debut),
            "date_debut_utilisee": str(debut) if debut else "introuvable",
            "alertes": brutes, "evenements": sauts, "derives_lentes": derives,
            "circulation_fin": offre.get(fin), "jours_manquants": 366 - len(offre),
            "facteur_dilution": dilution(offre.get(debut), offre.get(fin))}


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


def calculs(mesures, retenu, facteur):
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
        resultat[f"taux_retenu_{cle}"] = taux(retenu[f"retenu_{cle}"], denom, True)
    resultat["score_E2_brut"] = score(resultat["taux_HR_365j"], facteur)
    resultat["score_E21"] = score(resultat["taux_retenu_365j"], facteur)
    return resultat


def classement(projets):
    rangs = {}
    for cle in ("score_v2", "score_E2_brut", "score_E21"):
        valeurs = [p[cle] for p in projets.values()]
        if all(isinstance(v, (int, float)) for v in valeurs):
            rangs[cle] = {i: 1 + sum(v > p[cle] for v in valeurs)
                          for i, p in projets.items()}
        else:
            rangs[cle] = dict.fromkeys(projets, ATTENTE if ATTENTE in valeurs else NC)
    changements = {}
    for a, b in (("score_v2", "score_E2_brut"), ("score_E2_brut", "score_E21")):
        couples = [(rangs[a][i], rangs[b][i]) for i in projets]
        changements[f"{a} → {b}"] = (
            sum(x != y for x, y in couples)
            if all(isinstance(v, int) for paire in couples for v in paire) else NC)
    return rangs, changements


def afficher(v, pourcent=False):
    if v is None:
        return "—"
    if isinstance(v, str):
        return v
    return f"{v:.1%}" if pourcent else f"{v:,.1f}".replace(",", " ")


def markdown(rapport):
    lignes = ["# Pilote E2.1", "", f"Fin incluse (UTC) — {rapport['date_fin']}", ""]
    for ident, p in rapport["projets"].items():
        c = p["coingecko"]
        lignes.extend([f"## {p['nom']}", "",
                       f"Circulation ({c['date_debut_utilisee']}) — {afficher(c['circulation_debut'])} → "
                       f"{afficher(c['circulation_fin'])} · Dilution — {afficher(c['facteur_dilution'])}",
                       "", "| Slug | Jours | Fees ($) | Revenue ($) | HR ($) | Part des frais conservée | Taux HR | Retenu ($) | Taux retenu |",
                       "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for slug, mesures in p["defillama"].items():
            stats = p if slug == p["slug"] else p["calculs_parent"]
            for n in DUREES:
                cle = f"{n}j"
                valeurs = [afficher(mesures[m][cle]["somme"]) for m in MESURES]
                valeurs.extend([afficher(stats[f"part_frais_{cle}"], True),
                                afficher(stats[f"taux_HR_{cle}"], True),
                                afficher(p["retenu"][f"retenu_{cle}"]) if slug == p["slug"] else "—",
                                afficher(stats.get(f"taux_retenu_{cle}"), True)])
                periode = "30 (actuel)" if n == 30 else str(n)
                lignes.append("| " + " | ".join([slug, periode, *valeurs]) + " |")
        if "calculs_parent" in p:
            lignes.append(f"\nE2 brut du parent — {afficher(p['calculs_parent']['score_E2_brut'])}")
        lignes.append("")
    lignes.extend(["## Classement", "", "| Projet | v2 | Rang | E2 brut | Rang | E2.1 | Rang |",
                   "|---|---:|---:|---:|---:|---:|---:|"])
    for ident, p in rapport["projets"].items():
        ligne = [p["nom"]]
        for cle, rang in rapport["rangs"].items():
            ligne.extend([afficher(p[cle]), str(rang[ident])])
        lignes.append("| " + " | ".join(ligne) + " |")
    lignes.append("")
    for comparaison, nombre in rapport["changements"].items():
        lignes.append(f"- Changements de rang {comparaison} — {nombre}")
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
    return "\n".join(lignes) + "\n"


def lire(chemin):
    return json.loads(chemin.read_text(encoding="utf-8"))


def ecrire(chemin, objet, mode="w"):
    with chemin.open(mode, encoding="utf-8") as fichier:
        json.dump(objet, fichier, indent=2, ensure_ascii=False, allow_nan=False)
        fichier.write("\n")


def main():
    instant = datetime.now(timezone.utc)
    fin = instant.date() - JOUR
    items = {x[4]: x for x in lire(ICI.parent / "data.json")["items"]}
    fiches = {x["gecko_id"]: x for x in lire(ICI.parent / "fiches.json")["fiches"]}
    chemin = ICI / "pilote_v3_retenu.json"
    vide = {"retenu_365j": None, "retenu_90j": None, "retenu_30j": None,
            "exclu_365j": None, "raison_exclusion": None, "sources": []}
    retenus = lire(chemin)
    projets = {}
    anomalies = []
    for ident in IDS:
        nom, slug = items[ident][0], items[ident][5]
        mesures = {slug: llama(slug, fin, anomalies)}
        if ident == "thorchain":
            mesures["thorchain"] = llama("thorchain", fin, anomalies)
        if projets:
            time.sleep(6)
        c = circulation(ident, fin, anomalies)
        facteur = c["facteur_dilution"]
        projets[ident] = {
            "nom": nom, "slug": slug, "score_v2": fiches[ident]["score"],
            "defillama": mesures, "coingecko": c, "retenu": retenus[ident],
            **calculs(mesures[slug], retenus[ident], facteur),
        }
        if ident == "thorchain":
            parent = calculs(mesures["thorchain"], vide, facteur)
            projets[ident]["calculs_parent"] = {
                k: v for k, v in parent.items() if k.startswith(("taux_HR", "part_frais")) or k == "score_E2_brut"}
    rangs, changements = classement(projets)
    rapport = {"date_calcul": instant.isoformat(), "date_fin": fin.isoformat(),
               "date_debut_circulation": (fin - 365 * JOUR).isoformat(),
               "projets": projets, "rangs": rangs, "changements": changements,
               "anomalies": anomalies}
    ecrire(ICI / "pilote_v3_resultats.json", rapport)
    (ICI / "pilote_v3_resultats.md").write_text(markdown(rapport), encoding="utf-8")


if __name__ == "__main__":
    main()
