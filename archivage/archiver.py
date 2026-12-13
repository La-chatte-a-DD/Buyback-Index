"""Instantané quotidien des offres et des principaux comptes Solana."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
from recherche.inventaire_offre import EVM, HL, SOL, rpc


def maintenant():
    return datetime.now(timezone.utc)


def requete(url, corps=None):
    # Le lecteur RPC de l'inventaire suffit pour les entiers hex et amount.
    # Pour les nombres JSON de CoinGecko et Hyperliquid, garder le texte exact.
    data = json.dumps(corps).encode() if corps else None
    req = Request(url, data, {"Content-Type": "application/json", "User-Agent": "Buyback-Index/1.0"})
    with urlopen(req, timeout=20) as rep:
        return json.load(rep, parse_float=str, parse_int=str)


def lire(fiche, methode, url, action):
    lecture = {"heure": maintenant().isoformat(), "url": url}
    fiche[methode] = lecture
    try:
        return action()
    except Exception as exc:
        lecture["erreur"] = f"{type(exc).__name__} : {exc}"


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
    for methode, code in (("totalSupply", "0x18160ddd"), ("decimals", "0x313ce567")):
        params = [{"to": f["contrat"], "data": code}, "latest"]
        valeur = lire(f, methode, url, lambda: int(rpc(url, "eth_call", params), 16))
        if valeur is not None:
            f[methode]["valeur"] = str(valeur) if methode == "totalSupply" else valeur


def solana(f):
    def appel(methode, params, extraire):
        return lire(f, methode, SOL, lambda: extraire(rpc(SOL, methode, params)["value"]))

    mint = [f["contrat"]]
    offre = appel("getTokenSupply", mint,
                  lambda v: {"amount": str(v["amount"]), "decimals": v["decimals"]})
    if offre:
        f["getTokenSupply"].update(offre)
    comptes = appel("getTokenLargestAccounts", mint, lambda valeurs: [
        {"address": v["address"], "amount": str(v["amount"]), "decimals": v["decimals"]}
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
            compte["owner"] = valeurs[i]["data"]["parsed"]["info"]["owner"]
        except (IndexError, TypeError, KeyError) as exc:
            compte["erreur"] = f"Propriétaire absent : {exc}"


def hyperliquid(f):
    def details():
        rep = requete(HL, {"type": "tokenDetails", "tokenId": f["contrat"]})
        rep.pop("genesis", None)
        rep["totalSupply"] = str(rep["totalSupply"])
        return rep

    valeur = lire(f, "tokenDetails", HL, details)
    if valeur:
        f["tokenDetails"]["valeur"] = valeur


def archiver(sortie):
    jour = maintenant().date().isoformat()
    chemin = sortie / (jour + ".json")
    if chemin.exists():
        return
    fiches = json.loads((ICI / "sources.json").read_text())
    config = json.loads((ICI.parent / "verifs.json").read_text())["rpc"]
    marche(fiches)
    for f in fiches:
        if not f["gecko_id"]:
            f["coingecko"] = {"erreur": "Identifiant CoinGecko absent"}
        try:
            if f["lecteur"] == "evm":
                evm(f, config)
            elif f["lecteur"] == "solana":
                solana(f)
            elif f["lecteur"] == "hyperliquid":
                hyperliquid(f)
        except Exception as exc:
            f["erreur"] = f"{type(exc).__name__} : {exc}"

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
