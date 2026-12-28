"""Montants réellement reversés aux détenteurs de THOR, lus on-chain (grille E2.1, règle « manuel »).

DefiLlama compte 75 % des frais de THORSwap (la règle annoncée : 55 % aux stakers, 20 % en rachat et burn),
sans mesurer les versements. Les frais passent par un contrat de distribution qui n'est pas appelé tous les
jours : entre le 15/05 et la mi-juillet, puis de septembre à début novembre 2026, presque rien n'a été versé.
Ce script mesure ce qui est arrivé, par pas de 5 jours alignés sur la fin de la fenêtre :
- uTHOR et yTHOR : hausse des récompenses USDC par part (accRewardPerShare) × parts en circulation ;
- vTHOR : hausse du nombre de THOR par part × parts en circulation × prix moyen de THOR sur le pas ;
- burn : THOR reçus par l'adresse 0x…dEaD × prix moyen de THOR sur le pas.
Exemple : du 01 au 15/01/2026, 30 910 $ + 26 430 $ + 38 375 $ aux stakers et 32 772 $ brûlés, soit 70,6 %
des 182 098 $ de revenus.
Prix : CoinGecko, 0 h UTC ; du 16 au 28/12/2025, que son API ne donne plus, un seul prix par pas (PRIX_AVANT).
Les frais encore en attente ne comptent pas tant qu'ils ne sont pas versés : 79 881 USDC le 15/12/2026 dans
l'ancien contrat de distribution V5, 0x335Fd459eADf098f8B2f26692936Ee3D5Bb425A2.

Usage : python recherche/distribution_thorswap.py   (écrit distribution_thorswap.json ; reporter ensuite les
        montants dans pilote_v3_retenu.json, règle « manuel »)
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import circulation_lot3 as chaine
import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_thorswap.json"
PAS = 5
THOR = chaine.TOKENS["thorswap"]["contrat"]
BURN = chaine.TOKENS["thorswap"]["exclus"]["adresse_de_burn"]
USDC = {"uTHOR": "0x34DeFF97889f3A6A483E3b9255cAFCB9a6e03588", "yTHOR": "0x8793CD69895C45b2d2474236b3Cb28FC5C764775"}
VTHOR = "0x815C23eCA83261b6Ec689b60Cc4a58b54BC24D8D"
ACC_REWARD_PER_SHARE, TOTAL_ASSETS = "0x939d6237", "0x01e1d114"
UNITE_USDC = 10 ** 30  # parts (18 décimales) × récompense par part (12) ; USDC à 6 décimales compris
PRIX_AVANT = {"2025-12-16": 0.08029153807497345, "2025-12-21": 0.07572484114593768, "2025-12-26": 0.06708992549674898}


def lire(jour, dernier):
    rpc = chaine.ETHEREUM
    bloc = chaine.premier_bloc(rpc, int(datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp()), dernier)
    n = lambda contrat, donnees: chaine.nombre(rpc, contrat, donnees, bloc)
    lecture = {"date": str(jour), "bloc": bloc, "vTHOR": [n(VTHOR, TOTAL_ASSETS), n(VTHOR, chaine.TOTAL_SUPPLY)],
               "burn": n(THOR, chaine.BALANCE_OF + BURN[2:].lower().rjust(64, "0"))}
    for nom, a in USDC.items():
        lecture[nom] = [n(a, ACC_REWARD_PER_SHARE), n(a, chaine.TOTAL_SUPPLY)]
    return lecture


def prix_moyen(prix, debut, fin):
    """Moyenne des prix connus de debut (inclus) à fin (exclu)."""
    connus = [prix[str(debut + timedelta(i))] for i in range((fin - debut).days) if str(debut + timedelta(i)) in prix]
    if not connus:
        raise ValueError(f"aucun prix du {debut} au {fin}")
    return sum(connus) / len(connus)


def pas(avant, apres, prix):
    """Dollars versés entre deux lectures."""
    debut, fin = date.fromisoformat(avant["date"]), date.fromisoformat(apres["date"])
    moyen = prix_moyen(prix, debut, fin)
    montants = {}
    for nom in USDC:
        parts = (avant[nom][1] + apres[nom][1]) / 2
        montants[nom] = (apres[nom][0] - avant[nom][0]) * parts / UNITE_USDC
    par_part = apres["vTHOR"][0] / apres["vTHOR"][1] - avant["vTHOR"][0] / avant["vTHOR"][1]
    montants["vTHOR"] = par_part * (avant["vTHOR"][1] + apres["vTHOR"][1]) / 2 / chaine.UNITE * moyen
    montants["burn"] = (apres["burn"] - avant["burn"]) / chaine.UNITE * moyen
    if min(montants.values()) < -1:
        raise ValueError(f"{avant['date']} : versement négatif {montants}")
    return {"du": avant["date"], "au_exclu": apres["date"], "prix_thor": moyen, **montants}


def total(etapes, n):
    """Somme des n derniers jours (n multiple du pas)."""
    if n % PAS:
        raise ValueError("durée non multiple du pas")
    return sum(e[k] for e in etapes[-(n // PAS):] for k in (*USDC, "vTHOR", "burn"))


def main():
    resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
    lendemain = date.fromisoformat(resultats["date_fin"]) + pilote.JOUR
    donnees = pilote.obtenir(pilote.url_coingecko("thorswap"), "CoinGecko thorswap", anomalies := [], gecko=True)
    if not donnees:
        raise ValueError(f"prix CoinGecko introuvables : {anomalies}")
    prix = dict(PRIX_AVANT)
    prix.update({str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in donnees["prices"]
                 if t % 86_400_000 == 0 and p})
    dernier = int(chaine.appel(chaine.ETHEREUM, "eth_blockNumber", []), 16)
    lectures = [lire(lendemain - timedelta(n), dernier) for n in range(365, -1, -PAS)]
    etapes = [pas(a, b, prix) for a, b in zip(lectures, lectures[1:])]
    objet = {"a_propos": "Versements lus on-chain. Méthode : en-tête de recherche/distribution_thorswap.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": resultats["date_fin"],
             **{f"retenu_{n}j": round(total(etapes, n), 2) for n in pilote.DUREES},
             "detail_365j": {k: round(sum(e[k] for e in etapes), 2) for k in (*USDC, "vTHOR", "burn")},
             "contrats": {**USDC, "vTHOR": VTHOR, "burn": BURN}, "rpc": chaine.ETHEREUM, "etapes": etapes,
             "lectures": lectures}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print({k: v for k, v in objet.items() if k.startswith(("retenu", "detail"))})
    return 0


if __name__ == "__main__":
    sys.exit(main())
