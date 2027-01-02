"""Preuves on-chain de la relecture des fiches, lot 5 (01/01/2027) : où sont les tokens rachetés et gardés en partie.

Règle de l'étiquette « Tokens réutilisables », la même pour tous les projets : des tokens rachetés, comptés dans les rachats du projet,
sont gardés à une adresse d'où il peut les sortir. Elle ne vise ni les frais gardés sans rachat (THENA, PancakeSwap, Usual, Nexus Mutual),
ni les stocks en attente d'un burn régulier (code « attente » : SUN). Lighter la porte depuis le 02/01/2027 : les LIT rachetés n'attendent pas
le burn, qui porte sur des LIT de la réserve (recherche/lecture_lighter.py).

Chaque chiffre lu on-chain et cité dans fiches.json ou notes_e21_saisie.json vient de ce fichier :
- dYdX : compte de rachat (DYDX stakés et pas encore stakés, USDC), délai pour déstaker, votes de décembre 2026, marchés fermés ;
- Quickswap : QUICK envoyés en décembre par les portefeuilles des frais à la trésorerie et à un autre portefeuille, soldes, signatures ;
- Sky : solde de la trésorerie, contrat qui la commande et son délai, autorisation du contrat qui alimente les récompenses ;
- VVS Finance : VVS rachetés reçus par la trésorerie depuis le 26/11/2026, sorties, type de compte.
Extended : l'adresse des 10 M XTEN gardés n'est pas publiée, la fiche cite donc le rapport de l'émetteur, sans lecture on-chain.

Contrôle : recherche/test_relecture_lot5.py. Outils de lecture : recherche/relecture_lot1.py et relecture_lot4.py.

Usage : python recherche/relecture_lot5.py   (écrit recherche/relecture_lot5.json ; environ cinq minutes). Les nœuds gratuits ne gardent
que quelques semaines d'événements pour Polygon : après janvier 2027, la partie Quickswap ne pourra plus être relancée telle quelle.
"""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import relecture_lot1 as lot1
from relecture_lot1 import ETHEREUM, MORT, TRANSFER, heure, lire, rpc, solde
from relecture_lot3 import telecharger
from relecture_lot4 import CRONOS, RACHAT_VVS, TRESORERIE_VVS, VVS, patient, seuil

FICHIER = lot1.FICHIER.parent / "relecture_lot5.json"
DYDX = "https://dydx-rest.publicnode.com/"
RACHAT_DYDX = "dydx1zc0jd76vfluauk6pc6rsq5dkwyjz9h8uqgppj6"
USDC_DYDX = "ibc/8E27BA2D5493AF5636760E354E46004562C46AB7EC0CC4C1CA14E9E20E2545B5"
VOTES_DYDX = (402, 406, 409, 410)
POLYGON, POLYGON_RECENT = "https://polygon.drpc.org", "https://polygon-bor-rpc.publicnode.com"  # le second accepte 10 000 blocs par demande
QUICK, TRESORERIE_QUICK = "0xb5c064f955d8e7f38fe0460c556a72987494ee17", "0x861d45bf90fcd16646459487af406ffd9f2af15c"
AUTRE_QUICK = "0x96e363c9411a8e2aee6711ab74e468f39bbd386f"  # propriétaire pas identifié
FRAIS_QUICK = ("0x98081c719f3f77e997833b709448180d1c393348", "0x8927e103978f5f812b8cff3ca3479c640b167130", "0xe3af0aadfb19e3bdb889465d492451a17167d081")
BLOCS_QUICK, BLOCS_VVS = (98377000, 100075552), (108181263, 115181263)
VERSEMENT_SKY = "0x67eadb3288ccede034ce95b0511dcc65cf630bb6"  # alimente les récompenses de ceux qui stakent
SKY, TRESORERIE_SKY = "0x56072c95faa701256059aa122697b133aded9279", "0xbe8e3e3618f7474f8cb1d074a26affef007e98fb"


def sujet(adresse):
    return "0x" + adresse[2:].lower().rjust(64, "0")


def mouvements(url, token, adresses, blocs, pas=10000):
    """[(transaction, rang, de, vers, montant)] : tous les transferts du token qui touchent ces adresses, entre deux blocs."""
    liste = [sujet(a) for a in adresses]
    demandes = [{"address": token, "topics": t, "fromBlock": hex(b), "toBlock": hex(min(b + pas - 1, blocs[1]))}
                for b in range(blocs[0], blocs[1] + 1, pas) for t in ([TRANSFER, None, liste], [TRANSFER, liste])]
    with ThreadPoolExecutor(6) as groupe:
        pages = list(groupe.map(lambda d: patient(rpc, url, "eth_getLogs", [d]), demandes))
    return sorted({(e["transactionHash"], int(e["logIndex"], 16), "0x" + e["topics"][1][26:], "0x" + e["topics"][2][26:], int(e["data"], 16) / 1e18)
                   for page in pages for e in page})


def est_un_contrat(url, adresse):
    return patient(rpc, url, "eth_getCode", [adresse, "latest"]) != "0x"


def dydx():
    lien = lambda chemin: patient(telecharger, DYDX + chemin)
    delegations = lien(f"cosmos/staking/v1beta1/delegations/{RACHAT_DYDX}?pagination.limit=200")["delegation_responses"]
    soldes = {b["denom"]: int(b["amount"]) for b in lien(f"cosmos/bank/v1beta1/balances/{RACHAT_DYDX}")["balances"]}
    votes = []
    for numero in VOTES_DYDX:
        vote = lien(f"cosmos/gov/v1/proposals/{numero}")["proposal"]
        votes.append({"numero": numero, "titre": vote["title"], "statut": vote["status"], "fin": vote["voting_end_time"][:10], "resume": vote["summary"]})
    marches = Counter(m["status"] for m in lien("dydxprotocol/clob/clob_pair?pagination.limit=2000")["clob_pair"])
    return {"stakes": sum(int(d["balance"]["amount"]) for d in delegations) / 1e18, "validateurs": len(delegations),
            "pas_stakes": soldes.get("adydx", 0) / 1e18, "usdc": soldes.get(USDC_DYDX, 0) / 1e6,
            "jours_pour_destaker": int(lien("cosmos/staking/v1beta1/params")["params"]["unbonding_time"][:-1]) / 86400,
            "votes": votes, "marches": dict(marches)}


def quickswap():
    lignes = mouvements(POLYGON_RECENT, QUICK, (TRESORERIE_QUICK, AUTRE_QUICK), BLOCS_QUICK)
    recu = lambda vers: sum(m for _, _, de, a, m in lignes if de in FRAIS_QUICK and a == vers)
    return {"du": patient(heure, POLYGON, hex(BLOCS_QUICK[0])), "au": patient(heure, POLYGON, hex(BLOCS_QUICK[1])),
            "vers_la_tresorerie": recu(TRESORERIE_QUICK), "vers_l_autre_portefeuille": recu(AUTRE_QUICK),
            "autres_entrees_de_l_autre_portefeuille": sum(m for _, _, de, a, m in lignes if a == AUTRE_QUICK and de not in FRAIS_QUICK),
            "sorties_de_la_tresorerie": sum(m for _, _, de, _, m in lignes if de == TRESORERIE_QUICK),
            "tresorerie": patient(solde, POLYGON, QUICK, TRESORERIE_QUICK), "signatures_de_la_tresorerie": patient(seuil, POLYGON, TRESORERIE_QUICK),
            "autre_portefeuille": patient(solde, POLYGON, QUICK, AUTRE_QUICK), "autre_portefeuille_est_un_contrat": est_un_contrat(POLYGON, AUTRE_QUICK),
            "adresse_de_burn": patient(solde, POLYGON, QUICK, MORT)}


def sky():
    chef = "0x" + patient(lire, ETHEREUM, TRESORERIE_SKY, "0x8da5cb5b")[26:]  # owner()
    return {"tresorerie": patient(solde, ETHEREUM, SKY, TRESORERIE_SKY), "contrat_qui_la_commande": chef,
            "delai_en_secondes": int(patient(lire, ETHEREUM, chef, "0x6a42b8f8"), 16),  # delay()
            "autorisation_du_contrat_de_versement": int(patient(lire, ETHEREUM, SKY, "0xdd62ed3e" + sujet(TRESORERIE_SKY)[2:] + sujet(VERSEMENT_SKY)[2:]), 16) / 1e18}


def vvs():
    lignes = mouvements(CRONOS, VVS, (TRESORERIE_VVS,), BLOCS_VVS)
    return {"du": patient(heure, CRONOS, hex(BLOCS_VVS[0])), "au": patient(heure, CRONOS, hex(BLOCS_VVS[1])),
            "rachetes_recus": sum(m for _, _, de, vers, m in lignes if (de, vers) == (RACHAT_VVS, TRESORERIE_VVS)),
            "sorties": sum(m for _, _, de, _, m in lignes if de == TRESORERIE_VVS),
            "solde": patient(solde, CRONOS, VVS, TRESORERIE_VVS), "est_un_contrat": est_un_contrat(CRONOS, TRESORERIE_VVS)}


if __name__ == "__main__":
    projets = {"dydx": dydx(), "quickswap": quickswap(), "sky": sky(), "vvs-finance": vvs()}
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": projets}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
