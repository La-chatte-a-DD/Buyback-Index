"""Vérifie on-chain la circulation d'AVNT (Veranta) publiée par CoinGecko, et date ses deux sauts qui
n'avaient pas d'explication.

Règle constatée : circulation de CoinGecko = 1 milliard − solde du contrat de déblocage, au token près. Le
chiffre d'un jour peut dater de la veille ou de l'avant-veille : c'est l'explication des deux jours d'écart
(EN_RETARD), où CoinGecko n'avait pas encore compté des mouvements déjà faits on-chain :
- du 17 au 19/04/2026 : 27 520 606 AVNT sortis le 16/04 à 15 h 13 UTC, revenus le 18/04 à 15 h 46 ;
- le 28/10/2026 : 24 511 972 AVNT sortis le 27/10 entre 23 h et minuit UTC, comptés le 29/10.
CoinGecko compte encore en circulation les AVNT envoyés à l'adresse de burn (lus ici à la fin).

Le script s'arrête si un autre jour s'écarte de plus de 0,001 % ou si les sorties du 27/10 n'expliquent pas
la hausse. Le point d'accès public de Base limite le débit : compter une dizaine de minutes.

Usage : python recherche/circulation_veranta.py   (écrit circulation_veranta.json ; la note utilise toujours
        la série CoinGecko, ce fichier sert de preuve)
"""
import json
import sys
import time
from datetime import datetime, timezone

import circulation_lot3 as lot3

RPC = "https://base.drpc.org"
AVNT = "0x696f9436b67233384889472cd7cd58a6fb5df4f1"
DEBLOCAGE = "0x463e616ccb0e92284297039fdb1317d192acca2f"
BURN = "0x000000000000000000000000000000000000dEaD"
OFFRE = 10 ** 9
TRANSFERT = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ECART_MAX = 0.00001  # 0,001 %
PAUSE = 2.5  # secondes entre deux lectures
GENESE = 1686789347  # heure du bloc 0 de Base
DEPART, FIN = "2025-12-18", "2026-12-15"  # premier jour utilisé pour la note, dernier jour de la période
DEPART_COINGECKO = 258028292  # prix et market cap relevés à des instants un peu différents : écart de 0,07 %
RELEVES = {  # circulation CoinGecko (market cap ÷ prix, 0 h UTC), relevée le 29/12/2026
    "2026-02-27": 258205903, "2026-03-01": 319958479, "2026-04-17": 319958479, "2026-05-06": 320158093,
    "2026-06-26": 327515157, "2026-08-07": 337802332, "2026-09-02": 352158341, "2026-10-01": 354811601,
    "2026-10-22": 362262312, "2026-10-28": 362617131, "2026-10-29": 387237537, FIN: 399575566,
}
EN_RETARD = {"2026-04-17": 27520606, "2026-10-28": 24511972}  # AVNT déjà sortis, pas encore comptés ce jour-là
SORTIES = ("2026-10-27T23:00:00+00:00", "2026-10-28T00:00:00+00:00")  # heure des sorties d'octobre


def verifier(lectures, sorties):
    """lectures : [{date, solde_deblocage, coingecko}] ; sorties : somme sortie pendant SORTIES."""
    ecarts = {}
    for x in lectures:
        ecarts[x["date"]] = OFFRE - x["solde_deblocage"] - x["coingecko"]
        if abs(ecarts[x["date"]] - EN_RETARD.get(x["date"], 0)) > ECART_MAX * x["coingecko"]:
            raise ValueError(f"{x['date']} : la règle ne redonne pas le chiffre de CoinGecko (écart {ecarts[x['date']]:,.0f})")
    if abs(EN_RETARD["2026-10-28"] - sorties) > 1:
        raise ValueError("les sorties du 27/10 n'expliquent pas l'écart du 28/10")
    return ecarts


def solde(adresse, bloc):
    time.sleep(PAUSE)
    return lot3.nombre(RPC, AVNT, lot3.BALANCE_OF + adresse[2:].lower().rjust(64, "0"), bloc) / lot3.UNITE


def heure(bloc):
    time.sleep(PAUSE)
    return lot3.horodatage(RPC, bloc)


def bloc_a(moment, dernier):
    """Premier bloc dont l'heure est au moins « moment » : calculé tant que Base faisait un bloc toutes les
    2 secondes (vérifié par son heure), sinon cherché par moitiés."""
    voulu = int(datetime.fromisoformat(moment).timestamp())
    bas, haut = 1, dernier
    calcule = -((GENESE - voulu) // 2)
    if calcule < dernier:
        if 0 <= heure(calcule) - voulu < 2:
            return calcule
        bas = calcule  # les blocs sont devenus plus rapprochés : le bon bloc est plus loin
    while bas < haut:
        milieu = (bas + haut) // 2
        if heure(milieu) < voulu:
            bas = milieu + 1
        else:
            haut = milieu
    return bas


def sorties_octobre(dernier):
    debut, fin = (bloc_a(m, dernier) for m in SORTIES)
    emetteur, total, nombre = "0x" + DEBLOCAGE[2:].rjust(64, "0"), 0, 0
    for b in range(debut, fin + 1, 100):  # 100 blocs au plus par requête
        time.sleep(PAUSE)
        for l in lot3.appel(RPC, "eth_getLogs", [{"address": AVNT, "topics": [TRANSFERT, emetteur],
                                                  "fromBlock": hex(b), "toBlock": hex(min(b + 99, fin))}]):
            total, nombre = total + int(l["data"], 16), nombre + 1
    return {"de": SORTIES[0], "a": SORTIES[1], "blocs": [debut, fin], "transferts": nombre, "avnt": total / lot3.UNITE}


def main():
    dernier = int(lot3.appel(RPC, "eth_blockNumber", []), 16)
    lectures, bloc = [], bloc_a(f"{DEPART}T00:00:00+00:00", dernier)
    depart = {"date": DEPART, "bloc": bloc, "circulation": OFFRE - solde(DEBLOCAGE, bloc), "coingecko": DEPART_COINGECKO}
    print(depart, flush=True)
    for jour, publiee in sorted(RELEVES.items()):
        bloc = bloc_a(f"{jour}T00:00:00+00:00", dernier)
        lectures.append({"date": jour, "bloc": bloc, "solde_deblocage": solde(DEBLOCAGE, bloc), "coingecko": publiee})
        print(lectures[-1], flush=True)
    sorties = sorties_octobre(dernier)
    ecarts = verifier(lectures, sorties["avnt"])
    objet = {"a_propos": "Circulation d'AVNT : contrôle on-chain du chiffre de CoinGecko. Méthode : en-tête de recherche/circulation_veranta.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rpc": RPC, "contrat": AVNT,
             "contrat_de_deblocage": DEBLOCAGE, "depart": depart, "lectures": [{**x, "ecart": ecarts[x["date"]]} for x in lectures],
             "sorties_du_27_octobre": sorties, "burn_fin": solde(BURN, lectures[-1]["bloc"])}
    (lot3.ICI / "circulation_veranta.json").write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n",
                                                       encoding="utf-8", newline="\n")
    print(sorties, "burn", objet["burn_fin"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
