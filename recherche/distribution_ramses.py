"""Montants réellement reversés aux détenteurs de RAM (RamsesX), grille E2.1, règle « manuel ».

DefiLlama compte les frais des pools au moment où ils sont attribués, sur plusieurs blockchains. Ici :
- HyperEVM : frais (NotifyReward) et incitations de vote (VotesIncentivized) reçus par tous les contrats de
  distribution du Voter (getAllFeeDistributors), un paiement à la fois, au prix du jour. Prix : bougies
  quotidiennes d'Hyperliquid, CoinGecko pour RAM et fBOMB ; parts de pools « WHYPE/RAM » et « hyperRAM » d'après
  leurs réserves au bloc du paiement ; les quelques tokens sans prix comptent pour 0 (liste dans le fichier) ;
- Robinhood Chain : la part du protocole finit en tokens envoyés à l'adresse de burn. Le solde de cette adresse est lu
  chaque jour à 0 h UTC (robinhood.drpc.org garde l'historique) ; les tokens brûlés dans la journée sont comptés au
  prix moyen du jour :
  · du 16/08 au 14/10/2026 (« Sarcophagus ») : r33 (xRAM liquide), brûlés par des utilisateurs (dont un signataire du
    Safe du projet) qui reçoivent en échange les frais accumulés. Prix = prix du RAM × prix du r33 en RAM dans le pool r33/RAM le plus liquide ce jour-là ;
  · depuis le 14/10/2026 (module de rachat) : RAM achetés puis brûlés dans la même transaction ;
  · 1 000 000 r33 brûlés le 02/09/2026 par le Safe du projet, sans frais reçus en échange, ne sont pas comptés : rien ne les relie
    aux revenus du protocole (BURNS_HORS_FRAIS) ;
- Elysium : non compté. Le token racheté, « Elysium RAM », est un autre contrat, sans pont avec RAM d'après la
  documentation officielle (même règle que cvxCRV pour Convex). Ces frais restent dans les revenus.
- Arbitrum (4 933 $ chez DefiLlama, ancienne version de Ramses) : non mesuré, non compté.
Limites : les prix sont lus une fois par jour. Les jours où aucun pool r33/RAM n'a de liquidité à 0 h UTC, le dernier prix
connu est repris (le premier prix connu avant le 19/08/2026). Le 31/08 et le 14/10/2026, où le prix du RAM a fortement
varié dans la journée, des prix lus heure par heure donneraient une note de 66,9 au lieu de 67,0.

Usage : python recherche/distribution_ramses.py   (5 à 10 minutes ; écrit distribution_ramses.json ; reporter ensuite les
        montants dans pilote_v3_retenu.json, règle « manuel »)
        python recherche/distribution_ramses.py --robinhood   (relit seulement Robinhood Chain, même fenêtre)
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
HYPEREVM, ROBINHOOD = chaine.HYPEREVM, "https://robinhood.drpc.org"
VOTER = "0x9aab8C415aF5936b09C595B09B1ff15cbaDCD843"
DISTRIBUTEURS = "0x9f16daf9"  # getAllFeeDistributors()
PAIEMENTS = ["0x52977ea98a2220a03ee9ba5cb003ada08d394ea10155483c95dc2dc77a7eb24b",   # NotifyReward
             "0x4a1b99824c404164ed567bfb779dbdcd0367cf61723d7f537e4d1c28e63cb882"]   # VotesIncentivized
TRANCHE = 50_000
BURN = "0x000000000000000000000000000000000000dEaD"
RAM_ROBINHOOD, R33_ROBINHOOD = "0x5173D45A1191eE33cBB7D8c7e65f21B04eD54802", "0x4e5195469a0360f5dfe811730c9ccacff0a0feee"
SARCOPHAGE, MODULE = date(2026, 8, 16), date(2026, 10, 14)  # début des rachats de r33, puis de RAM
POOLS_R33 = ("0xe8bcb3243c79d313f6d6f168f4237989b1648f5c", "0xb2f5a2eef7cca3d0057f95352b2d0cf6e084bb96")  # r33/RAM, r33 = token0
BURNS_HORS_FRAIS = {"2026-09-02": 1_000_000}  # r33 ; tx 0xabbbb418108aa61814a39abfcd81760c6bbb6cc59957f99f9f5e18cc71091423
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


def blocs_des_jours(rpc, jours):
    """Premier bloc de chaque jour (0 h UTC, à 2 secondes près), par interpolation : {jour: bloc}."""
    dernier = int(chaine.appel(rpc, "eth_blockNumber", []), 16)
    t1, tn = chaine.horodatage(rpc, 1), chaine.horodatage(rpc, dernier)

    def chercher(jour):
        voulu = int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())
        if not t1 < voulu <= tn:
            raise ValueError(f"{jour} : hors de l'historique de la chaîne")
        a, ta, b, tb = 1, t1, dernier, tn
        while b - a > 1 and not 0 <= tb - voulu <= 2:
            m = min(b - 1, max(a + 1, a + round((voulu - ta) / (tb - ta) * (b - a))))
            t = chaine.horodatage(rpc, m)
            if t < voulu:
                a, ta = m, t
            else:
                b, tb = m, t
        return b

    with ThreadPoolExecutor(3) as groupe:
        return dict(zip(map(str, jours), groupe.map(chercher, jours)))


def solde(token, adresse, bloc):
    """Solde sur Robinhood Chain ; 0 si le token n'est pas encore déployé."""
    reponse = appel(ROBINHOOD, token, chaine.BALANCE_OF + adresse[2:].lower().rjust(64, "0"), hex(bloc))
    return int(reponse, 16) / 10 ** 18 if len(reponse) == 66 else 0


def prix_r33(bloc):
    """Prix d'un r33 en RAM dans le pool r33/RAM le plus liquide au bloc donné ; None si aucun n'a de liquidité."""
    lus = []
    for pool in POOLS_R33:
        etat = appel(ROBINHOOD, pool, "0x3850c7bd", hex(bloc))  # slot0()
        if len(etat) >= 66:
            liquidite = int(appel(ROBINHOOD, pool, "0x1a686502", hex(bloc)), 16)  # liquidity()
            lus.append((liquidite, (int(etat[2:66], 16) / 2 ** 96) ** 2))
    return max(lus)[1] if lus and max(lus)[0] else None


def burns_robinhood(fin):
    """Tokens arrivés chaque jour à l'adresse de burn : {jour: {"r33", "ram", "ram_par_r33"}}."""
    jours = [SARCOPHAGE + timedelta(i) for i in range((fin - SARCOPHAGE).days + 2)]
    blocs = blocs_des_jours(ROBINHOOD, jours)
    with ThreadPoolExecutor(3) as groupe:
        r33, ram = (list(groupe.map(lambda j: solde(t, BURN, blocs[str(j)]), jours)) for t in (R33_ROBINHOOD, RAM_ROBINHOOD))
        r33[0] = 0  # tout ce qui est brûlé avant le premier relevé (60 r33) compte le premier jour
        ratios = list(groupe.map(lambda j: prix_r33(blocs[str(j)]) if j <= MODULE else None, jours[:-1]))
    dernier_ratio = next(x for x in ratios if x)
    resultat = {}
    for i, jour in enumerate(jours[:-1]):
        dernier_ratio = ratios[i] or dernier_ratio
        resultat[str(jour)] = {"r33": r33[i + 1] - r33[i], "ram": ram[i + 1] - ram[i], "ram_par_r33": dernier_ratio}
    return resultat


def valeur_burns(burns, prix_ram):
    """Valeur au prix moyen du jour : ({jour: dollars de r33}, {jour: dollars de RAM}), sans BURNS_HORS_FRAIS."""
    r33 = {j: (b["r33"] - BURNS_HORS_FRAIS.get(j, 0)) * b["ram_par_r33"] * prix_moyen(prix_ram, j) for j, b in burns.items()}
    if min(r33.values()) < 0:
        raise ValueError("burn hors frais plus grand que les r33 brûlés ce jour-là")
    return r33, {j: b["ram"] * prix_moyen(prix_ram, j) for j, b in burns.items()}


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


def somme(jours, fin, n):
    debut = str(fin - timedelta(n - 1))
    return math.fsum(v for j, v in jours.items() if debut <= j <= str(fin))


def lire_hyperevm(fin):
    """Paiements reçus par les votants sur HyperEVM, en dollars par jour, et leur détail."""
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
    return {"paiements_hyperevm": len(liste), "contrats_hyperevm": contrats,
            "par_token_usd": {k: round(v, 2) for k, v in sorted(par_token.items(), key=lambda x: -x[1])},
            "tokens_sans_prix_nombre_de_paiements": sans_prix, "hyperevm_par_jour": {j: round(v, 2) for j, v in sorted(jours.items())}}


def main(arguments=()):
    fin = date.fromisoformat(json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))["date_fin"])
    maintenant = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if "--robinhood" in arguments:
        ancien = json.loads(SORTIE.read_text(encoding="utf-8"))
        if ancien["date_fin"] != str(fin):
            raise ValueError("fenêtre différente : relancer sans --robinhood")
        hyperevm = {k: ancien[k] for k in ("paiements_hyperevm", "contrats_hyperevm", "par_token_usd",
                                           "tokens_sans_prix_nombre_de_paiements", "hyperevm_par_jour")}
        lu_le = ancien.get("hyperevm_lu_le", ancien["calcule_le"])
    else:
        hyperevm, lu_le = lire_hyperevm(fin), maintenant
    burns = burns_robinhood(fin)
    r33, ram = valeur_burns(burns, prix_coingecko("ramses"))
    comptes = compte_par_chaine()
    periodes = {}
    for n in pilote.DUREES:
        p = {"hyperevm": somme(hyperevm["hyperevm_par_jour"], fin, n), "robinhood_r33": somme(r33, fin, n), "robinhood_ram": somme(ram, fin, n)}
        periodes[f"{n}j"] = {**{k: round(v, 2) for k, v in p.items()}, "retenu": round(math.fsum(p.values()), 2),
                             "defillama_par_chaine": {c: round(somme(v, fin, n), 2) for c, v in comptes.items() if somme(v, fin, n)}}
    robinhood = {j: {**{k: round(v, 6) for k, v in b.items()}, "usd": round(r33[j] + ram[j], 2),
                     "defillama_usd": round(comptes["Robinhood Chain"].get(j, 0), 2)} for j, b in burns.items()}
    objet = {"a_propos": "Montants arrivés chez les détenteurs de RAM. Méthode : en-tête de recherche/distribution_ramses.py.",
             "calcule_le": maintenant, "hyperevm_lu_le": lu_le, "date_fin": str(fin),
             **{f"retenu_{n}j": periodes[f"{n}j"]["retenu"] for n in pilote.DUREES}, "periodes": periodes,
             "burns_hors_frais_r33": BURNS_HORS_FRAIS, "robinhood_par_jour": robinhood, **hyperevm}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(periodes, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
