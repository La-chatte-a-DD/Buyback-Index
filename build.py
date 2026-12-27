"""
Met à jour data.json pour le site « P/E des rachats crypto ».

Sources (gratuites, sans clé) :
  - DefiLlama : argent reversé aux détenteurs de tokens sur 30 jours (« Holders Revenue »)
  - DefiLlama : correspondance protocole -> token CoinGecko
  - DefiLlama : détail par libellé, seulement pour retirer la part versée aux détenteurs d'un autre
    token (parts_exclues de recherche/pilote_v3_retenu.json, ex. stakers de cvxCRV pour Convex)
  - CoinGecko : prix, market cap, FDV, offres

Lancement : python build.py   (aucune bibliothèque à installer)
"""
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.client import HTTPException

OVERVIEW = ("https://api.llama.fi/overview/fees?excludeTotalDataChart=true"
            "&excludeTotalDataChartBreakdown=true&dataType=dailyHoldersRevenue")
PROTOCOLS = "https://api.llama.fi/lite/protocols2"
LIBELLES = "https://api.llama.fi/v2/chart/fees/protocol/{}/label-breakdown?dataType=dailyHoldersRevenue"
ECART_LIBELLES = 1e-3    # écart permis entre la somme du détail par libellé et le total de DefiLlama
MARKETS = "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&per_page=250&ids="

# Tokens encore en émission : la FDV utilise leur offre maximale (identifiants CoinGecko).
EMISSION_EN_COURS = {"ore"}

MIN_30D = 20_000          # rachats minimum sur 30 jours (USD) pour apparaître
PERP_OVERRIDE = {"Aster"}  # projets classés à tort hors des perp DEX par DefiLlama
# Mécanisme corrigé à la main quand la description de DefiLlama est trompeuse
# r = rachat, rb = rachat + burn, b = burn, d = distribution aux stakers
MECH_OVERRIDE = {"hyperliquid": "r", "dydx-chain": "r", "tornado-cash": "d",
                 "gmx": "r", "usual": "d", "ssv-network": "d"}

BUY = re.compile(r"buy ?-?backs?|repurchas|bought|purchas|\bbuy(s|ing)?\b")
NEG_BURN = re.compile(r"not burned|no \w+ is burned|not burnt")


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "buyback-pe/1.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read())
        except Exception as e:  # réseau ou limite de débit : on réessaie
            if i == tries - 1:
                raise
            print("nouvel essai après erreur :", e)
            time.sleep(20 * (i + 1))


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def eth_call(url, contract, data):
    payload = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "eth_call",
        "params": [{"to": contract, "data": data}, "latest"],
    }).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json", "User-Agent": "buyback-pe/1.0",
    })
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                reply = json.load(response)
            if not isinstance(reply, dict):
                raise ValueError("Réponse JSON-RPC invalide")
            if "error" in reply:
                raise ValueError(f"Erreur JSON-RPC : {reply['error']}")
            result = reply.get("result")
            if not isinstance(result, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", result):
                raise ValueError("Réponse eth_call invalide (uint256 attendu)")
            return int(result, 16)
        except (OSError, ValueError, HTTPException) as error:
            if attempt == 3:
                raise ValueError(f"{data[:10]} : {error}") from error
            time.sleep(attempt + 1)


def build_onchain():
    with open("verifs.json", encoding="utf-8") as file:
        config = json.load(file)

    previous_tokens = {}
    try:
        with open("onchain.json", encoding="utf-8") as file:
            previous = json.load(file)
        if isinstance(previous, dict) and isinstance(previous.get("tokens"), dict):
            previous_tokens = previous["tokens"]
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        print(f"Impossible de lire les résultats on-chain précédents : {error}")

    chains = {}
    tokens = {}
    for token in config["tokens"]:
        chain, contract = token["chain"], token["contract"]
        record = {
            "chain": chain, "contract": contract, "offre_totale": None,
            "brule_adresses": None, "reduction_offre": None,
            "multichaine": token["multichaine"], "lu_le": None, "erreur": None,
        }
        multichain = record["multichaine"]
        try:
            url = config["rpc"][chain]
            supply = eth_call(url, contract, "0x18160ddd")
            burned = sum(eth_call(url, contract, "0x70a08231" + address[2:].lower().zfill(64))
                         for address in token["burn"])
            scale = 10 ** token["decimals"]
            initial = token["offre_initiale"]
            record.update(
                offre_totale=supply / scale,
                brule_adresses=burned / scale,
                reduction_offre=((initial * scale - supply) / scale
                                 if initial is not None and not multichain else None),
            )
            chains[chain] = None
        except ValueError as error:
            record["erreur"] = str(error)
            print(f"Lecture on-chain indisponible pour {token['id']} ({chain}) : {error}")
            previous = previous_tokens.get(token["id"])
            if (isinstance(previous, dict) and previous.get("chain") == chain
                    and str(previous.get("contract", "")).lower() == contract.lower()
                    and previous.get("offre_totale") is not None and previous.get("lu_le")):
                record.update(
                    offre_totale=previous["offre_totale"],
                    brule_adresses=previous.get("brule_adresses"),
                    reduction_offre=None if multichain else previous.get("reduction_offre"),
                    lu_le=previous["lu_le"],
                )
        if record["lu_le"] is None:
            record["lu_le"] = utc_now()
        tokens[token["id"]] = record

    with open("onchain.json", "w", encoding="utf-8") as file:
        json.dump({"updated": utc_now(), "chaines_lues": list(chains), "tokens": tokens},
                  file, ensure_ascii=False, indent=2)
        file.write("\n")


def group_of(name, cat):
    if name in PERP_OVERRIDE or cat in ("Derivatives", "Options"):
        return "perp"
    if cat in ("Lending", "CDP"):
        return "lend"
    if cat == "Prediction Market":
        return "pred"
    if cat == "Launchpad":
        return "launch"
    if cat in ("Dexs", "DEX Aggregator"):
        return "dex"
    return "other"


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def parts_autres_tokens():
    """{identifiant CoinGecko: {slug, parts, secours}} des fiches dont une part du Holders Revenue revient aux
    détenteurs d'un autre token. Mêmes réglages que le score (parts_exclues, recherche/). secours : fraction
    qui reste au token sur les 365 jours du score, utilisée quand le détail récent manque."""
    regles = lire("recherche/pilote_v3_retenu.json")["projets"]
    projets = lire("recherche/pilote_v3_resultats.json")["projets"]
    reglages = {}
    for ident, regle in regles.items():
        if regle.get("parts_exclues"):
            p = projets[ident]
            retire = sum(x["montant"] for x in p["retenu"]["parts_365j"])
            total = p["defillama"][p["slug"]]["HoldersRevenue"]["365j"]["somme"]
            reglages[p["gecko_id"]] = {"slug": p["slug"], "parts": regle["parts_exclues"], "secours": 1 - retire / total}
    return reglages


def fractions_gardees(jours, parts, totaux):
    """Fraction du Holders Revenue qui revient aux détenteurs du token, pour chaque montant de totaux (r30, r7,
    rp). jours : [(date, {libellé: montant})]. Le détail peut contenir le jour en cours, que les totaux de
    DefiLlama n'ont pas toujours : on garde la fenêtre dont les sommes redonnent ces totaux. ValueError si
    aucune ne convient (jours manquants…) ou si un libellé attendu a disparu depuis 60 jours (renommé ?)."""
    dernier = max(jour for jour, _ in jours)
    for recul in range(3):
        fin = dernier - timedelta(days=recul)
        fractions = {}
        for cle, du, au in (("r30", 29, 0), ("r7", 6, 0), ("rp", 59, 30)):
            choisis = [m for jour, m in jours if fin - timedelta(days=du) <= jour <= fin - timedelta(days=au)]
            somme = sum(sum(m.values()) for m in choisis)
            if abs(somme - totaux[cle]) > max(60, totaux[cle] * ECART_LIBELLES):  # 60 $ : arrondis de chaque jour
                break
            autre = sum(m.get(p["libelle"], 0) * p["part"] / p["sur"] for m in choisis for p in parts)
            fractions[cle] = 1 - autre / somme if somme > 0 else 1
        else:
            recents = {libelle for jour, m in jours if jour > fin - timedelta(days=60) for libelle in m}
            absents = [p["libelle"] for p in parts if p["libelle"] not in recents]
            if absents:
                raise ValueError(f"libellé absent depuis 60 jours : {', '.join(absents)}")
            return fractions
    raise ValueError("le détail par libellé ne redonne pas les totaux de DefiLlama")


def retirer_autres_tokens(rows, reglages):
    """Retire de r30, r7 et rp la part versée aux détenteurs d'un autre token. Une panne ou un détail
    incohérent n'arrête jamais la mise à jour : la part moyenne sur les 365 jours du score est alors utilisée."""
    for r in rows:
        reglage = reglages.get(r["id"])
        if reglage is None or r["sl"] != reglage["slug"]:
            continue
        try:
            jours = [(datetime.fromtimestamp(ts, timezone.utc).date(), montants)
                     for ts, montants in get(LIBELLES.format(r["sl"]), tries=2)]
            fractions = fractions_gardees(jours, reglage["parts"], r)
        except Exception as erreur:  # réseau ou réponse imprévue
            print(f"::warning::{r['n']} : détail par libellé inutilisable ({erreur}), part moyenne sur 365 jours utilisée")
            fractions = dict.fromkeys(("r30", "r7", "rp"), reglage["secours"])
        for cle, fraction in fractions.items():
            r[cle] *= fraction


def main():
    ov = get(OVERVIEW)
    p2 = get(PROTOCOLS)
    parents = {p["id"]: p for p in p2["parentProtocols"]}
    child = {str(p.get("defillamaId")): p for p in p2["protocols"]}

    # 1) regrouper les sous-protocoles sous leur parent (ex. Hyperliquid Perps + Spot)
    groups = {}
    for p in ov["protocols"]:
        v30 = p.get("total30d") or 0
        if v30 <= 0:
            continue
        key = p.get("parentProtocol") or "p#" + str(p["defillamaId"])
        g = groups.setdefault(key, {"items": [], "r30": 0, "r7": 0, "rp": 0})
        g["items"].append(p)
        g["r30"] += v30
        g["r7"] += p.get("total7d") or 0
        g["rp"] += p.get("total60dto30d") or 0

    rows = []
    for key, g in groups.items():
        par = parents.get(key) if key.startswith("parent#") else None
        g["items"].sort(key=lambda i: i.get("total30d") or 0, reverse=True)
        top = g["items"][0]
        gecko = (par or {}).get("gecko_id")
        if not gecko:
            for it in g["items"]:
                c = child.get(str(it["defillamaId"]))
                if c and c.get("geckoId"):
                    gecko = c["geckoId"]
                    break
        if not gecko or g["r30"] < MIN_30D or top.get("category") == "Chain":
            continue  # pas de token, trop petit, ou simple burn de frais de blockchain
        meth = []
        for it in g["items"]:
            t = (it.get("methodology") or {}).get("HoldersRevenue")
            if t and t not in meth and (it.get("total30d") or 0) > 0:
                meth.append(t)
        rows.append({
            "n": (par or {}).get("name") or top.get("displayName") or top["name"],
            "sl": key.replace("parent#", "") if par else top.get("slug"),
            "c": top.get("category"), "id": gecko,
            "r30": g["r30"], "r7": g["r7"], "rp": g["rp"],
            "me": " | ".join(meth)[:400],
        })

    try:
        reglages = parts_autres_tokens()
    except Exception as erreur:  # réglage abîmé (vérifié par recherche/test_build.py) : ne bloque pas les autres tokens
        print(f"::warning::parts versées à d'autres tokens non retirées : réglages illisibles ({erreur!r})")
        reglages = {}
    retirer_autres_tokens(rows, reglages)

    # 2) un même token peut apparaître deux fois : on additionne
    by_id = {}
    for r in rows:
        if r["id"] in by_id:
            b = by_id[r["id"]]
            for k in ("r30", "r7", "rp"):
                b[k] += r[k]
            b["me"] = (b["me"] + " | " + r["me"])[:400]
        else:
            by_id[r["id"]] = r

    # 3) données de marché CoinGecko (200 tokens par appel)
    ids = list(by_id)
    mk = {}
    for i in range(0, len(ids), 200):
        for c in get(MARKETS + ",".join(ids[i:i + 200])):
            mk[c["id"]] = c
        time.sleep(3)

    items = []
    for r in sorted(by_id.values(), key=lambda x: -x["r30"]):
        c = mk.get(r["id"])
        if not c or not c.get("current_price"):
            continue
        m = r["me"].lower()
        buy = bool(BUY.search(m))
        burn = "burn" in NEG_BURN.sub("", m)
        mech = MECH_OVERRIDE.get(r["id"]) or ("rb" if buy and burn else "r" if buy else "b" if burn else "d")
        mx = c.get("max_supply") or c.get("total_supply")
        emission_en_cours = r["id"] in EMISSION_EN_COURS
        offre_fdv = c.get("total_supply")
        if emission_en_cours and c.get("max_supply") is not None:
            offre_fdv = c["max_supply"]
        fdv = (c["current_price"] * offre_fdv if offre_fdv is not None
               else c.get("fully_diluted_valuation"))
        circ = round(100 * c["circulating_supply"] / mx, 1) if c.get("circulating_supply") and mx else None
        burned = (round(100 * (c["max_supply"] - c["total_supply"]) / c["max_supply"], 1)
                  if not emission_en_cours and c.get("max_supply") and c.get("total_supply") else None)
        ch = c.get("price_change_percentage_24h")
        items.append([
            r["n"], (c.get("symbol") or "").upper(), group_of(r["n"], r["c"]), r["c"],
            r["id"], r["sl"], c["current_price"], round(ch, 2) if ch is not None else None,
            round(c.get("market_cap") or 0), round(fdv) if fdv is not None else None, circ, burned,
            round(r["r30"]), round(r["r7"]), round(r["rp"]), mech, r["me"][:160],
        ])

    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"data.json écrit : {len(items)} projets")


if __name__ == "__main__":
    try:
        build_onchain()
    except Exception as error:
        print(f"Échec de la mise à jour on-chain : {error}")
    main()
