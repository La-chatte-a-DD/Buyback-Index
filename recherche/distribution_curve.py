"""Montants réellement reversés aux détenteurs de CRV bloqués (veCRV), grille E2.1, règle « manuel ».

DefiLlama compte deux choses dans le Holders Revenue de Curve :
1. les frais destinés aux veCRV, calculés par pool. Ici on lit ce qui est arrivé dans le contrat de distribution
   (FeeDistributor, en crvUSD) : tokens_per_week, le montant attribué à chaque semaine (jeudi à jeudi, UTC).
   Une semaine à cheval sur le bord de la période compte au prorata de ses jours ;
2. toutes les primes de vote payées par des tiers (« bribes »), y compris celles de Votium. Or Votium verse aux
   détenteurs de CVX bloqués, un autre token (elles sont déjà comptées dans la fiche Convex). Décision de Geoffrey du
   28/12/2026 : la part Votium est retirée des montants reversés ET des revenus de Curve.

Part Votium comptée par DefiLlama :
- jusqu'au 11/07/2026, sa source additionnait les primes réclamées jour après jour. Les primes veCRV y arrivaient le
  mercredi : le total des mercredis (6,56 M$) est proche des primes veCRV de la source actuelle sur ces jours
  (6,40 M$). On retire donc tout ce qui est compté les autres jours (4,02 M$), en vérifiant que ce total ne dépasse
  pas la valeur des tours de Votium payés dans la période, lue dans le contrat (4,78 M$ : tout n'est pas réclamé).
  C'est une estimation : la note serait de 79,4 en retirant la valeur entière des tours ;
- à partir du 12/07/2026, sa nouvelle source ajoute chaque tour de Votium en une fois, un lundi ou un mardi (jours de
  VOTIUM_DEPUIS), séparément des primes veCRV (mercredi ou jeudi) : on retire exactement ces montants. Certains
  étaient très incomplets chez DefiLlama (ex. 576 $ le 14/09) : on ne retire que ce qui a été compté.
Contrôle : chaque tour, valorisé ici, est comparé au montant que DefiLlama compte pour Convex (source différente,
llama.airforce) ; écart d'au plus 4 % par tour et 1 % sur le total, sinon le script s'arrête.
Les primes veCRV (Votemarket) restent celles de DefiLlama : montants ajoutés par les payeurs, réclamation non vérifiée ;
les 143 800 $ comptés le 23/09/2026 et de nouveau le 24/09 semblent un doublon (moins de 0,1 point, pas corrigé).

Usage : python recherche/distribution_curve.py   (écrit distribution_curve.json ; reporter ensuite les montants dans
        pilote_v3_retenu.json, règle « manuel » avec revenus_exclus)
"""
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import circulation_lot3 as chaine
import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_curve.json"
RPC = chaine.ETHEREUM
DISTRIBUTEUR = "0xD16d5eC345Dd86Fb63C6a9C43c517210F1027914"  # FeeDistributor crvUSD
VOTIUM = "0x63942E31E98f1833A234077f47880A66136a2D1e"
LIBELLES = "https://api.llama.fi/v2/chart/fees/protocol/{}/label-breakdown?dataType=dailyHoldersRevenue"
PRIMES_CURVE, PRIMES_CONVEX = "CurveDEX Bribes Revenue", "Bribes Revenue"
SEMAINE, TOUR = 7 * 86400, 14 * 86400
PREMIER_TOUR = 1347  # le tour n commence à (n + 1347) × 14 jours après le 01/01/1970, un jeudi à 0 h UTC
PAIEMENT = 19  # jours entre le début d'un tour et le mardi où il est compté
CHANGEMENT = date(2026, 7, 12)  # nouvelle source de primes chez DefiLlama
MERCREDI = 2  # date.weekday()
VOTIUM_DEPUIS = ("2026-07-21", "2026-08-04", "2026-08-18", "2026-08-31", "2026-09-14", "2026-09-29", "2026-10-12",
                 "2026-10-26", "2026-11-09", "2026-11-23", "2026-12-07")
# Tokens payés : identifiant CoinGecko, ou None pour un stablecoin compté à 1 $. ASF et SWAN : sans prix fiable, 0 $.
TOKENS = {
    "0x4e3fbd56cd56c3e72c1403e103b45db9da5b9d2b": ("CVX", 18, "convex-finance"),
    "0x419905009e4656fdc02418c7df35b1e61ed5f726": ("RSUP", 18, "resupply"),
    "0x04acaf8d2865c0714f79da09645c13fd2888977f": ("WFRAX", 18, "frax-share"),
    "0x01791f726b4103694969820be083196cc7c045ff": ("YB", 18, "yield-basis"),
    "0xdbdb4d16eda451d0503b854cf79d55697f90c8df": ("ALCX", 18, "alchemix"),
    "0xd533a949740bb3306d119cc777fa900ba034cd52": ("CRV", 18, "curve-dao-token"),
    "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2": ("WETH", 18, "ethereum"),
    "0x18084fba666a33d37592fa2633fd49a74dd93a88": ("tBTC", 18, "bitcoin"),
    "0x57ab1e0003f623289cd798b1824be09a793e4bec": ("reUSD", 18, None),
    "0x6440f144b7e50d6a8439336510312d2f54beb01d": ("BOLD", 18, None),
    "0x865377367054516e17014ccded1e7d814edc9ce4": ("DOLA", 18, None),
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": ("USDC", 6, None),
    "0xc0c17dd08263c16f6b64e772fb9b723bf1344ddf": ("pmUSD", 18, None),
    "0xcacd6fd266af91b8aed52accc382b4e165586e29": ("frxUSD", 18, None),
    "0xdac17f958d2ee523a2206206994597c13d831ec7": ("USDT", 6, None),
    "0xf939e0a03fb07f59a73314e73794be0e57ac1b4e": ("crvUSD", 18, None),
}
SANS_PRIX = {"0x59a529070fbb61e6d6c91f952ccb7f35c34cf8aa": "ASF", "0xd0a32f6d4850f9d6df7d4f8f84af1fcd3cf993cc": "SWAN"}
PRIX_AVANT = {"convex-finance": 1.82229705026784, "resupply": 0.2171748884706184, "frax-share": 0.6603199697832297,
              "yield-basis": 0.39156495125146606, "alchemix": 7.675989279350709}  # CoinGecko, 23/12/2025
TOKENS_PER_WEEK = "0xedf59997"        # tokens_per_week(uint256)
SELECTEURS = {"gaugesLength": "0x23281dfb", "roundGauges": "0x0033ad8b", "incentivesLength": "0xdd07b719",
              "incentives": "0x70dfab6c"}


def mot(x):
    return (x[2:].lower() if isinstance(x, str) else f"{x:x}").rjust(64, "0")


def lire(contrat, selecteur, *arguments):
    """Valeurs (mots de 32 octets) renvoyées par le contrat, au dernier bloc."""
    reponse = chaine.appel(RPC, "eth_call", [{"to": contrat, "data": selecteur + "".join(map(mot, arguments))}, "latest"], essais=15)[2:]
    return [reponse[i:i + 64] for i in range(0, len(reponse), 64)]


def jour_de(secondes):
    return datetime.fromtimestamp(secondes, timezone.utc).date()


def frais_par_periode(semaines, fin, n):
    """crvUSD des semaines {jeudi: montant} qui tombent dans les n jours finissant à fin, au prorata des jours."""
    debut, somme = fin - timedelta(n - 1), 0
    for jeudi, montant in semaines.items():
        jours = sum(debut <= jeudi + timedelta(i) <= fin for i in range(7))
        somme += montant * jours / 7
    return somme


def tour(n):
    """Primes déposées pour un tour de Votium : [(token, montant net)]."""
    gauges = ["0x" + lire(VOTIUM, SELECTEURS["roundGauges"], n, i)[0][-40:]
              for i in range(int(lire(VOTIUM, SELECTEURS["gaugesLength"], n)[0], 16))]
    primes = []
    for g in gauges:
        for i in range(int(lire(VOTIUM, SELECTEURS["incentivesLength"], n, g)[0], 16)):
            r = lire(VOTIUM, SELECTEURS["incentives"], n, g, i)
            primes.append(("0x" + r[0][-40:], int(r[1], 16)))
    return primes


def valeur(primes, jour, prix):
    """Valeur en dollars d'un tour au prix du jour de paiement."""
    somme = 0
    for token, montant in primes:
        if token in SANS_PRIX:
            continue
        _, decimales, ident = TOKENS[token]
        somme += montant / 10 ** decimales * (1 if ident is None else prix[ident][str(jour)])
    return somme


def part_votium(tours, primes_curve, fin, n):
    """Montant de Votium que DefiLlama a compté pour Curve dans les n jours finissant à fin (voir l'en-tête)."""
    debut = fin - timedelta(n - 1)
    dans = {date.fromisoformat(j): v for j, v in primes_curve.items() if str(debut) <= j <= str(fin)}
    avant = math.fsum(v for j, v in dans.items() if j < CHANGEMENT and j.weekday() != MERCREDI)
    plafond = math.fsum(t["usd"] for t in tours if debut <= date.fromisoformat(t["paye_le"]) < CHANGEMENT)
    if avant > plafond:
        raise ValueError(f"Votium avant le {CHANGEMENT} : {avant:,.0f} $ comptés, plus que la valeur des tours ({plafond:,.0f} $)")
    return avant + math.fsum(v for j, v in dans.items() if str(j) in VOTIUM_DEPUIS)


def libelle(slug, nom):
    donnees = pilote.obtenir(LIBELLES.format(slug), f"DefiLlama {slug} / libellés", anomalies := [])
    if not donnees:
        raise ValueError(f"libellés de DefiLlama introuvables : {anomalies}")
    return {str(jour_de(t)): m[nom] for t, m in donnees if m.get(nom)}


def main():
    resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
    fin = date.fromisoformat(resultats["date_fin"])
    debut = fin - timedelta(364)
    curve = resultats["projets"]["curve"]["defillama"]["curve-finance"]
    jeudis = [jour_de(t) for t in range(0, 4_000_000_000, SEMAINE) if debut - timedelta(6) <= jour_de(t) <= fin]
    with ThreadPoolExecutor(2) as groupe:
        semaines = dict(zip(jeudis, groupe.map(
            lambda j: int(lire(DISTRIBUTEUR, TOKENS_PER_WEEK, (j - date(1970, 1, 1)).days * 86400)[0], 16) / 10 ** 18, jeudis)))
        numeros = [n for n in range(100, 400)
                   if debut <= jour_de((n + PREMIER_TOUR) * TOUR) + timedelta(PAIEMENT) <= fin]
        primes = dict(zip(numeros, groupe.map(tour, numeros)))
    inconnus = {t for p in primes.values() for t, _ in p} - set(TOKENS) - set(SANS_PRIX)
    if inconnus:
        raise ValueError(f"tokens de Votium sans prix prévu : {inconnus}")
    prix = {}
    for ident in sorted({i for _, _, i in TOKENS.values() if i}):
        donnees = pilote.obtenir(pilote.url_coingecko(ident), f"CoinGecko {ident}", anomalies := [], gecko=True)
        if not donnees:
            raise ValueError(f"prix introuvables : {anomalies}")
        prix[ident] = {str(jour_de(t / 1000)): p for t, p in donnees["prices"] if t % 86_400_000 == 0 and p}
        if ident in PRIX_AVANT:
            prix[ident].setdefault("2025-12-23", PRIX_AVANT[ident])
    primes_curve, primes_convex = libelle("curve-finance", PRIMES_CURVE), libelle("convex-finance", PRIMES_CONVEX)
    tours = []
    for n in numeros:
        paye = jour_de((n + PREMIER_TOUR) * TOUR) + timedelta(PAIEMENT)
        proche = [v for j, v in primes_convex.items() if abs((date.fromisoformat(j) - paye).days) <= 1]
        if len(proche) != 1:
            raise ValueError(f"tour {n} : montant de Convex introuvable autour du {paye}")
        usd = valeur(primes[n], paye, prix)
        tours.append({"tour": n, "paye_le": str(paye), "usd": round(usd, 2), "defillama_convex": proche[0],
                      "ecart_pct": round((usd / proche[0] - 1) * 100, 2),
                      "sans_prix": sorted({SANS_PRIX[t] for t, _ in primes[n] if t in SANS_PRIX})})
    ecart = math.fsum(t["usd"] for t in tours) / math.fsum(t["defillama_convex"] for t in tours) - 1
    if max(abs(t["ecart_pct"]) for t in tours) > 4 or abs(ecart) > 0.01:
        raise ValueError(f"tours de Votium trop différents de ceux de Convex : total {ecart:.2%}, {tours}")
    periodes = {}
    for n in pilote.DUREES:
        cle = f"{n}j"
        d = str(fin - timedelta(n - 1))
        toutes = math.fsum(v for j, v in primes_curve.items() if d <= j <= str(fin))
        frais, votium = frais_par_periode(semaines, fin, n), part_votium(tours, primes_curve, fin, n)
        periodes[cle] = {"frais_mesures": round(frais, 2), "primes_defillama": round(toutes, 2),
                         "part_votium": round(votium, 2), "primes_veCRV": round(toutes - votium, 2),
                         "holders_revenue_defillama": curve["HoldersRevenue"][cle]["somme"],
                         "revenus_defillama": curve["Revenue"][cle]["somme"],
                         "retenu": round(frais + toutes - votium, 2)}
    objet = {"a_propos": "Frais arrivés chez les veCRV et primes de vote sans la part Votium. Méthode : en-tête de "
                         "recherche/distribution_curve.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin),
             **{f"retenu_{n}j": periodes[f"{n}j"]["retenu"] for n in pilote.DUREES},
             **{f"revenus_exclus_{n}j": periodes[f"{n}j"]["part_votium"] for n in pilote.DUREES}, "periodes": periodes,
             "ecart_total_tours_pct": round(ecart * 100, 3), "contrats": {"FeeDistributor": DISTRIBUTEUR, "Votium": VOTIUM},
             "rpc": RPC, "semaines_crvusd": {str(j): m for j, m in semaines.items()}, "tours_votium": tours}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"periodes": periodes, "ecart": ecart}, indent=1))
    for t in tours:
        print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
