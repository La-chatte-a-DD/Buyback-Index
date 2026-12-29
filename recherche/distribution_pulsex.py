"""PLSX réellement rachetés et brûlés par PulseX, lus on-chain (grille E2.1, règle « manuel »).

DefiLlama calcule la part des frais destinée au rachat de PLSX, sans vérifier les burns. Les frais arrivent
dans deux contrats (un pour PulseX v1, un pour PulseX v2) qui rachètent des PLSX puis les brûlent quand quelqu'un
les déclenche. Ce script additionne tous les PLSX détruits par ces deux contrats (transferts de PLSX vers
l'adresse zéro), jour par jour, au prix CoinGecko du jour.
Résultat du 28/12/2026 : jusqu'au 28/08/2026, les burns suivent les montants de DefiLlama ; ensuite, plus aucun
burn de ces contrats jusqu'à la fin de la fenêtre, alors que DefiLlama continue de compter.
Règle déjà appliquée à THORSwap : ce qui n'est pas encore versé ne compte pas, et comptera le jour du burn.
Les autres PLSX détruits pendant la fenêtre ne comptent pas : ils viennent des portefeuilles d'utilisateurs d'une
application tierce (contrat 0xb8394685e168b16707140c1f97475167ab5d2aec, 1,5 Md PLSX, soit 0,7 % du total), pas des
frais de PulseX ; leur total est écrit dans le fichier.

Prix d'un jour : moyenne du prix à 0 h UTC et de celui du lendemain ; avant le 29/12/2025, que l'API gratuite de
CoinGecko ne donne plus, dernier prix relevé (PRIX_AVANT).
Date d'un burn : heure estimée entre deux blocs lus tous les 10 000 blocs (environ 28 heures).

Usage : python recherche/distribution_pulsex.py   (environ 10 minutes ; écrit distribution_pulsex.json ; reporter
        ensuite les montants dans pilote_v3_retenu.json, règle « manuel »)
"""
import json
import math
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import circulation_lot3 as chaine
import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_pulsex.json"
RPC = "https://pulsechain-rpc.publicnode.com"
PLSX = "0x95B303987A60C71504D99Aa1b13B4DA07b0790ab"
CONTRATS = {"PulseX v1": "0xd46bd969d995a122ad5b803a45d309021a647b87",
            "PulseX v2": "0xd6ca7ee047a6f45d20d2962e4394e070cf27724f"}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ZERO = "0x" + "0" * 64
TRANCHE = 10_000  # blocs par lecture (maximum accepté par le nœud)
PRIX_AVANT = {"2025-12-16": 1.433450312791164e-05, "2025-12-18": 1.2035749029592747e-05,
              "2025-12-20": 1.30727606018086e-05, "2025-12-22": 1.325707621032198e-05,
              "2025-12-24": 1.26212687284637e-05, "2025-12-26": 1.2300093778328138e-05,
              "2025-12-28": 1.3376171689822233e-05}


def secondes(jour):
    return int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())


def lire_tranche(bornes):
    """Burns d'une tranche : [(émetteur, montant, heure estimée)]. bornes = (début, fin exclue)."""
    debut, fin = bornes
    t0, t1 = chaine.horodatage(RPC, debut), chaine.horodatage(RPC, fin)
    evenements = chaine.appel(RPC, "eth_getLogs", [{"address": PLSX, "topics": [TRANSFER, None, ZERO],
                                                    "fromBlock": hex(debut), "toBlock": hex(fin - 1)}], essais=12)
    return [("0x" + e["topics"][1][-40:], int(e["data"], 16), t0 + (int(e["blockNumber"], 16) - debut) * (t1 - t0) / (fin - debut))
            for e in evenements]


def prix_du_jour(prix, jour):
    """Moyenne des prix à 0 h du jour et du lendemain ; à défaut, dernier prix connu avant."""
    connus = [prix[str(j)] for j in (jour, jour + timedelta(1)) if str(j) in prix]
    if connus:
        return sum(connus) / len(connus)
    avant = [j for j in prix if j < str(jour)]
    if not avant or (jour - date.fromisoformat(max(avant))).days > 3:
        raise ValueError(f"pas de prix du PLSX pour le {jour}")
    return prix[max(avant)]


def par_jour(burns, prix):
    """{jour: {"plsx", "usd"}} pour les deux contrats de PulseX, et total des autres émetteurs."""
    jours, autres = {}, Counter()
    for emetteur, montant, heure in burns:
        if emetteur not in CONTRATS.values():
            autres[emetteur] += montant
            continue
        jour = str(datetime.fromtimestamp(heure, timezone.utc).date())
        jours[jour] = jours.get(jour, 0) + montant
    return ({j: {"plsx": m / 10 ** 18, "usd": m / 10 ** 18 * prix_du_jour(prix, date.fromisoformat(j))}
             for j, m in sorted(jours.items())}, {e: m / 10 ** 18 for e, m in autres.most_common()})


def total(jours, fin, n):
    debut = str(fin - timedelta(n - 1))
    return round(math.fsum(v["usd"] for j, v in jours.items() if debut <= j <= str(fin)), 2)


def main():
    resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
    fin = date.fromisoformat(resultats["date_fin"])
    donnees = pilote.obtenir(pilote.url_coingecko("pulsex"), "CoinGecko pulsex", anomalies := [], gecko=True)
    if not donnees:
        raise ValueError(f"prix CoinGecko introuvables : {anomalies}")
    prix = dict(PRIX_AVANT)
    prix.update({str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in donnees["prices"]
                 if t % 86_400_000 == 0 and p})
    dernier = int(chaine.appel(RPC, "eth_blockNumber", []), 16)
    premier = chaine.premier_bloc(RPC, secondes(fin - timedelta(364)), dernier)
    limite = chaine.premier_bloc(RPC, secondes(fin + timedelta(1)), dernier)
    tranches = [(b, min(b + TRANCHE, limite)) for b in range(premier, limite, TRANCHE)]
    with ThreadPoolExecutor(3) as groupe:
        burns = [b for liste in groupe.map(lire_tranche, tranches) for b in liste]
    jours, autres = par_jour(burns, prix)
    objet = {"a_propos": "PLSX rachetés et brûlés par les contrats de PulseX, lus on-chain. Méthode : en-tête de "
                         "recherche/distribution_pulsex.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin),
             **{f"retenu_{n}j": total(jours, fin, n) for n in pilote.DUREES},
             "plsx_brules": math.fsum(v["plsx"] for v in jours.values()),
             "nombre_de_burns": sum(e in CONTRATS.values() for e, _, _ in burns), "dernier_jour_de_burn": max(jours),
             "contrats": CONTRATS, "autres_burns_non_comptes_plsx": autres,
             "blocs": {"premier": premier, "fin_exclue": limite}, "rpc": RPC, "par_jour": jours}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print({k: v for k, v in objet.items() if k not in ("par_jour", "a_propos")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
