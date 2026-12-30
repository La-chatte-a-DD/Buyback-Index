"""Contrôle ponctuel de l'offre totale, sans modification des notes."""
import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ICI = Path(__file__).resolve().parent
ABSENT = "introuvable"
VERIFIER = "à vérifier"
SANS = "lecteur à créer"
CG = ("https://api.coingecko.com/api/v3/coins/{}?localization=false&tickers=false"
      "&market_data=true&community_data=false&developer_data=false")
HL = "https://api.hyperliquid.xyz/info"
SOL = "https://api.mainnet-beta.solana.com"
EVM = {"ethereum": "ethereum", "arbitrum-one": "arbitrum", "base": "base",
       "binance-smart-chain": "bsc", "polygon-pos": "polygon", "pulsechain": "pulsechain",
       "optimistic-ethereum": "optimism", "avalanche": "avalanche-c-chain",
       "hyperevm": "hyperliquid", "hyperliquid": "hyperliquid", "arc": "arc",
       "sonic": "sonic", "fantom": "fantom", "robinhood": "robinhood", "cronos": "cronos-evm"}


def requete(url, corps=None):
    data = json.dumps(corps).encode() if corps is not None else None
    req = Request(url, data, {"Content-Type": "application/json", "User-Agent": "Buyback-Index/1.0"})
    with urlopen(req, timeout=20) as rep:
        return json.load(rep)


def gecko(url):
    for i in range(3):
        try:
            return requete(url)
        except HTTPError as exc:
            if exc.code != 429 or i == 2:
                raise
            time.sleep(60)


def rpc(url, methode, params):
    rep = requete(url, {"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})
    if "error" in rep:
        raise ValueError(json.dumps(rep["error"], ensure_ascii=False))
    return rep["result"]


def hyperliquid(ligne):
    ligne["rpc"] = HL
    tokens = requete(HL, {"type": "spotMeta"})["tokens"]
    ids = [t["tokenId"] for t in tokens if t["name"] == ligne["symbole"]]
    if len(ids) != 1:
        raise ValueError("tokenId " + (ABSENT if not ids else VERIFIER))
    ligne["tokenId"] = ids[0]
    details = requete(HL, {"type": "tokenDetails", "tokenId": ids[0]})
    details.pop("genesis", None)
    ligne["tokenDetails"] = details
    return Decimal(str(details["totalSupply"]))


def chaine(ligne, config):
    nom = ligne["chaine"]
    if ligne["gecko_id"] == "hyperliquid":
        return hyperliquid(ligne)
    if nom not in EVM and nom != "solana":
        return None
    adresse = ligne["contrat"]
    if not adresse:
        raise ValueError("contrat introuvable")
    if nom == "solana":
        ligne["rpc"] = SOL
        valeur = rpc(SOL, "getTokenSupply", [adresse])["value"]
        return Decimal(valeur["amount"]).scaleb(-valeur["decimals"])
    url = f"https://{EVM[nom]}-rpc.publicnode.com"
    if nom == "ethereum":
        url = config["rpc"].get(nom) or url
    ligne["rpc"] = url

    def appel(code):
        return int(rpc(url, "eth_call", [{"to": adresse, "data": code}, "latest"]), 16)

    brut = appel("0x18160ddd")
    dec = appel("0x313ce567")
    return Decimal(f"{brut}e-{dec}")


def projet(fiche, config):
    ident = fiche["gecko_id"]
    ligne = dict(nom=fiche["nom"], symbole=fiche["symbole"], gecko_id=ident or ABSENT,
                 chaine=VERIFIER, multichaine=VERIFIER, statut="échec",
                 offre_onchain=ABSENT, ecart_pct=VERIFIER)
    info = {}
    if ident:
        ligne["url"] = CG.format(ident)
        try:
            info = gecko(ligne["url"])
        except (OSError, ValueError) as exc:
            ligne["erreur_gecko"] = str(exc)
    else:
        ligne["erreur_gecko"] = "gecko_id introuvable"
    marche = info.get("market_data") or {}
    for cle in ("circulating_supply", "total_supply", "max_supply"):
        ligne[cle] = marche[cle] if marche.get(cle) is not None else ABSENT
    platforms = info.get("platforms") or {}
    ligne["platforms"] = platforms if info else ABSENT
    if info:
        ligne["multichaine"] = len([p for p in platforms if p]) > 1
    conf = next((t for t in config["tokens"] if t["id"] == fiche["id"]), {})
    principale = info.get("asset_platform_id") or conf.get("chain")
    if ident in ("hyperliquid", "near", "thorchain"):
        principale = ident
    if not principale:
        ligne["erreur"] = "chaîne principale introuvable"
        return ligne
    ligne["chaine"] = principale
    ligne["contrat"] = platforms.get(principale) or (
        conf.get("contract") if conf.get("chain") == principale else None)
    try:
        total = chaine(ligne, config)
        if total is None:
            ligne["statut"] = SANS
        else:
            ligne.update(statut="ok", offre_onchain=format(total, "f"))
            ref = ligne["total_supply"]
            if ref != ABSENT and ref:
                ligne["ecart_pct"] = float((total / Decimal(str(ref)) - 1) * 100)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
        ligne["erreur"] = str(exc)
    return ligne


def markdown(lignes, date):
    texte = ["# Inventaire de l’offre", "", date, "",
             "Écart = (total on-chain / total CoinGecko − 1) × 100. Lecture sur la chaîne principale uniquement.",
             "", "| Projet | Chaîne | Multi | Circulation CG | Total CG | Max CG | Total on-chain | Écart % | Lecture |",
             "|---|---|---|---:|---:|---:|---:|---:|---|"]
    groupes = defaultdict(list)
    for l in lignes:
        multi = {True: "oui", False: "non"}.get(l["multichaine"], VERIFIER)
        ecart = l["ecart_pct"]
        if isinstance(ecart, float):
            ecart = f"{ecart:+.6g}"
        valeurs = [l["nom"], l["chaine"], multi, l["circulating_supply"], l["total_supply"],
                   l["max_supply"], l["offre_onchain"], ecart, l["statut"]]
        texte.append("| " + " | ".join(map(str, valeurs)) + " |")
        for cle, source in (("erreur_gecko", "CoinGecko"), ("erreur", "on-chain")):
            if cle in l:
                groupes[l["chaine"]].append(f"- {l['nom']} ({source}) — {l[cle]}")
        if l["statut"] == SANS:
            groupes[l["chaine"]].append(f"- {l['nom']} — {SANS}")
    texte.extend(["", "## Échecs et lecteurs à créer"])
    for nom, erreurs in sorted(groupes.items()):
        texte.extend(["", "### " + nom, "", *erreurs])
    return "\n".join(texte) + "\n"


def main():
    def lire(nom):
        return json.loads((ICI.parent / nom).read_text(encoding="utf-8"))

    config = lire("verifs.json")
    date = datetime.now(timezone.utc).isoformat()
    lignes = []
    for fiche in lire("fiches.json")["fiches"]:
        if lignes and fiche["gecko_id"]:
            time.sleep(6)
        ligne = projet(fiche, config)
        lignes.append(ligne)
        print(ligne["nom"], ligne["chaine"], ligne["statut"], ligne.get("erreur_gecko", ""),
              ligne.get("erreur", ""), flush=True)
    rapport = {"date_calcul": date, "projets": lignes}
    ICI.joinpath("inventaire_offre.json").write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    ICI.joinpath("inventaire_offre.md").write_text(markdown(lignes, date), encoding="utf-8")


if __name__ == "__main__":
    main()
