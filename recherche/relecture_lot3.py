"""Preuves on-chain de la relecture des fiches, lot 3 (01/01/2027) : 11 projets.

Chaque chiffre lu on-chain et cité dans fiches.json vient de ce fichier :
- o1.exchange : O déposés dans les coffres wstO de Base et de Robinhood Chain, O récupérables par wstO ;
- Collector Crypt : offre, CARDS du robot de rachat (pas encore brûlés) et de la trésorerie ;
- SUN : dernier burn et solde de l'adresse de burn ;
- THORChain : offre, Réserve, part des revenus brûlée (réglage du réseau) ;
- Aethir : ATH à l'adresse de burn sur Arbitrum ;
- Reserve Protocol : les deux burns du 03/12/2026 et l'adresse de burn à plusieurs dates ;
- Aave : solde de l'Ecosystem Reserve à plusieurs dates ;
- WLFI : tokens rachetés et pas brûlés (Ethereum et BNB Chain) ;
- Lido : LDO de la trésorerie et livraison du lot de rachat du 16/11/2026 ;
- PulseX : qui a brûlé du PLSX depuis le 15/12/2026 ;
- edgeX : dernier burn, adresse de burn à plusieurs dates.

Les burns de CARDS d'août à décembre 2026 viennent de notes_e21.json ; les ATH brûlés en 30 jours, de DefiLlama.
Les transactions et les soldes datés sont relus à un bloc fixe ; les autres soldes sont ceux du moment où le script est lancé.
Contrôle : recherche/test_relecture_lot3.py. Outils de lecture : recherche/relecture_lot1.py et relecture_lot2.py.

Usage : python recherche/relecture_lot3.py   (écrit recherche/relecture_lot3.json ; environ trois minutes)
"""
import json
import time
from collections import Counter
from datetime import datetime, timezone
from urllib.request import Request, urlopen

import relecture_lot1 as lot1
from relecture_lot1 import BASE, BNB, MORT, TRANSFER, heure, rpc, solde, somme, transferts
from relecture_lot2 import ARBITRUM, ETHEREUM, offre_solana, solde_solana

FICHIER = lot1.FICHIER.parent / "relecture_lot3.json"
ARCHIVES_ETH = lot1.ETHEREUM  # ce nœud garde l'historique des soldes
ROBINHOOD, PULSECHAIN = "https://robinhood.drpc.org", "https://pulsechain-rpc.publicnode.com"
THORNODE, TRON = "https://gateway.liquify.com/chain/thorchain_api", "https://api.trongrid.io/v1/accounts/"
WSTO_BASE, WSTO_ROBINHOOD = "0x80c6bae89b636c6ee96fe8f198c0d6926c2c91df", "0xe92bd1c05e4e308792003c8205127a6fa662b4d4"
CARDS = "CARDSccUMFKoPRZxt5vt3ksUbxEFEcnZ3H2pd3dKxYjp"
ROBOT_CARDS, TRESORERIE_CARDS = "ECASD6kih8qMvZS9D75SUUEUcj2zsosTYcFrN4WPUc87", "3PnVBrb4wPLFLW38oaYR7dA6HSfKpawxHGESPj5kF1QB"
SUN, BURN_SUN = "TSSMHYeV2uE9qYH95DqyoCuNCzEL1NvU3S", "T9yD14Nj9j7xAB4dbGeiX9h8unkKLxmGkn"
RESERVE_RUNE = "thor1dheycdevq39qlkxs2a6wuuzyn4aqxhve4qxtxt"
ATH_ARBITRUM = "0xc87b37a581ec3257b734886d9d3a581f5a9d056c"
RSR, SOURCE_RSR = "0x320623b8e4ff03373931769a31fc52a4e78b5d70", "0x0774df07205a5e9261771b19afa62b6e757f7ef8"
BURNS_RSR = ("0xa15e968b4f9767499d1b7667e879ab44b91952f2ff415a87efcec6c9ea21b9b8", "0x1d2d2291dd3a33ee20ff4f7a70713f753b080770ff4527eca3a4d0f1f76ba34e")
AAVE, RESERVE_AAVE = "0x7fc66500c84a76ad7e9c93437bfc5ac33e2ddae9", "0x25f2226b597e8f9514b3f68f00f494cf4f286491"
WLFI, WLFI_BNB = "0xda5e1988097297dcdc1f90d4dfe7909e847cbef6", "0x47474747477b199288bf72a1d702f7fe0fb1deea"
RACHAT_WLFI = "0x0f5d119dc9b3af846155ee9b6f4fe184b231bb17"
LDO, AGENT_LIDO = "0x5a98fcbea516cf06857215779fd812ca3bef1b32", "0x3e40d73eb977dc6a537af587d48316fee66e9c8c"
LIVRAISON_LDO, RACHAT_LDO = "0x1c4e99311083605e8791dfdef40002a97f34c8764c64ff91e199d38f2b9c3f5a", "0xf6f0732c1e9971497342c295141566e6f1a31e96"
PLSX = "0x95b303987a60c71504d99aa1b13b4da07b0790ab"
CONTRATS_PLSX = ("0xd46bd969d995a122ad5b803a45d309021a647b87", "0xd6ca7ee047a6f45d20d2962e4394e070cf27724f")
DEBUT_PLSX = datetime(2026, 12, 15, tzinfo=timezone.utc)  # la mesure précédente (distribution_pulsex.py) va jusqu'au 15/12 inclus
EDGE, DERNIER_BURN_EDGE = "0xb0076de78dc50581770bba1d211ddc0ad4f2a241", "0xfe95e57f1cb6fa988aca1eccc5cc1a56c1b55d1d6afcf5d345aa1bd45de33f9d"
# Blocs Ethereum fixes, la date exacte est écrite dans le résultat
BLOCS_AAVE, BLOCS_RSR = (25241700, 25889700, 26321700), (26105700, 26321700, 26537700)
BLOCS_LIDO, BLOCS_EDGE = (25097700, 26321700), (26321700, 26429700)


def telecharger(url):
    for essai in range(5):
        try:
            with urlopen(Request(url, headers={"User-Agent": "Buyback-Index/1.0"}), timeout=60) as reponse:
                return json.load(reponse)
        except (OSError, ValueError):
            if essai == 4:
                raise
            time.sleep(4 * (essai + 1))


def soldes_dates(token, adresse, blocs):
    lignes = [{"date": heure(ARCHIVES_ETH, hex(b)), "bloc": b, "solde": solde(ARCHIVES_ETH, token, adresse, bloc=hex(b))} for b in blocs]
    return lignes + [{"date": heure(ETHEREUM, "latest"), "bloc": "dernier", "solde": solde(ETHEREUM, token, adresse)}]


def coffre_wsto(url, contrat):
    """totalAssets() du coffre ERC-4626 et valeur d'un wstO en O (convertToAssets)."""
    return {"o_dans_le_coffre": int(lot1.lire(url, contrat, "0x01e1d114"), 16) / 1e18,
            "o_par_wsto": int(lot1.lire(url, contrat, "0x07a2d13a" + hex(10**18)[2:].zfill(64)), 16) / 1e18}


def sun():
    solde_burn = next(int(t[SUN]) for t in telecharger(TRON + BURN_SUN)["data"][0]["trc20"] if SUN in t) / 1e18
    envois = telecharger(f"{TRON}{BURN_SUN}/transactions/trc20?only_to=true&limit=5&contract_address={SUN}")["data"]
    dernier = max((e for e in envois if int(e["value"]) > 10**24), key=lambda e: e["block_timestamp"])  # plus d'un million de SUN
    return {"adresse_de_burn": solde_burn, "dernier_burn": {"date": datetime.fromtimestamp(dernier["block_timestamp"] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                                           "tx": dernier["transaction_id"], "sun": int(dernier["value"]) / 1e18}}


def thorchain():
    offre = int(telecharger(THORNODE + "/cosmos/bank/v1beta1/supply/by_denom?denom=rune")["amount"]["amount"]) / 1e8
    reserve = next(int(b["amount"]) for b in telecharger(f"{THORNODE}/cosmos/bank/v1beta1/balances/{RESERVE_RUNE}")["balances"] if b["denom"] == "rune") / 1e8
    reglages = telecharger(THORNODE + "/thorchain/mimir")
    return {"offre_totale": offre, "reserve": reserve, "hors_reserve": offre - reserve,
            "part_des_revenus_brulee": reglages["SYSTEMINCOMEBURNRATEBPS"] / 10000, "part_vers_la_liquidite": reglages["POLRESERVESYSTEMINCOMEBPS"] / 10000}


def reserve_protocol():
    burns = []
    for tx in BURNS_RSR:
        date, lignes = transferts(ARCHIVES_ETH, tx, RSR)
        burns.append({"date": date, "tx": tx, "rsr": somme(lignes, SOURCE_RSR, MORT)})
    return {"burns_du_3_decembre": burns, "adresse_de_burn": soldes_dates(RSR, MORT, BLOCS_RSR), "offre_totale": lot1.offre(ETHEREUM, RSR)}


def lido():
    date, lignes = transferts(ARCHIVES_ETH, LIVRAISON_LDO, LDO)
    return {"tresorerie": soldes_dates(LDO, AGENT_LIDO, BLOCS_LIDO),
            "livraison": {"date": date, "tx": LIVRAISON_LDO, "ldo": somme(lignes, RACHAT_LDO, AGENT_LIDO)}}


def pulsex():
    """PLSX brûlés depuis DEBUT_PLSX, par émetteur."""
    def instant(bloc):
        return int(rpc(PULSECHAIN, "eth_getBlockByNumber", [hex(bloc), False])["timestamp"], 16)
    fin = int(rpc(PULSECHAIN, "eth_blockNumber", []), 16)
    bas, haut = max(fin - 5_000_000, 1), fin  # environ dix-neuf mois de blocs
    if instant(bas) > DEBUT_PLSX.timestamp():
        raise ValueError("fenêtre trop courte : reculer le premier bloc")
    while bas < haut:  # premier bloc à partir de DEBUT_PLSX
        milieu = (bas + haut) // 2
        bas, haut = (milieu + 1, haut) if instant(milieu) < DEBUT_PLSX.timestamp() else (bas, milieu)
    burns = Counter()
    for bloc in range(bas, fin + 1, 10000):
        filtre = {"address": PLSX, "topics": [TRANSFER, None, "0x" + "0" * 64], "fromBlock": hex(bloc), "toBlock": hex(min(bloc + 9999, fin))}
        for e in rpc(PULSECHAIN, "eth_getLogs", [filtre]):
            burns["0x" + e["topics"][1][26:]] += int(e["data"], 16)
    return {"du": heure(PULSECHAIN, hex(bas)), "au": heure(PULSECHAIN, hex(fin)), "par_les_contrats_de_pulsex": sum(burns[c] for c in CONTRATS_PLSX) / 1e18,
            "par_d_autres_adresses": {a: m / 1e18 for a, m in burns.items() if a not in CONTRATS_PLSX}, "offre_totale": lot1.offre(PULSECHAIN, PLSX)}


def edgex():
    date, lignes = transferts(ARCHIVES_ETH, DERNIER_BURN_EDGE, EDGE)
    return {"dernier_burn": {"date": date, "tx": DERNIER_BURN_EDGE, "edge": somme(lignes, vers=MORT)}, "adresse_de_burn": soldes_dates(EDGE, MORT, BLOCS_EDGE)}


def lectures():
    wlfi = {"ethereum": solde(ETHEREUM, WLFI, RACHAT_WLFI), "bnb_chain": solde(BNB, WLFI_BNB, RACHAT_WLFI)}
    return {
        "o1-exchange": {"base": coffre_wsto(BASE, WSTO_BASE), "robinhood_chain": coffre_wsto(ROBINHOOD, WSTO_ROBINHOOD)},
        "collector-crypt": {"offre_totale": offre_solana(CARDS), "robot_de_rachat": solde_solana(ROBOT_CARDS, CARDS), "tresorerie": solde_solana(TRESORERIE_CARDS, CARDS)},
        "sun": sun(), "thorchain": thorchain(),
        "aethir": {"adresse_de_burn": solde(ARBITRUM, ATH_ARBITRUM, MORT)},
        "reserve-protocol": reserve_protocol(),
        "aave": {"ecosystem_reserve": soldes_dates(AAVE, RESERVE_AAVE, BLOCS_AAVE)},
        "world-liberty-financial": {**wlfi, "total_pas_brule": sum(wlfi.values()), "offre_ethereum": lot1.offre(ETHEREUM, WLFI)},
        "lido": lido(), "pulsex": pulsex(), "edgex": edgex(),
    }


if __name__ == "__main__":
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": lectures()}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
