"""Instantané quotidien des offres et des principaux comptes Solana."""
import argparse
import json
import sys
import time
from urllib.error import HTTPError
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
from recherche.inventaire_offre import EVM, HL, SOL, rpc

UNIBLOCK = "https://api.uniblock.dev/uni/v1/json-rpc?chainId=solana"
SOL_SECOURS = 'https://solana-rpc.publicnode.com'
# Points d'accès publics listés par dev.thorchain.org (« Connecting to THORChain »).
THORNODE = ("https://gateway.liquify.com/chain/thorchain_api", "https://thornode.thorchain.network")
# Points d'accès publics listés par docs.near.org (« RPC Providers ») ; rpc.mainnet.near.org est abandonné.
NEAR = ("https://near.drpc.org", "https://rpc.mainnet.fastnear.com")
# Nœud officiel TronGrid (developers.tron.network, « triggerconstantcontract »).
TRONGRID = "https://api.trongrid.io"


def maintenant():
    return datetime.now(timezone.utc)


def requete(url, corps=None, entetes=None):
    # Le lecteur RPC de l'inventaire suffit pour les entiers hex et amount.
    # Pour les nombres JSON de CoinGecko et Hyperliquid, garder le texte exact.
    data = json.dumps(corps).encode() if corps else None
    req = Request(url, data, {"Content-Type": "application/json", "User-Agent": "Buyback-Index/1.0",
                              **(entetes or {})})
    with urlopen(req, timeout=20) as rep:
        return json.load(rep, parse_float=str, parse_int=str)


def limite(exc):
    if isinstance(exc, HTTPError):
        return exc.code == 429
    # Certains RPC renvoient le code dans une erreur JSON avec HTTP 200.
    if isinstance(exc, ValueError):
        try:
            erreur = json.loads(str(exc))
        except ValueError:
            return False
        return isinstance(erreur, dict) and str(erreur.get("code")) == "429"
    return False


def lire(fiche, methode, url, action, essais=3):
    lecture = {"heure": maintenant().isoformat(), "url": url}
    fiche[methode] = lecture
    for essai in range(1, essais + 1):
        try:
            return action()
        except Exception as exc:
            if essai < essais:
                if isinstance(exc, HTTPError):
                    exc.close()
                time.sleep(30 if limite(exc) else (5 if essai == 1 else 15))
                continue
            message = f"{type(exc).__name__} : {exc}"
            if isinstance(exc, HTTPError):
                try:
                    corps = exc.read().decode("utf-8", errors="replace")
                except OSError:
                    corps = ""
                finally:
                    exc.close()
                if corps:
                    message += " " + corps
            lecture["erreur"] = f"{essai} essais - {message}" if essais > 1 else message


def marche(fiches):
    ids = ",".join(f["gecko_id"] for f in fiches if f["gecko_id"])
    if not ids:
        return
    url = "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&per_page=250&ids=" + ids
    commun = {}
    lignes = lire(commun, "coingecko", url, lambda: {p["id"]: p for p in requete(url)})
    for f in fiches:
        if not f["gecko_id"]:
            continue
        controle = f["coingecko"] = commun["coingecko"].copy()
        if lignes is None:
            continue
        try:
            p = lignes[f["gecko_id"]]
            for cle in ("circulating", "total", "max"):
                valeur = p[cle + "_supply"]
                controle[cle] = None if valeur is None else str(valeur)
            controle["last_updated"] = p["last_updated"]
        except (KeyError, TypeError) as exc:
            controle["erreur"] = f"Fiche ou champ CoinGecko absent : {exc}"


def evm(f, config):
    nom = f["chaine"]
    url = config.get(nom) or f"https://{EVM[nom]}-rpc.publicnode.com"
    # Numéro de la chaîne réellement servie par ce RPC (0x89 pour Polygon), gardé tel quel.
    chaine = lire(f, "eth_chainId", url, lambda: str(rpc(url, "eth_chainId", [])))
    if chaine is not None:
        f["eth_chainId"]["valeur"] = chaine
    for methode, code in (("totalSupply", "0x18160ddd"), ("decimals", "0x313ce567")):
        params = [{"to": f["contrat"], "data": code}, "latest"]
        valeur = lire(f, methode, url, lambda: int(rpc(url, "eth_call", params), 16))
        if valeur is not None:
            f[methode]["valeur"] = str(valeur) if methode == "totalSupply" else valeur


def solana(f, second_tour=False):
    def appel(methode, params, extraire):
        def consulter():
            time.sleep(6 if url == UNIBLOCK else 1)
            return extraire(rpc(url, methode, params)["value"])

        urls = (UNIBLOCK,) if methode == "getTokenLargestAccounts" else (SOL, SOL_SECOURS)
        for url in urls:
            essais = 1 if second_tour and methode == "getTokenLargestAccounts" else 3
            resultat = lire(f, methode, url, consulter, essais)
            if "erreur" not in f[methode]:
                return resultat
            # Conserver le diagnostic du premier noeud hors de l'archive.
            print(f"{methode} {url} {f[methode]['erreur']}", file=sys.stderr, flush=True)
        if len(urls) > 1:
            f[methode]["erreur"] += " (6 essais au total)"

    mint = [f["contrat"]]
    if not second_tour:
        offre = appel("getTokenSupply", mint,
                      lambda v: {"amount": str(v["amount"]), "decimals": v["decimals"]})
        if offre:
            f["getTokenSupply"].update(offre)
    comptes = appel("getTokenLargestAccounts", mint, lambda valeurs: [
        {"address": v["address"], "amount_liste": v["amount"]}
        for v in valeurs[:20]
    ])
    if comptes is None:
        return
    f["getTokenLargestAccounts"]["comptes"] = comptes
    if not comptes:
        return
    params = [[c["address"] for c in comptes], {"encoding": "jsonParsed"}]
    valeurs = appel("getMultipleAccounts", params, list)
    if valeurs is None:
        return
    for i, compte in enumerate(comptes):
        try:
            info = valeurs[i]["data"]["parsed"]["info"]
            montant = info["tokenAmount"]
            compte.update(owner=info["owner"], mint=info["mint"],
                          amount=str(montant["amount"]), decimals=montant["decimals"])
            if compte["mint"] != f["contrat"]:
                compte["erreur"] = f"Mint différent du contrat : {compte['mint']}"
        except (IndexError, TypeError, KeyError) as exc:
            compte["erreur"] = f"Données du compte absentes : {exc}"


def hyperliquid(f):
    def details():
        rep = requete(HL, {"type": "tokenDetails", "tokenId": f["contrat"]})
        rep.pop("genesis", None)
        rep["totalSupply"] = str(rep["totalSupply"])
        return rep

    valeur = lire(f, "tokenDetails", HL, details)
    if valeur:
        f["tokenDetails"]["valeur"] = valeur


def thornode(f):
    """Offre de RUNE et Réserve (non circulante selon THORChain), montants bruts."""
    def rune(rep):
        pieces = [c for c in rep.get("coins") or [] if c.get("denom") == f["contrat"]]
        if len(pieces) != 1:
            raise ValueError(f"Pièce {f['contrat']} absente ou en double dans la Réserve : {rep.get('coins')}")
        return {"address": rep["address"], "amount": str(pieces[0]["amount"])}

    lectures = (
        ("offre_bank", "/cosmos/bank/v1beta1/supply/by_denom?denom=" + f["contrat"],
         lambda rep: {"amount": str(rep["amount"]["amount"])}),
        ("reserve", "/thorchain/balance/module/reserve", rune),
        ("network", "/thorchain/network", lambda rep: {"valeur": rep}),
    )
    for nom, chemin, extraire in lectures:
        for base in THORNODE:
            url = base + chemin
            valeur = lire(f, nom, url, lambda: extraire(requete(url, entetes={"x-client-id": "buyback-index"})))
            if "erreur" not in f[nom]:
                f[nom].update(valeur)
                break
            # Conserver le diagnostic du premier noeud hors de l'archive.
            print(f"{nom} {url} {f[nom]['erreur']}", file=sys.stderr, flush=True)
        else:
            f[nom]["erreur"] += " (6 essais au total)"


def near(f):
    """Offre totale de NEAR (jeton natif) lue dans l'en-tête du dernier bloc final, en yoctoNEAR."""
    corps = {"jsonrpc": "2.0", "id": 1, "method": "block", "params": {"finality": "final"}}

    def bloc(url):
        rep = requete(url, corps)
        if "error" in rep:
            raise ValueError(json.dumps(rep["error"], ensure_ascii=False))
        entete = rep["result"]["header"]
        return {"total_supply": str(entete["total_supply"]), "decimals": 24,
                "hauteur": str(entete["height"]), "hash": entete["hash"]}

    for url in NEAR:
        valeur = lire(f, "block", url, lambda: bloc(url))
        if "erreur" not in f["block"]:
            f["block"].update(valeur)
            return
        # Conserver le diagnostic du premier noeud hors de l'archive.
        print(f"block {url} {f['block']['erreur']}", file=sys.stderr, flush=True)
    f["block"]["erreur"] += " (6 essais au total)"


def tron(f):
    """totalSupply() et decimals() d'un jeton TRC-20, via un appel en lecture seule (rien n'est envoyé)."""
    url = TRONGRID + "/wallet/triggerconstantcontract"

    def appel(fonction):
        corps = {"owner_address": f["contrat"], "contract_address": f["contrat"],
                 "function_selector": fonction, "parameter": "", "visible": True}
        rep = requete(url, corps)
        if not (rep.get("result") or {}).get("result") or len(rep.get("constant_result") or []) != 1:
            raise ValueError(json.dumps(rep, ensure_ascii=False)[:500])
        return int(rep["constant_result"][0], 16)

    for methode in ("totalSupply", "decimals"):
        valeur = lire(f, methode, url, lambda: appel(methode + "()"))
        if valeur is not None:
            f[methode]["valeur"] = str(valeur) if methode == "totalSupply" else valeur


def archiver(sortie):
    jour = maintenant().date().isoformat()
    chemin = sortie / (jour + ".json")
    if chemin.exists():
        return
    fiches = json.loads((ICI / "sources.json").read_text(encoding="utf-8"))
    config = json.loads((ICI.parent / "verifs.json").read_text(encoding="utf-8"))["rpc"]
    marche(fiches)
    a_reprendre = []
    for fiche in fiches:
        if not fiche["gecko_id"]:
            fiche["coingecko"] = {"erreur": "Identifiant CoinGecko absent"}
        for f in [fiche, *fiche.get("autres_chaines", [])]:
            try:
                if f["lecteur"] == "evm":
                    evm(f, config)
                elif f["lecteur"] == "solana":
                    solana(f)
                    if "erreur" in f["getTokenLargestAccounts"]:
                        a_reprendre.append(f)
                elif f["lecteur"] == "hyperliquid":
                    hyperliquid(f)
                elif f["lecteur"] == "thornode":
                    thornode(f)
                elif f["lecteur"] == "near":
                    near(f)
                elif f["lecteur"] == "tron":
                    tron(f)
            except Exception as exc:
                f["erreur"] = f"{type(exc).__name__} : {exc}"

    if a_reprendre:
        time.sleep(60)
        for f in a_reprendre:
            reprise = {"contrat": f["contrat"]}
            solana(reprise, second_tour=True)
            liste = reprise["getTokenLargestAccounts"]
            if "erreur" not in liste:
                liste["second_tour"] = True
                f.update(reprise)
            else:
                # L'erreur du premier tour reste la principale ; on garde aussi celle du second.
                f["getTokenLargestAccounts"]["second_tour_rate"] = {
                    "heure": liste["heure"], "url": liste["url"], "erreur": liste["erreur"]}

    contenu = json.dumps({"date": jour, "fiches": fiches}, ensure_ascii=False, indent=2)
    sortie.mkdir(parents=True, exist_ok=True)
    try:
        with chemin.open("x", encoding="utf-8") as fichier:
            fichier.write(contenu + "\n")
    except FileExistsError:
        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sortie", type=Path, default=ICI / "jours")
    archiver(parser.parse_args().sortie)
