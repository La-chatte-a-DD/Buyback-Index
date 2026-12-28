"""Sauts de circulation communs à plusieurs tokens chez CoinGecko (preuve de la règle du 28/12/2026).

Écrit recherche/sauts_communs.json : pour chaque groupe de dates de SAUTS_COMMUNS (notes_e21.py), les
tokens touchés, avec leur circulation avant (market cap ÷ prix), la
première variation, la seconde et le solde. Liste des tokens : celle du fichier (nos fiches + des témoins
sans fiche). CoinGecko ne donne que les 365 derniers jours : le fichier garde les chiffres relevés le 27/12/2026.

Usage : python recherche/sauts_communs.py DOSSIER AAAA-MM-JJ
AAAA-MM-JJ est la date du relevé. DOSSIER contient les réponses brutes de CoinGecko (<identifiant>.json, adresse dans « url » du fichier).
"""

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import notes_e21

SORTIE = Path(__file__).with_name("sauts_communs.json")
URL = "https://api.coingecko.com/api/v3/coins/<identifiant>/market_chart?vs_currency=usd&days=365&interval=daily"
MINIMUM = 1  # % : première variation à partir de laquelle un token est listé


def lire_serie(chemin):
    """Circulation par jour, points de minuit UTC seulement."""
    data = json.loads(chemin.read_text(encoding="utf-8"))
    caps = dict(map(tuple, data["market_caps"]))
    return {str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): caps[t] / p
            for t, p in data["prices"] if t % 86_400_000 == 0 and p and caps.get(t)}


def veille(jour):
    return str(date.fromisoformat(jour) - timedelta(days=1))


def paire(offre, debut, fin):
    """Aller-retour d'un token entre deux dates, ou None s'il n'y en a pas."""
    jours = (veille(debut), debut, veille(fin), fin)
    if any(j not in offre for j in jours):
        return None
    avant, apres, avant_retour, retour = (offre[j] for j in jours)
    premiere, seconde = apres - avant, retour - avant_retour
    if abs(premiere) * 100 < MINIMUM * avant or premiere * seconde >= 0:
        return None
    solde = premiere + seconde
    return {"avant": round(avant), "premiere_variation": round(premiere), "seconde_variation": round(seconde),
            "solde": round(solde), "solde_pct_circulation": round(abs(solde) * 100 / avant, 2)}


def construire(series, releve_le):
    groupes = []
    for debut, fins in notes_e21.SAUTS_COMMUNS.items():
        for fin in fins:
            tokens = {i: r for i in sorted(series) if (r := paire(series[i], debut, fin))
                      and r["solde_pct_circulation"] < notes_e21.SOLDE_COMMUN_MAX}
            groupes.append({"dates": [debut, fin], "tokens": tokens})
    par_jour = {}
    for offre in series.values():
        for jour, v in offre.items():
            avant = offre.get(veille(jour))
            if avant and abs(v - avant) * 100 > 3 * avant:
                par_jour[jour] = par_jour.get(jour, 0) + 1
    jours = sorted({j for o in series.values() for j in o})
    return {"a_propos": "Produit par recherche/sauts_communs.py : tokens dont la circulation CoinGecko varie d'au moins "
                        f"{MINIMUM} % puis revient, aux mêmes dates, avec un solde inférieur à "
                        f"{notes_e21.SOLDE_COMMUN_MAX} % de la circulation d'avant.",
            "url": URL, "releve_le": releve_le, "tokens_etudies": sorted(series),
            "tokens_qui_bougent_de_plus_de_3_pct": {
                "moyenne_par_jour": round(sum(par_jour.values()) / len(jours), 2),
                "par_date": {j: par_jour.get(j, 0) for g in groupes for j in g["dates"]}},
            "groupes": groupes}


def main(arguments):
    if len(arguments) != 2:
        print(__doc__)
        return 1
    series = {f.stem: lire_serie(f) for f in sorted(Path(arguments[0]).glob("*.json"))}
    SORTIE.write_text(json.dumps(construire(series, str(date.fromisoformat(arguments[1]))), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{SORTIE.name} écrit : {len(series)} tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
