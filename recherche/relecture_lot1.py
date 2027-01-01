"""Preuves on-chain de la relecture des fiches, lot 1 (31/12/2026) : 14 projets.

Chaque chiffre lu on-chain et cité dans fiches.json vient de ce fichier :
- Pendle : tokens créés le 30/12/2026, qui les a reçus, solde du contrat de rachat ;
- PancakeSwap : offre totale moins l'adresse de burn ;
- Usual : ce que devient le USUAL collecté (déblocages anticipés, frais de sortie) lors de deux collectes de décembre ;
- LayerZero : la baisse de l'offre sur Ethereum le 19/12/2026 est un transfert vers une autre blockchain, pas un burn ;
- Kinetiq : sortie de 71,5 M KNTQ le 18/12/2026, soldes des cinq portefeuilles du projet, KNTQ de l'Assistance Fund ;
- Extended : les trois burns de décembre 2026 ;
- Hyperliquid, Pump.fun, Aero, Uniswap, Lighter, Chainlink, Aster : offre, burns ou réserve au jour de la lecture.
- Render : burns en dollars de DefiLlama, convertis en tokens au prix CoinGecko du jour (seule lecture qui n'est pas on-chain).

Les transactions passées sont relues telles quelles ; les soldes sont ceux du moment où le script est lancé.
Contrôle : recherche/test_relecture_lot1.py.

Usage : python recherche/relecture_lot1.py   (écrit recherche/relecture_lot1.json ; environ une minute)
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

FICHIER = Path(__file__).resolve().parent / "relecture_lot1.json"
ETHEREUM, BNB, BASE = "https://eth.drpc.org", "https://bsc-rpc.publicnode.com", "https://base.drpc.org"
ARC, HYPEREVM, SOLANA = "https://rpc.mainnet.arc.io", "https://hyperliquid-rpc.publicnode.com", "https://api.mainnet-beta.solana.com"
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ZERO, MORT = "0x" + "0" * 40, "0x000000000000000000000000000000000000dead"
FONDS = "0xfefefefefefefefefefefefefefefefefefefefe"  # Assistance Fund

PENDLE, MULTISIG_PENDLE = "0x808507121b80c02388fad14726482e061b8da827", "0x8119ec16f0573b7dac7c0cb94eb504fb32456ee1"
RACHAT_PENDLE = "0x9e08c5499f953c6297a7755bcbced383b606896b"
CREATION_PENDLE = "0xba8ca084fd6dfda83cf3b240005c8b4da57fc2a9bcf58b7ae2744110f7950700"
ENVOIS_PENDLE = ("0x9060d013bebf8b2d01b9d9aecc47dff5845bd85c9662c3d93b8ac83a3f9f5a77",
                 "0x94e6cf81c9aeef893c04c6f348bbf1955c0bd2aa8a1dd82330929a22c5632dd4")
CAKE = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
USUAL, COLLECTE_USUAL = "0xc4441c2be5d8fa8126822b9929ca0b81ea0de38e", "0x75cc0c0ddd2ccafe6ec415be686267588011e36a"
USUALX, USUAL_STAR = "0x06b964d96f5dcf7eae9d7c559b09edce244d4b8e", "0x81ad394c"
SOURCE_PENALITES = "0x35d8949372d46b7a3d5a56006ae77b215fc69bc0"
COLLECTES = ("0x794ff12a4b256078203327e0e115af7f452de72b803460a2b29d9c26d015a18b",
             "0xe1825d140e271a3b8d4c00a4e9b1f3f32bdb604696c5ffd3ed186d5dd5471499")
ZRO, ENVOI_ZRO = "0x6985884c4392d348587b19cb9eaaf157f13271cd", "0xe6b0c02c1a66499fd8dd51326e82c58cff4385430a216dee77c5022a864f7fee"
KNTQ = "0x000000000000780555bd0bca3791f89f9542c2d6"
KINETIQ = {"croissance_du_protocole": "0x5bd9e766c0151dcfbc4246e5f8b3193c4beeaae4", "equipe": "0x373e0b6b57818ac2bb3a3e55e31128d5f880d90e",
           "fondation": "0xf50ad63714f10f4e96eeabd43d549c8232992b36", "investisseurs": "0x9ef3b3a49ee9a2fd28a10f6e9407219e7ceca1a2",
           "liquidite": "0x4664b0453c7c483e2e262ca54351ade71b6be734"}  # mêmes portefeuilles que circulation_kinetiq.py
BLOC_KNTQ = 52126463  # HyperEVM, fin novembre 2026, avant les sorties du portefeuille des investisseurs
SORTIES_KNTQ = ("0xcdccf801f95358bf669b1ee7aa0acb8a29a778edafcaaf2c078cfd70f7b2eee7",
                "0x641909c1bb7bdcb084b429aa9524bfb08f874f45a7f72ad13b5d952fe15ff5b6")
XTEN = "0x10dedcbc9601aec2a941edbb4d13fca7fc820f38"
BURNS_XTEN = ("0x7db4693d3ed96e9bc4cb90e4c9a7c13eeb1d737433fa8383187ca2b2f9de8bd5",
              "0x683923712887e3edbd87c153088583708bdc42b7e91b40639f6b35573e9e59ff",
              "0xcbbf939daa5c404157484e903be72813c5c8a855b194d9d559fd9bd0c26986e5")
UNI, TIMELOCK_UNI = "0x1f9840a85d5af5bf1d1762f925bdaddc4201f984", "0x1a9c8182c09f50c8318d769245bea52c32be35bc"
GOUVERNEUR_UNI = "0x408ed6354d4973f66138c91495f2f2fcbd8724c3"
LIT = "0x232ce3bd40fcd6f80f3d55a522d03f25df784ee2"
LINK, RESERVE_LINK = "0x514910771af9ca656af840dff83e8264ecf986ca", "0x9a709b7b69ea42d5eeb1cebc48674c69e1569ec6"
ASTER, AERO = "0x000ae314e2a2172a039b26378814c252734f556a", "0x3f5bf3edac59d650d8fdf9657a71f2f904a3a4ee"
BLOC_UNI = 24121000  # Ethereum, fin décembre 2025, après le burn de 100 M UNI de la trésorerie
BURNS_RENDER = "https://api.llama.fi/summary/fees/render-network-bme?dataType=dailyHoldersRevenue"
PRIX_RENDER = "https://api.coingecko.com/api/v3/coins/render-token/market_chart?vs_currency=usd&days=365&interval=daily"
PUMP = "pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn"


def poster(url, corps, essais=5):
    for essai in range(essais):
        try:
            requete = Request(url, json.dumps(corps).encode(), {"Content-Type": "application/json", "User-Agent": "Buyback-Index/1.0"})
            with urlopen(requete, timeout=40) as reponse:
                resultat = json.load(reponse)
            if isinstance(resultat, dict) and "error" in resultat:
                raise ValueError(resultat["error"])
            return resultat
        except (OSError, ValueError):
            if essai == essais - 1:
                raise
            time.sleep(3 * (essai + 1))


def rpc(url, methode, params):
    return poster(url, {"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})["result"]


def recu_de(url, tx, essais=30):
    """Reçu d'une transaction. Le nœud public d'Arc répond parfois « rien » pour une transaction qui existe : on redemande."""
    for _ in range(essais):
        recu = rpc(url, "eth_getTransactionReceipt", [tx])
        if recu:
            if recu["status"] != "0x1":
                raise ValueError(f"transaction en échec : {tx}")
            return recu
        time.sleep(2)
    raise ValueError(f"transaction introuvable : {tx}")


def lire(url, contrat, donnees, bloc="latest"):
    return rpc(url, "eth_call", [{"to": contrat, "data": donnees}, bloc])


def offre(url, contrat, unite=10**18):
    return int(lire(url, contrat, "0x18160ddd"), 16) / unite


def solde(url, contrat, adresse, unite=10**18, bloc="latest"):
    return int(lire(url, contrat, "0x70a08231" + adresse[2:].lower().rjust(64, "0"), bloc), 16) / unite


def heure(url, bloc):
    secondes = int(rpc(url, "eth_getBlockByNumber", [bloc, False])["timestamp"], 16)
    return datetime.fromtimestamp(secondes, timezone.utc).strftime("%Y-%m-%d %H:%M")


def transferts(url, tx, contrat, unite=10**18):
    """Transferts d'un token dans une transaction réussie : date (UTC) et liste de (de, vers, montant)."""
    recu = recu_de(url, tx)
    lignes = [("0x" + l["topics"][1][26:], "0x" + l["topics"][2][26:], int(l["data"], 16) / unite) for l in recu["logs"]
              if l["address"].lower() == contrat and l["topics"][0] == TRANSFER]
    return heure(url, recu["blockNumber"]), lignes


def somme(lignes, de="", vers=""):
    return sum(m for a, b, m in lignes if a.startswith(de) and b.startswith(vers))


def pendle():
    date, lignes = transferts(ETHEREUM, CREATION_PENDLE, PENDLE)
    creations = [m for a, _, m in lignes if a == ZERO]
    envoyes = sum(somme(transferts(ETHEREUM, tx, PENDLE)[1], vers=MULTISIG_PENDLE) for tx in ENVOIS_PENDLE)
    return {"creation": {"date": date, "tx": CREATION_PENDLE, "nombre": len(creations), "pendle": sum(creations)},
            "envoyes_au_multisig_de_gouvernance": envoyes, "txs_envois": list(ENVOIS_PENDLE), "offre_totale": offre(ETHEREUM, PENDLE),
            "solde_multisig_de_gouvernance": solde(ETHEREUM, PENDLE, MULTISIG_PENDLE),
            "signatures_requises": int(lire(ETHEREUM, MULTISIG_PENDLE, "0xe75235b8"), 16),
            "solde_contrat_de_rachat": solde(ETHEREUM, PENDLE, RACHAT_PENDLE)}


def usual():
    sorties = []
    for tx in COLLECTES:
        date, lignes = transferts(ETHEREUM, tx, USUAL)
        sorties.append({"date": date, "tx": tx, "penalites_de_deblocage": somme(lignes, SOURCE_PENALITES, COLLECTE_USUAL),
                        "frais_de_sortie_usualx": somme(lignes, USUALX, COLLECTE_USUAL), "brules": somme(lignes, COLLECTE_USUAL, ZERO),
                        "vers_usualx": somme(lignes, COLLECTE_USUAL, USUALX), "vers_usual_star": somme(lignes, COLLECTE_USUAL, USUAL_STAR)})
    return {"offre_totale": offre(ETHEREUM, USUAL), "collectes": sorties}


def kinetiq():
    portefeuilles = {nom: solde(HYPEREVM, KNTQ, a) for nom, a in KINETIQ.items()}
    sorties = []
    for tx in SORTIES_KNTQ:
        date, lignes = transferts(HYPEREVM, tx, KNTQ)
        for a, b, m in lignes:
            if a == KINETIQ["croissance_du_protocole"]:
                sorties.append({"date": date, "tx": tx, "vers": b, "kntq": m, "solde_du_destinataire": solde(HYPEREVM, KNTQ, b)})
    fonds = poster(HYPERLIQUID, {"type": "spotClearinghouseState", "user": FONDS})["balances"]
    return {"portefeuilles_du_projet": portefeuilles, "total_portefeuilles": sum(portefeuilles.values()),
            "investisseurs_avant": {"date": heure(HYPEREVM, hex(BLOC_KNTQ)), "kntq": solde(HYPEREVM, KNTQ, KINETIQ["investisseurs"], bloc=hex(BLOC_KNTQ))},
            "sorties": sorties,
            "assistance_fund": next(float(b["total"]) for b in fonds if b["coin"] == "KNTQ")}


def extended():
    burns = []
    for tx in BURNS_XTEN:
        date, lignes = transferts(ARC, tx, XTEN, 10**6)
        burns.append({"date": date, "tx": tx, "xten": somme(lignes, vers=ZERO)})
    return {"burns": burns, "total_brule": sum(b["xten"] for b in burns), "offre_sur_arc": offre(ARC, XTEN, 10**6)}


def vote_uniswap(numero):
    mot = hex(numero)[2:].zfill(64)
    etat = int(lire(ETHEREUM, GOUVERNEUR_UNI, "0x3e4f49e6" + mot), 16)
    champs = lire(ETHEREUM, GOUVERNEUR_UNI, "0x013cf08b" + mot)[2:]
    valeurs = [int(champs[i:i + 64], 16) for i in range(0, len(champs), 64)]
    return {"etat": {4: "adoptée", 5: "en file", 7: "exécutée"}.get(etat, f"code {etat}"), "fin": heure(ETHEREUM, hex(valeurs[4])),
            "pour": valeurs[5] / 1e18, "contre": valeurs[6] / 1e18}


def hyperliquid():
    details = poster(HYPERLIQUID, {"type": "tokenDetails", "tokenId": "0x0d01dc56dcaaca66ad901c959b4011ec"})
    return {"assistance_fund": float(dict(details["nonCirculatingUserBalances"])[FONDS]), "offre_totale": float(details["totalSupply"])}


def render():
    def telecharger(url):
        with urlopen(Request(url, headers={"User-Agent": "Buyback-Index/1.0"}), timeout=60) as reponse:
            return json.load(reponse)
    prix = {int(ms // 86400000): p for ms, p in telecharger(PRIX_RENDER)["prices"]}
    jours = [(t // 86400, usd) for t, usd in telecharger(BURNS_RENDER)["totalDataChart"]]
    brules = {}
    for duree in (30, 365):
        utiles = [(j, usd) for j, usd in jours[-duree:] if j in prix]
        brules[f"{duree}_jours"] = {"usd": sum(usd for _, usd in utiles), "render": sum(usd / prix[j] for j, usd in utiles), "jours": len(utiles)}
    return brules


def lectures():
    date, lignes = transferts(ETHEREUM, ENVOI_ZRO, ZRO)
    appel = rpc(ETHEREUM, "eth_getTransactionByHash", [ENVOI_ZRO])["input"][:10]
    cake, mort = offre(BNB, CAKE), solde(BNB, CAKE, MORT)
    pump = rpc(SOLANA, "getTokenSupply", [PUMP])["value"]["uiAmountString"]
    return {
        "pendle": pendle(), "usual": usual(), "kinetiq": kinetiq(), "extended": extended(), "hyperliquid": hyperliquid(),
        "pancakeswap": {"offre_totale": cake, "adresse_de_burn": mort, "offre_nette": cake - mort},
        # 0xc7c7f5b3 = send() du standard OFT : tokens détruits ici et recréés sur la blockchain d'arrivée
        "layerzero": {"date": date, "tx": ENVOI_ZRO, "zro": somme(lignes, vers=ZERO), "fonction": appel, "est_un_transfert_oft": appel == "0xc7c7f5b3"},
        "pump-fun": {"offre_totale": float(pump), "brules": 1e12 - float(pump)},
        "aero": {"offre_totale": offre(BASE, AERO)},
        "render": render(),
        "uniswap": {"depart_un_an": {"date": heure(ETHEREUM, hex(BLOC_UNI)), "adresse_de_burn": solde(ETHEREUM, UNI, MORT, bloc=hex(BLOC_UNI))},
                    "adresse_de_burn": solde(ETHEREUM, UNI, MORT), "tresorerie": solde(ETHEREUM, UNI, TIMELOCK_UNI),
                    "votes": {str(n): vote_uniswap(n) for n in (104, 105)}},
        "lighter": {"adresse_de_burn": solde(ETHEREUM, LIT, MORT)},
        "chainlink": {"reserve": solde(ETHEREUM, LINK, RESERVE_LINK)},
        "aster": {"adresse_de_burn": solde(BNB, ASTER, MORT)},
    }


if __name__ == "__main__":
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": lectures()}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
