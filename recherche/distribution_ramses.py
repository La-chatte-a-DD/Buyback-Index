"""Montants réellement reversés aux détenteurs de RAM (RamsesX), grille E2.1, règle « manuel ».

DefiLlama compte les frais des pools au moment où ils sont attribués, sur plusieurs blockchains. Ici :
- HyperEVM : frais (NotifyReward) et incitations de vote (VotesIncentivized) reçus par tous les contrats de
  distribution du Voter (getAllFeeDistributors), un paiement à la fois, au prix du jour. Prix : bougies
  quotidiennes d'Hyperliquid, CoinGecko pour RAM et fBOMB ; parts de pools « WHYPE/RAM » et « hyperRAM » d'après
  leurs réserves au bloc du paiement ; les quelques tokens sans prix comptent pour 0 (liste dans le fichier) ;
- Robinhood Chain : la part du protocole rachète des tokens envoyés à l'adresse de burn. Le nœud gratuit ne donne
  que l'état actuel, sans les dates. On compare donc en tokens, pas en dollars :
  · depuis le 14/10/2026 (module de rachat de RAM) : RAM à l'adresse de burn aujourd'hui ÷ RAM que les montants de
    DefiLlama auraient achetés au prix de chaque jour. Ce taux est appliqué aux montants de DefiLlama ;
  · du 16/08 au 13/10/2026 (« Sarcophagus », r33 enterrés) : le montant de DefiLlama (217 228 $) est gardé tel quel. Il
    suffit qu'un r33 ait valu 0,99 RAM à l'achat pour le retrouver ; un r33 (xRAM liquide, qui capitalise ses gains)
    représente au moins un RAM bloqué, mais son prix de marché à l'époque n'est pas lisible ;
- Elysium : non compté. Le token racheté, « Elysium RAM », est un autre contrat, sans pont avec RAM d'après la
  documentation officielle (même règle que cvxCRV pour Convex). Ces frais restent dans les revenus.
- Arbitrum (4 933 $ chez DefiLlama, ancienne version de Ramses) : non mesuré, non compté.
Limites : le taux de Robinhood Chain couvre aussi les jours écoulés depuis la fin de la fenêtre. Note selon l'hypothèse :
environ 60 sans les r33, environ 67 si tous les montants de Robinhood Chain ont été dépensés.

Usage : python recherche/distribution_ramses.py   (5 à 10 minutes ; écrit distribution_ramses.json ; reporter ensuite les
        montants dans pilote_v3_retenu.json, règle « manuel »)
"""
import json
import math
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import circulation_lot3 as chaine
import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_ramses.json"
HYPEREVM, ROBINHOOD = chaine.HYPEREVM, "https://robinhood-rpc.publicnode.com"
VOTER = "0x9aab8C415aF5936b09C595B09B1ff15cbaDCD843"
DISTRIBUTEURS = "0x9f16daf9"  # getAllFeeDistributors()
PAIEMENTS = ["0x52977ea98a2220a03ee9ba5cb003ada08d394ea10155483c95dc2dc77a7eb24b",   # NotifyReward
             "0x4a1b99824c404164ed567bfb779dbdcd0367cf61723d7f537e4d1c28e63cb882"]   # VotesIncentivized
TRANCHE = 50_000
BURN = "0x000000000000000000000000000000000000dEaD"
RAM_ROBINHOOD, R33_ROBINHOOD = "0x5173D45A1191eE33cBB7D8c7e65f21B04eD54802", "0x4e5195469a0360f5dfe811730c9ccacff0a0feee"
SARCOPHAGE, MODULE = date(2026, 8, 16), date(2026, 10, 14)  # début des rachats de r33, puis de RAM
RATIO_R33_MAX = 1  # un r33 vaut au moins un RAM : au-delà, le montant compté ne serait plus justifié (voir l'en-tête)
HYPERRAM = "0x5555c2542836e7a6c8d3e133d5aa9773b65d5555"
PRODUITS = ("ramses-cl-v2", "ramses-legacy-v2", "ramses-dlmm")
RAM, WHYPE, FBOMB = ("0x555570a286f15ebdfe42b66ede2f724aa1ab5555", "0x5555555555555555555555555555555555555555",
                     "0xe1fb1bc7a6d1b067defe7f9ce01ab4b5c931803f")
# adresse : (nom, décimales, source du prix) ; source = 1 (dollar), "HL:" bougie Hyperliquid, "CG:" CoinGecko.
TOKENS = {
    RAM: ("RAM", 18, "CG:ramses"), WHYPE: ("WHYPE", 18, "HL:HYPE"), FBOMB: ("fBOMB", 18, "CG:fbomb"),
    "0xb88339cb7199b77e23db6e890353e22632ba630f": ("USDC", 6, 1), "0xb8ce59fc3717ada4c02eadf9682a9e934f625ebb": ("USDT0", 6, 1),
    "0x111111a1a0667d36bd57c0a9f569b98057111111": ("USDH", 6, 1), "0x5d3a1ff2b6bab83b63cd9ad0787074081a52ef34": ("USDe", 18, 1),
    "0xbe6727b535545c67d5caa73dea54865b92cf7907": ("UETH", 18, "HL:ETH"), "0x9fdbda0a5e284c32744d2f17ee5c74b284993463": ("UBTC", 8, "HL:BTC"),
    "0x068f321fa8fb9f0d135f290ef6a3e2813e1c8a29": ("USOL", 9, "HL:SOL"), "0x27ec642013bcb3d80ca3706599d3cda04f6f4452": ("UPUMP", 6, "HL:PUMP"),
    "0x33af3c2540ba72054e044efe504867b39ae421f5": ("UXPL", 18, "HL:XPL"), "0x9b498c3c8a0b8cd8ba1d9851d40d186f1872b44e": ("PURR", 18, "HL:PURR/USDC"),
    "0x000000000000780555bd0bca3791f89f9542c2d6": ("KNTQ", 18, "HL:@334"), "0x43cdd2ccbeb38eb62fdf54e17afbabf450ebbb01": ("ZAMA", 18, "HL:@292"),
    "0xac962fa04bf91b7fd0dc0c5c32414e0ce3c51e03": ("xHYPE", 18, "HL:HYPE"), "0xfd739d4e423301ce9385c1fb8850539d657c296d": ("kHYPE", 18, "HL:HYPE"),
    "0x9ba2edc44e0a4632eb4723e81d4142353e1bb160": ("vkHYPE", 18, "HL:HYPE"), "0xf4d9235269a96aadafc9adae454a0618ebe37949": ("XAUt0", 6, "HL:@182"),
}
# Parts de pools à deux tokens reçues comme frais. hyperRAM (xRAM liquide) est compté au prix d'un RAM : prudent, il en
# vaut un peu plus.
PARTS_DE_POOL = {"0xa33601b7811dc089cafeb7c7b97fc4c8271899b2", "0x04c8702fa0853aa77021880c8e7db8cdb69b59f6",
                 "0x5f5e466665397bd71f9ba595ce83e06593e51584"}


def bougies(coin):
    corps = {"type": "candleSnapshot", "req": {"coin": coin, "interval": "1d", "startTime": 1765000000000,
                                               "endTime": int(time.time() * 1000)}}
    requete = urllib.request.Request("https://api.hyperliquid.xyz/info", json.dumps(corps).encode(), {"Content-Type": "application/json"})
    for essai in range(8):
        try:
            with urllib.request.urlopen(requete, timeout=60) as reponse:
                return {str(datetime.fromtimestamp(b["t"] / 1000, timezone.utc).date()): (float(b["o"]) + float(b["c"])) / 2
                        for b in json.load(reponse)}
        except OSError:
            time.sleep(4 * (essai + 1))
    raise ValueError(f"bougies Hyperliquid introuvables : {coin}")


def prix_coingecko(ident):
    donnees = pilote.obtenir(pilote.url_coingecko(ident), f"CoinGecko {ident}", anomalies := [], gecko=True)
    if not donnees:
        raise ValueError(f"prix introuvables : {anomalies}")
    return {str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in donnees["prices"] if p}


def prix_du_jour(serie, jour):
    """Prix du jour, sinon dernier prix d'avant, sinon premier prix connu (l'API gratuite de CoinGecko s'arrête à 365 jours)."""
    if jour in serie:
        return serie[jour]
    avant = [j for j in serie if j < jour]
    return serie[max(avant)] if avant else serie[min(serie)]


def appel(rpc, contrat, donnees, bloc="latest"):
    return chaine.appel(rpc, "eth_call", [{"to": contrat, "data": donnees}, bloc])


def solde(rpc, token, adresse):
    return int(appel(rpc, token, chaine.BALANCE_OF + adresse[2:].lower().rjust(64, "0")), 16) / 10 ** 18


def paiements(debut, fin):
    """Paiements reçus par les contrats de distribution : [(jour, bloc, token, montant brut)]."""
    dernier = int(chaine.appel(HYPEREVM, "eth_blockNumber", []), 16)
    seconde = lambda j: int(datetime(j.year, j.month, j.day, tzinfo=timezone.utc).timestamp())
    t0, t1 = seconde(debut), seconde(fin + timedelta(1))
    b0, b1 = (chaine.premier_bloc(HYPEREVM, t, dernier) for t in (t0, t1))
    liste = appel(HYPEREVM, VOTER, DISTRIBUTEURS)[2:]
    contrats = ["0x" + liste[128 + 64 * i + 24:192 + 64 * i] for i in range(int(liste[64:128], 16))]
    lots = [(b, contrats[i:i + 10]) for b in range(b0, b1, TRANCHE) for i in range(0, len(contrats), 10)]

    def lire(lot):
        return chaine.appel(HYPEREVM, "eth_getLogs", [{"topics": [PAIEMENTS], "address": lot[1], "fromBlock": hex(lot[0]),
                                                       "toBlock": hex(min(lot[0] + TRANCHE, b1) - 1)}], essais=12)

    # Heure d'un paiement : entre deux blocs lus tous les 50 000 blocs (environ 13 heures).
    bornes = list(range(b0, b1, TRANCHE)) + [b1]
    with ThreadPoolExecutor(6) as groupe:
        heures = dict(zip(bornes, groupe.map(lambda b: chaine.horodatage(HYPEREVM, b), bornes)))
        evenements = [e for page in groupe.map(lire, lots) for e in page]
    resultat = []
    for e in evenements:
        bloc = int(e["blockNumber"], 16)
        a = b0 + (bloc - b0) // TRANCHE * TRANCHE
        b = min(a + TRANCHE, b1)
        heure = heures[a] + (bloc - a) * (heures[b] - heures[a]) / (b - a)
        resultat.append((str(datetime.fromtimestamp(heure, timezone.utc).date()), bloc, "0x" + e["topics"][2][-40:], int(e["data"][2:66], 16)))
    return resultat, contrats


def valeur_part(pool, bloc, jour, prix):
    """Valeur en dollars d'une part (10^18) d'un pool à deux tokens, d'après ses réserves au bloc du paiement."""
    reserves = appel(HYPEREVM, pool, "0x0902f1ac", hex(bloc))[2:]
    offre = chaine.nombre(HYPEREVM, pool, chaine.TOTAL_SUPPLY, bloc)
    total = 0
    for i, selecteur in enumerate(("0x0dfe1681", "0xd21220a7")):  # token0(), token1()
        token = "0x" + appel(HYPEREVM, pool, selecteur)[-40:]
        _, decimales, source = TOKENS[RAM if token == HYPERRAM else token]
        unitaire = 1 if source == 1 else prix_du_jour(prix[RAM if token == HYPERRAM else token], jour)
        total += int(reserves[64 * i:64 * i + 64], 16) / 10 ** decimales * unitaire
    return total / (offre / 10 ** 18)


def compte_par_chaine():
    """Holders Revenue de DefiLlama par blockchain et par jour : {chaine: {jour: dollars}}."""
    total = {}
    for produit in PRODUITS:
        donnees = pilote.obtenir(f"https://api.llama.fi/summary/fees/{produit}?dataType=dailyHoldersRevenue", produit, anomalies := [])
        if not donnees:
            raise ValueError(f"DefiLlama : {anomalies}")
        for t, chaines in donnees["totalDataChartBreakdown"]:
            jour = str(datetime.fromtimestamp(t, timezone.utc).date())
            for nom, v in chaines.items():
                jours = total.setdefault(nom, {})
                jours[jour] = jours.get(jour, 0) + (math.fsum(v.values()) if isinstance(v, dict) else v)
    return total


def prix_moyen(serie, jour):
    """Moyenne du prix à 0 h UTC du jour et du lendemain (le prix du RAM a doublé le 14/10/2026)."""
    lendemain = str(date.fromisoformat(jour) + timedelta(1))
    return (prix_du_jour(serie, jour) + prix_du_jour(serie, lendemain)) / 2


def taux_module(comptes, prix_ram, ram_brules):
    """RAM brûlés ÷ RAM que les montants comptés depuis le 14/10/2026 auraient achetés au prix moyen de chaque jour (au plus 1)."""
    attendus = math.fsum(v / prix_moyen(prix_ram, j) for j, v in comptes.items() if j >= str(MODULE))
    return min(1, ram_brules / attendus), attendus


def somme(jours, fin, n, depuis=None):
    debut = max(str(fin - timedelta(n - 1)), str(depuis) if depuis else "")
    return math.fsum(v for j, v in jours.items() if debut <= j <= str(fin))


def main():
    resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
    fin = date.fromisoformat(resultats["date_fin"])
    series = {s: prix_coingecko(s[3:]) if s[:3] == "CG:" else bougies(s[3:]) for s in sorted({t[2] for t in TOKENS.values() if t[2] != 1})}
    prix = {a: series[s] for a, (_, _, s) in TOKENS.items() if s != 1}
    liste, contrats = paiements(fin - timedelta(364), fin)
    jours, par_token, sans_prix = {}, {}, {}
    with ThreadPoolExecutor(6) as groupe:
        pools = [p for p in liste if p[2] in PARTS_DE_POOL]
        valeurs = dict(zip([(p[2], p[1]) for p in pools], groupe.map(lambda p: valeur_part(p[2], p[1], p[0], prix), pools)))
    for jour, bloc, token, montant in liste:
        if token in PARTS_DE_POOL:
            nom, usd = "parts de pools", montant / 10 ** 18 * valeurs[token, bloc]
        elif token in TOKENS:
            nom, decimales, source = TOKENS[token]
            usd = montant / 10 ** decimales * (1 if source == 1 else prix_du_jour(prix[token], jour))
        else:
            sans_prix[token] = sans_prix.get(token, 0) + 1
            continue
        jours[jour] = jours.get(jour, 0) + usd
        par_token[nom] = par_token.get(nom, 0) + usd
    comptes = compte_par_chaine()
    robinhood = comptes["Robinhood Chain"]
    brules, r33 = solde(ROBINHOOD, RAM_ROBINHOOD, BURN), solde(ROBINHOOD, R33_ROBINHOOD, BURN)
    taux, attendus = taux_module(robinhood, prix[RAM], brules)
    avant_module = {j: v for j, v in robinhood.items() if j < str(MODULE)}
    r33_equivalents = math.fsum(v / prix_moyen(prix[RAM], j) for j, v in avant_module.items())
    if r33_equivalents / r33 > RATIO_R33_MAX:
        raise ValueError(f"r33 enterrés ({r33:,.0f}) trop peu nombreux pour le montant compté ({r33_equivalents:,.0f} RAM)")
    periodes = {}
    for n in pilote.DUREES:
        p = {"hyperevm": somme(jours, fin, n), "robinhood_r33": somme(avant_module, fin, n),
             "robinhood_ram": somme(robinhood, fin, n, MODULE) * taux}
        periodes[f"{n}j"] = {**{k: round(v, 2) for k, v in p.items()}, "retenu": round(math.fsum(p.values()), 2),
                             "defillama_par_chaine": {c: round(somme(v, fin, n), 2) for c, v in comptes.items() if somme(v, fin, n)}}
    objet = {"a_propos": "Montants arrivés chez les détenteurs de RAM. Méthode : en-tête de recherche/distribution_ramses.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin),
             **{f"retenu_{n}j": periodes[f"{n}j"]["retenu"] for n in pilote.DUREES}, "periodes": periodes,
             "robinhood": {"ram_a_l_adresse_de_burn": brules, "ram_attendus": attendus, "taux_applique": taux,
                           "r33_a_l_adresse_de_burn": r33, "ram_attendus_avant_le_module": r33_equivalents, "ram_par_r33_necessaire": r33_equivalents / r33},
             "paiements_hyperevm": len(liste), "contrats_hyperevm": contrats,
             "par_token_usd": {k: round(v, 2) for k, v in sorted(par_token.items(), key=lambda x: -x[1])},
             "tokens_sans_prix_nombre_de_paiements": sans_prix, "hyperevm_par_jour": {j: round(v, 2) for j, v in sorted(jours.items())}}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: objet[k] for k in ("periodes", "robinhood", "paiements_hyperevm", "par_token_usd")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
