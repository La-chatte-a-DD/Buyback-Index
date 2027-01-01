"""Preuve on-chain : tous les SPK que compte build.py (RACHATS_LUS) viennent d'achats sur le marché.

Lit un par un les SPK arrivés sur le multisig des rachats de Spark, du 04/12/2026 au 01/01/2027, et les range par expéditeur.
Le premier bloc suit l'arrivée du stock de l'ancienne adresse (31,0 M SPK, bloc 26559387), qui n'est pas un rachat du mois.

Contrôle : recherche/test_build.py (TestRachatsLus).
Usage : python recherche/rachats_spark.py   (écrit recherche/rachats_spark.json ; environ dix minutes, le nœud gratuit refuse souvent)
"""
import json
from concurrent.futures import ThreadPoolExecutor

import relecture_lot1 as lot1
from relecture_lot1 import TRANSFER, heure, rpc
from relecture_lot4 import MULTISIG_SPK, SPK, patient
from relecture_lot5 import sujet

FICHIER = lot1.FICHIER.parent / "rachats_spark.json"
NOEUD, PREMIER, DERNIER = lot1.ETHEREUM, 26559388, 26758736
NOMS = {"0x9008d19f58aabd9ed0d60971565aa8510560ab41": "contrat de règlement de CoW Protocol (achats sur le marché)"}


def page(debut):
    filtre = {"address": SPK, "topics": [TRANSFER, None, sujet(MULTISIG_SPK)], "fromBlock": hex(debut), "toBlock": hex(min(debut + 99, DERNIER))}
    return patient(rpc, NOEUD, "eth_getLogs", [filtre])


if __name__ == "__main__":
    with ThreadPoolExecutor(8) as groupe:
        transferts = [e for lot in groupe.map(page, range(PREMIER, DERNIER + 1, 100)) for e in lot]
    expediteurs = {}
    for e in transferts:
        adresse = "0x" + e["topics"][1][26:]
        ligne = expediteurs.setdefault(adresse, {"nom": NOMS.get(adresse), "transferts": 0, "spk": 0})
        ligne["transferts"] += 1
        ligne["spk"] += int(e["data"], 16) / 1e18
    resultat = {"a_propos": __doc__.split("\n")[0], "du": patient(heure, NOEUD, hex(PREMIER)), "au": patient(heure, NOEUD, hex(DERNIER)),
                "blocs": [PREMIER, DERNIER], "multisig": MULTISIG_SPK, "expediteurs": expediteurs}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, expediteurs)
