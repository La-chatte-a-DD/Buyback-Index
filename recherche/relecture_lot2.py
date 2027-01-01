"""Preuves on-chain de la relecture des fiches, lot 2 (01/01/2027) : 12 projets.

Chaque chiffre lu on-chain et cité dans fiches.json vient de ce fichier :
- NEAR : solde du multisig des rachats, offre totale, nombre de NEAR créés depuis le relevé de l'archive du 18/12/2026 ;
- Jupiter, Raydium, Pyth, deBridge, Meteora : tokens gardés aux adresses de rachat ou de trésorerie ;
- ORE : offre totale et part du SOL envoyée au gestionnaire de liquidité (code de DefiLlama, pas lue ici) ;
- GMX : soldes du contrat GmxTimelock et du multisig de la gouvernance ;
- Venice : transaction du burn du 07/12/2026, solde de l'adresse zéro ;
- Curve : frais versés aux veCRV semaine par semaine, CRV bloqués ;
- Meteora : montant réservé à chaque cycle du Referral Staking, lu dans les comptes de distribution ;
- GEODNET : tokens aux deux adresses de burn (Polygon et Solana) ;
- Derive : DRV sur le portefeuille de rachat (Ethereum).

Les soldes du 18/12/2026 (NEAR, Raydium, Pyth) viennent de notes_e21.json.
Les transactions passées sont relues telles quelles ; les soldes sont ceux du moment où le script est lancé.
Contrôle : recherche/test_relecture_lot2.py. Outils de lecture : recherche/relecture_lot1.py.

Usage : python recherche/relecture_lot2.py   (écrit recherche/relecture_lot2.json ; environ deux minutes)
"""
import base64
import json
import struct
import time
from datetime import datetime, timezone

import relecture_lot1 as lot1
from relecture_lot1 import BASE, MORT, ZERO, rpc, solde, somme, transferts

FICHIER = lot1.FICHIER.parent / "relecture_lot2.json"
ARCHIVE = lot1.FICHIER.parent.parent / "archivage" / "jours"
ETHEREUM, ARBITRUM, POLYGON = "https://ethereum-rpc.publicnode.com", "https://arbitrum.drpc.org", "https://polygon-bor-rpc.publicnode.com"
NEAR = "https://near.drpc.org"
JOUR_ARCHIVE = "2026-12-18"  # même jour que le relevé du multisig NEAR dans notes_e21.json
NEAR_LE_18 = 2936619  # notes_e21.json, fiche near, mécanisme
JUP, RAY = "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"
ORE, PYTH = "oreoU2P8bN6jkk3jbaiVxYnG1dCXcYxwhwyK9jSybcp", "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3"
GEOD_SOLANA, DBR = "7JA5eZdCzztSfQbJvS8aVVxMFfd81Rs9VvwnocV1mKHu", "DBRiDgJAMsM95moTzJs7M9LnkGErpbv9v6CUR1DXnUu5"
MET, INCINERATEUR = "METvsvVRapdj9cFLzq4Tr43xK4tAjQfwX76z3n6mWQL", "1nc1nerator11111111111111111111111111111111"
LITTERBOX, RACHAT_RAY = "6tZT9AUcQn4iHMH79YZEXSy55kDLQ4VbA3PMtfLVNsFX", "DdHDoz94o2WJmD9myRobHCwtx1bESpHTd4SSPe6VEZaz"
TRESOR_PYTH, CONSEIL_PYTH = "Gx4MBPb1vqZLJajZmsKLg8fGw9ErhoKsR8LeKcCKFyak", "GAdn7TZhszf5KTfwNRx3A2nP6KCRFEWucZubgdEqbJA2"
RESERVE_DBR, RACHAT_MET = "2KZbuFnq9hNdyfr1Qbi5fpHpTa1PRy5szo36DiK45EeL", "FzULv8pR9Rd7cyVKjVkzmJ1eqEmgwDnzjYyNUcEJtoG9"
GMX, TIMELOCK_GMX = "0xfc5a1a6eb076a2c7ad06ed22c90d7e710e35ad0a", "0x68863dde14303bced249ca8ec6af85d4694dea6a"
SAFE_GMX = "0xc6378ddf536410c14666dc59bc92b5ebc0f2f79e"
VVV, BURN_VVV = "0xacfe6019ed1a7dc6f7b508c02d1b04ec88cc21bf", "0xcfbb86bc9aaf7834c550174e4dd9dd44c83dba0df192ae37238e74c3f4d24301"
CRV, VECRV = "0xd533a949740bb3306d119cc777fa900ba034cd52", "0x5f3b5dfeb7b28cdbd7faba78963ee202a494e2a2"
DISTRIBUTEUR_CRV = "0xd16d5ec345dd86fb63c6a9c43c517210f1027914"  # FeeDistributor crvUSD, voir distribution_curve.py
SEMAINES_CRV = ("2026-11-26", "2026-12-03", "2026-12-10", "2026-12-17", "2026-12-24")
GEOD_POLYGON = "0xac0f66379a6d7801d7726d5a943356a172549adb"
DRV, RACHAT_DRV = "0xb1d1eae60eea9525032a6dcb4c1ce336a1de71be", "0x87327f19d857ae3530169acea0edd4ab1064229e"
CYCLES_MET = ("F8V2kory4zDQ7a1eRp4PEiuXeqC94hbHqcekHDwpdYrz", "ETZXpSBB22C3vTt923c31rNYweVd3LAnkjEmgQwZQAw5",
              "BBZ2yjFEePF6fxtwX2qwLmqS7FodZHjR5WScrWgLh9p9", "DY2K1s9pWNzmBk6mCyn7EZhCMFSLyP6PASpQJYatKPZd",
              "B37kaq97QMm4j4d8AGEsTkZ9ntBjoMQp3zHgGoWG7ZDF")  # comptes de distribution, liste du code de DefiLlama


def solana(methode, params):
    time.sleep(1.5)  # le nœud public limite le nombre de demandes
    return rpc(lot1.SOLANA, methode, params)["value"]


def offre_solana(token):
    return float(solana("getTokenSupply", [token])["uiAmountString"])


def solde_solana(proprietaire, token):
    """Somme de tous les comptes de ce token qui appartiennent à l'adresse."""
    comptes = solana("getTokenAccountsByOwner", [proprietaire, {"mint": token}, {"encoding": "jsonParsed"}])
    return sum(float(c["account"]["data"]["parsed"]["info"]["tokenAmount"]["uiAmountString"]) for c in comptes)


def offre_near_archivee():
    for fiche in json.loads((ARCHIVE / f"{JOUR_ARCHIVE}.json").read_text(encoding="utf-8"))["fiches"]:
        if fiche["id"] == "near":
            return float(fiche["coingecko"]["total"])
    raise ValueError("NEAR absent de l'archive")


def near():
    bloc = rpc(NEAR, "block", {"finality": "final"})["header"]
    compte = rpc(NEAR, "query", {"request_type": "view_account", "finality": "final", "account_id": "buybacks.multisignature.near"})
    offre, garde = int(bloc["total_supply"]) / 1e24, int(compte["amount"]) / 1e24
    avant = offre_near_archivee()
    return {"multisig_des_rachats": garde, "offre_totale": offre, "depuis": JOUR_ARCHIVE, "multisig_avant": NEAR_LE_18, "offre_avant_coingecko": avant,
            "ajoutes_au_multisig": garde - NEAR_LE_18, "offre_en_plus": offre - avant}


def cycle_meteora(compte):
    """USDC réservés au cycle : champ max_total_claim du compte de distribution (octets 145 à 153)."""
    octets = base64.b64decode(solana("getAccountInfo", [compte, {"encoding": "base64"}])["data"][0])
    return struct.unpack("<Q", octets[145:153])[0] / 1e6


def frais_curve(semaine):
    debut = int(datetime.fromisoformat(semaine + "T00:00+00:00").timestamp())
    return int(lot1.lire(ETHEREUM, DISTRIBUTEUR_CRV, "0xedf59997" + hex(debut)[2:].zfill(64)), 16) / 1e18  # tokens_per_week(uint256)


def venice():
    date, lignes = transferts(BASE, BURN_VVV, VVV)
    return {"burn": {"date": date, "tx": BURN_VVV, "vvv": somme(lignes, vers=ZERO)}, "adresse_zero": solde(BASE, VVV, ZERO)}


def lectures():
    geod = {"polygon": solde(POLYGON, GEOD_POLYGON, MORT), "solana": solde_solana(INCINERATEUR, GEOD_SOLANA)}
    return {
        "near": near(),
        "jupiter": {"litterbox": solde_solana(LITTERBOX, JUP), "offre_totale": offre_solana(JUP)},
        "ore": {"offre_totale": offre_solana(ORE)},
        "gmx": {"timelock": solde(ARBITRUM, GMX, TIMELOCK_GMX), "multisig_gouvernance": solde(ARBITRUM, GMX, SAFE_GMX)},
        "venice": venice(),
        "curve": {"frais_par_semaine_crvusd": {s: frais_curve(s) for s in SEMAINES_CRV}, "offre_totale": lot1.offre(ETHEREUM, CRV),
                  "crv_bloques": solde(ETHEREUM, CRV, VECRV)},
        "pyth": {"tresor": solde_solana(TRESOR_PYTH, PYTH), "conseil": solde_solana(CONSEIL_PYTH, PYTH)},
        "raydium": {"adresse_de_rachat": solde_solana(RACHAT_RAY, RAY), "offre_totale": offre_solana(RAY),
                    "adresse_de_burn": solde_solana(INCINERATEUR, RAY)},
        "geodnet": {**geod, "total_brule": sum(geod.values())},
        "debridge": {"reserve_fund": solde_solana(RESERVE_DBR, DBR), "offre_totale": offre_solana(DBR)},
        "meteora": {"portefeuille_de_rachat": solde_solana(RACHAT_MET, MET), "offre_totale": offre_solana(MET),
                    "cycles_usdc": [cycle_meteora(c) for c in CYCLES_MET]},
        "derive": {"portefeuille_de_rachat": solde(ETHEREUM, DRV, RACHAT_DRV)},
    }


if __name__ == "__main__":
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": lectures()}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
