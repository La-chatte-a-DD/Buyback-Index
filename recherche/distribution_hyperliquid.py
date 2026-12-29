"""Montant reversé aux détenteurs de HYPE, sans les intérêts USDC pas encore versés (grille E2.1, règle « manuel »).

Depuis le 27/08/2026, DefiLlama ajoute aux revenus d'Hyperliquid les intérêts produits par les réserves
d'USDC (libellé « AQAv2 - USDC Yields »), comptés le jour où ils sont produits. Ils n'arrivent à
l'Assistance Fund, qui rachète des HYPE, qu'une fois par mois : l'API officielle montre un envoi d'USDC
depuis l'adresse système 0x5000…0000 le 04/10, le 03/11 et le 03/12/2026.
Sur les 9,64 M$ d'écart, 6,85 M$ ont été produits du 01 au 15/12 ; les 2,79 M$ restants portent sur les mois déjà versés
(DefiLlama compte un peu plus que ce qui arrive), sans explication trouvée.
Règle déjà appliquée à THORSwap : ce qui n'est pas encore versé ne compte pas, et comptera une fois versé.

Montant retenu sur une période = Holders Revenue de DefiLlama (données enregistrées par pilote_v3.py)
− intérêts comptés par DefiLlama pendant la période + USDC reçus de 0x5000…0000 pendant la période.
Exemple sur 365 jours : 724,8 M$ − 55,0 M$ + 45,4 M$ = 715,2 M$.
Les revenus ne changent pas : ces intérêts sont bien gagnés par le protocole.
Le reste du Holders Revenue (rachats payés par les frais, HYPE brûlés) n'est pas mesuré ici.

Usage : python recherche/distribution_hyperliquid.py   (écrit distribution_hyperliquid.json ; reporter ensuite
        les montants dans pilote_v3_retenu.json, règle « manuel »)
"""
import json
import math
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_hyperliquid.json"
API = "https://api.hyperliquid.xyz/info"
LIBELLES = "https://api.llama.fi/v2/chart/fees/protocol/hyperliquid/label-breakdown?dataType=dailyHoldersRevenue"
LIBELLE = "AQAv2 - USDC Yields"
FONDS = "0xfefefefefefefefefefefefefefefefefefefefe"      # Assistance Fund
PAYEUR = "0x5000000000000000000000000000000000000000"     # adresse système qui envoie les intérêts


def millisecondes(jour):
    return int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp() * 1000)


def demander(corps, essais=8):
    requete = urllib.request.Request(API, json.dumps(corps).encode(), {"Content-Type": "application/json"})
    for essai in range(essais):
        try:
            with urllib.request.urlopen(requete, timeout=60) as reponse:
                return json.load(reponse)
        except OSError as e:
            erreur = e
        time.sleep(4 * (essai + 1))
    raise ValueError(f"API Hyperliquid : pas de réponse ({erreur})")


def mouvements(debut, fin):
    """Tous les mouvements (hors funding) de l'Assistance Fund de debut à fin inclus. L'API répond par pages, dans
    l'ordre du temps : on repart de l'heure du dernier mouvement reçu, sans compter deux fois le même."""
    depart, arrivee, vus = millisecondes(debut), millisecondes(fin + timedelta(1)) - 1, {}
    while True:
        page = demander({"type": "userNonFundingLedgerUpdates", "user": FONDS, "startTime": depart, "endTime": arrivee})
        nouveaux = {json.dumps(m, sort_keys=True): m for m in page if json.dumps(m, sort_keys=True) not in vus}
        if not nouveaux:
            return list(vus.values())
        vus.update(nouveaux)
        depart = max(m["time"] for m in page)
        time.sleep(0.5)


def versements(liste):
    """Envois d'USDC de l'adresse système à l'Assistance Fund : [{jour, heure, usdc}]."""
    retenus = []
    for m in liste:
        d = m["delta"]
        if (d.get("type") == "send" and d.get("token") == "USDC" and d.get("user", "").lower() == PAYEUR
                and d.get("destination", "").lower() == FONDS):
            heure = datetime.fromtimestamp(m["time"] / 1000, timezone.utc)
            retenus.append({"jour": str(heure.date()), "heure": heure.isoformat(timespec="seconds"),
                            "usdc": float(d["amount"])})
    return sorted(retenus, key=lambda v: v["heure"])


def calculer(holders_revenue, interets, recus, fin):
    """Montants retenus par période. holders_revenue : {"365j": somme, ...} ; interets : {jour: $}."""
    resultat = {}
    for n in pilote.DUREES:
        debut = str(fin - timedelta(n - 1))
        comptes = math.fsum(v for j, v in interets.items() if debut <= j <= str(fin))
        verses = math.fsum(v["usdc"] for v in recus if debut <= v["jour"] <= str(fin))
        resultat[f"{n}j"] = {"holders_revenue": holders_revenue[f"{n}j"], "interets_comptes": round(comptes, 2),
                             "interets_verses": round(verses, 2),
                             "retenu": round(holders_revenue[f"{n}j"] - comptes + verses, 2)}
    return resultat


def main():
    resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
    fin = date.fromisoformat(resultats["date_fin"])
    hr = {f"{n}j": resultats["projets"]["hyperliquid"]["defillama"]["hyperliquid"]["HoldersRevenue"][f"{n}j"]["somme"]
          for n in pilote.DUREES}
    donnees = pilote.obtenir(LIBELLES, "DefiLlama hyperliquid / libellés", anomalies := [])
    interets = {str(datetime.fromtimestamp(ts, timezone.utc).date()): m[LIBELLE] for ts, m in donnees or [] if m.get(LIBELLE)}
    if not interets:
        raise ValueError(f"intérêts USDC introuvables chez DefiLlama : {anomalies}")
    premier = date.fromisoformat(min(interets))
    recus = versements(mouvements(premier, fin))
    if not recus:
        raise ValueError("aucun versement d'intérêts trouvé")
    periodes = calculer(hr, interets, recus, fin)
    objet = {"a_propos": "Intérêts USDC comptés par DefiLlama et réellement versés à l'Assistance Fund. Méthode : en-tête "
                         "de recherche/distribution_hyperliquid.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin),
             **{f"retenu_{n}j": periodes[f"{n}j"]["retenu"] for n in pilote.DUREES}, "periodes": periodes,
             "versements": recus, "interets_par_jour": {j: v for j, v in sorted(interets.items()) if j <= str(fin)},
             "adresses": {"assistance_fund": FONDS, "payeur": PAYEUR}, "sources": [API, LIBELLES]}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(periodes, indent=1), recus)
    return 0


if __name__ == "__main__":
    sys.exit(main())
