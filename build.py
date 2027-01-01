"""
Met à jour data.json pour le site « P/E des rachats crypto ».

Sources (gratuites, sans clé) :
  - DefiLlama : argent reversé aux détenteurs de tokens sur 30 jours (« Holders Revenue »)
  - DefiLlama : correspondance protocole -> token CoinGecko
  - DefiLlama : détail par libellé, seulement pour retirer la part versée aux détenteurs d'un autre
    token (parts_exclues de recherche/pilote_v3_retenu.json, ex. stakers de cvxCRV pour Convex ;
    PRIMES_COMMUNES, ex. primes Votium comptées pour Curve et versées aux détenteurs de CVX)
  - Blockchain : tokens vraiment brûlés, quand DefiLlama compte des burns sans les vérifier (BURNS_LUS), et tokens
    vraiment rachetés, quand DefiLlama suit une adresse de rachat abandonnée (RACHATS_LUS)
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

# Primes payées aux détenteurs d'un autre token, que DefiLlama compte pour les deux projets : un montant de « libelle »
# est retiré quand il se retrouve, à 1 $ près et à 2 jours près, sous « autre_libelle » de l'autre projet. DefiLlama
# l'y compte 1 à 2 jours plus tard : en attendant, un montant des 3 derniers jours est retiré aussi, sauf le jour de la
# semaine où tombent les primes du token lui-même (jour_propre, 2 = mercredi pour les veCRV).
PRIMES_COMMUNES = {"curve-dao-token": {"fiche": "curve", "slug": "curve-finance", "libelle": "CurveDEX Bribes Revenue",
                                       "autre_slug": "convex-finance", "autre_libelle": "Bribes Revenue",
                                       "jour_propre": 2}}
PRIMES_RETIREES = "primes versées à un autre token"
# Burns lus on-chain (transferts des contrats de rachat vers l'adresse zéro) à la place du montant de DefiLlama, qui compte
# une part des frais même quand personne ne déclenche le burn. Même lecture que recherche/distribution_pulsex.py.
BURNS_LUS = {"pulsex": {"rpc": "https://pulsechain-rpc.publicnode.com", "contrat": "0x95B303987A60C71504D99Aa1b13B4DA07b0790ab",
                        "decimales": 18, "secondes_par_bloc": 10, "tranche": 10_000,
                        "emetteurs": ["0xd46bd969d995a122ad5b803a45d309021a647b87", "0xd6ca7ee047a6f45d20d2962e4394e070cf27724f"]}}
# Rachats lus on-chain : tokens arrivés sur l'adresse de rachat, quand DefiLlama suit encore l'ancienne. Spark : depuis le
# bloc où le multisig a reçu le stock de l'ancienne adresse (04/12/2026), tous les SPK reçus sont achetés sur le marché
# (CoW Protocol ; vérifié transfert par transfert jusqu'au 01/01/2027, recherche/rachats_spark.py). DefiLlama reste utilisé
# pour les jours d'avant « depuis », jamais après : s'il se corrige, rien n'est compté deux fois. Limite : tout SPK reçu compte,
# quel que soit l'expéditeur ; relancer recherche/rachats_spark.py de temps en temps, et avant octobre 2027, quand des SPK non
# réclamés par les stakers pourront être repris.
RACHATS_LUS = {"spark-2": {"groupe": "parent#spark", "slug": "spark", "depuis": "2026-12-04", "premier_bloc": 26_559_388,
                           "rpc": "https://eth.drpc.org", "contrat": "0xc20059e0317DE91738d13af027DfC4a50781b066",
                           "adresse": "0x2e1b01adabb8d4981863394bea23a1263cbaedfc", "decimales": 18, "secondes_par_bloc": 12}}
RESUME = "https://api.llama.fi/summary/fees/{}?dataType=dailyHoldersRevenue"
PRIX_PAR_JOUR = "https://api.coingecko.com/api/v3/coins/{}/market_chart?vs_currency=usd&days=61&interval=daily"
DUREE_MAX_BURNS = 300  # secondes ; au-delà, la lecture est abandonnée pour ne pas retarder les autres tokens
TRANSFERT = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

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


def rpc(url, methode, params, essais=4):
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params}).encode("utf-8")
    requete = urllib.request.Request(url, data=corps, headers={"Content-Type": "application/json", "User-Agent": "buyback-pe/1.0"})
    for essai in range(essais):
        try:
            with urllib.request.urlopen(requete, timeout=30) as reponse:
                contenu = json.load(reponse)
            if not isinstance(contenu, dict) or contenu.get("result") in (None, "0x"):  # « 0x » : nœud en retard, pas un 0
                raise ValueError(f"réponse JSON-RPC invalide : {str(contenu)[:200]}")
            return contenu["result"]
        except (OSError, ValueError, HTTPException) as erreur:
            if essai == essais - 1:
                raise ValueError(f"{methode} : {erreur}") from erreur
            time.sleep(min(2 * (essai + 1), 8))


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
    for gecko, communes in PRIMES_COMMUNES.items():
        p = projets[communes["fiche"]]
        retire = regles[communes["fiche"]]["revenus_exclus"]["90j"]
        reglages[gecko] = {"slug": communes["slug"], "communes": communes,
                           "parts": [{"libelle": PRIMES_RETIREES, "part": 1, "sur": 1}],
                           "secours": 1 - retire / p["defillama"][p["slug"]]["HoldersRevenue"]["90j"]["somme"]}
    return reglages


def separer_primes(jours, autres, communes):
    """Déplace sous PRIMES_RETIREES les montants de « libelle » que DefiLlama compte aussi pour l'autre projet.
    Chaque montant de l'autre projet ne sert qu'une fois. Un montant trop récent pour y être déjà est déplacé aussi, sauf
    s'il tombe le jour_propre."""
    recent = max(jour for jour, _ in jours) - timedelta(days=3)
    libres = [(jour, m[communes["autre_libelle"]]) for jour, m in autres if m.get(communes["autre_libelle"], 0) > 0]
    resultat = []
    for jour, montants in jours:
        valeur = montants.get(communes["libelle"], 0)
        double = next((x for x in libres if valeur > 0 and abs(x[1] - valeur) <= 1 and abs((x[0] - jour).days) <= 2), None)
        if double:
            libres.remove(double)
        if double or (valeur > 0 and jour > recent and jour.weekday() != communes["jour_propre"]):
            montants = {**{k: v for k, v in montants.items() if k != communes["libelle"]}, PRIMES_RETIREES: valeur}
        resultat.append((jour, montants))
    return resultat


def detail_par_libelle(slug):
    return [(datetime.fromtimestamp(ts, timezone.utc).date(), montants) for ts, montants in get(LIBELLES.format(slug), tries=2)]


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
    incohérent n'arrête jamais la mise à jour : la part moyenne mesurée pour le score est alors utilisée."""
    for r in rows:
        reglage = reglages.get(r["id"])
        if reglage is None or r["sl"] != reglage["slug"]:
            continue
        try:
            jours = detail_par_libelle(r["sl"])
            if "communes" in reglage:
                jours = separer_primes(jours, detail_par_libelle(reglage["communes"]["autre_slug"]), reglage["communes"])
            fractions = fractions_gardees(jours, reglage["parts"], r)
        except Exception as erreur:  # réseau ou réponse imprévue
            print(f"::warning::{r['n']} : détail par libellé inutilisable ({erreur}), part moyenne du score utilisée")
            fractions = dict.fromkeys(("r30", "r7", "rp"), reglage["secours"])
        for cle, fraction in fractions.items():
            r[cle] *= fraction


def lire_burns(reglage):
    """Tokens brûlés par les contrats de rachat sur les 30 derniers jours (r30), les 7 derniers (r7) et les 30 d'avant (rp).
    L'âge d'un burn est calculé d'après son numéro de bloc et la durée moyenne d'un bloc sur la période lue."""
    url, tranche, limite = reglage["rpc"], reglage["tranche"], time.monotonic() + DUREE_MAX_BURNS
    heure = lambda bloc: int(rpc(url, "eth_getBlockByNumber", [hex(bloc), False])["timestamp"], 16)
    dernier = int(rpc(url, "eth_blockNumber", []), 16)
    premier = max(1, dernier - 63 * 86_400 // reglage["secondes_par_bloc"])
    duree = (heure(dernier) - heure(premier)) / (dernier - premier)
    if duree * (dernier - premier) < 60 * 86_400:
        raise ValueError("blocs plus rapides que prévu : moins de 60 jours lus")
    emetteurs = ["0x" + a[2:].lower().zfill(64) for a in reglage["emetteurs"]]
    total = {"r30": 0, "r7": 0, "rp": 0}
    for debut in range(premier, dernier + 1, tranche):
        if time.monotonic() > limite:
            raise ValueError(f"lecture trop longue (plus de {DUREE_MAX_BURNS} s)")
        for e in rpc(url, "eth_getLogs", [{"address": reglage["contrat"], "topics": [TRANSFERT, emetteurs, "0x" + "0" * 64],
                                           "fromBlock": hex(debut), "toBlock": hex(min(debut + tranche - 1, dernier))}]):
            age = (dernier - int(e["blockNumber"], 16)) * duree / 86_400
            montant = int(e["data"], 16) / 10 ** reglage["decimales"]
            for cle, choisi in (("r30", age < 30), ("r7", age < 7), ("rp", 30 <= age < 60)):
                total[cle] += montant * choisi
    return total


def tokens_recus(solde, debut, fin):
    """Tokens arrivés entre deux blocs, d'après le solde seul. Un solde qui baisse cache une sortie (burn ou versement du mois) :
    on coupe la période en deux jusqu'au bloc de la sortie, qui n'est pas compté."""
    recu = solde(fin) - solde(debut)
    if recu >= 0:
        return recu
    if fin - debut <= 1:
        return 0
    milieu = (debut + fin) // 2
    return tokens_recus(solde, debut, milieu) + tokens_recus(solde, milieu, fin)


def lire_rachats(ident, reglage, prix_actuel):
    """Dollars rachetés sur les 30 derniers jours (r30), les 7 derniers (r7) et les 30 d'avant (rp) : tokens reçus chaque jour
    × prix CoinGecko du jour, plus les montants de DefiLlama pour les jours d'avant « depuis »."""
    url, limite, lus = reglage["rpc"], time.monotonic() + DUREE_MAX_BURNS, {}
    donnees = "0x70a08231" + reglage["adresse"][2:].lower().zfill(64)

    def solde(bloc):
        if time.monotonic() > limite:
            raise ValueError(f"lecture trop longue (plus de {DUREE_MAX_BURNS} s)")
        if bloc not in lus:
            lus[bloc] = int(rpc(url, "eth_call", [{"to": reglage["contrat"], "data": donnees}, hex(bloc)], essais=12), 16)  # ce nœud gratuit refuse souvent
        return lus[bloc]

    total = {"r30": 0, "r7": 0, "rp": 0}

    def ajouter(age, dollars):
        for cle, choisi in (("r30", age < 30), ("r7", age < 7), ("rp", 30 <= age < 60)):
            total[cle] += dollars * choisi

    maintenant = datetime.now(timezone.utc)
    depuis = datetime.strptime(reglage["depuis"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if (maintenant - depuis).days < 61:
        for instant, dollars in get(RESUME.format(reglage["slug"]), tries=2)["totalDataChart"]:
            jour = datetime.fromtimestamp(instant, timezone.utc)
            if jour < depuis:
                ajouter((maintenant - jour).total_seconds() / 86_400 - 0.5, dollars)
    prix = {datetime.fromtimestamp(ms / 1000, timezone.utc).date(): p
            for ms, p in get(PRIX_PAR_JOUR.format(ident), tries=2)["prices"]}
    dernier = int(rpc(url, "eth_blockNumber", [], essais=12), 16) - 5  # quelques blocs de marge : tous les nœuds ne sont pas au même bloc
    par_jour = 86_400 // reglage["secondes_par_bloc"]
    for age in range(60):
        fin, debut = dernier - age * par_jour, max(dernier - (age + 1) * par_jour, reglage["premier_bloc"])
        if fin <= debut:
            break
        recu = tokens_recus(solde, debut, fin) / 10 ** reglage["decimales"]
        ajouter(age, recu * prix.get((maintenant - timedelta(days=age + 0.5)).date(), prix_actuel))
    return total


def remplacer_par_montants_lus(by_id, marche):
    """Remplace r30, r7 et rp par les montants lus on-chain : burns au prix actuel (BURNS_LUS), rachats au prix de chaque jour
    (RACHATS_LUS). En cas de panne, garde les derniers montants publiés dans data.json ; à défaut, ceux de DefiLlama."""
    for ident, reglage in {**BURNS_LUS, **RACHATS_LUS}.items():
        prix = (marche.get(ident) or {}).get("current_price")
        if ident not in by_id or not prix:
            continue
        try:
            if ident in RACHATS_LUS:
                by_id[ident].update(lire_rachats(ident, reglage, prix))
            else:
                by_id[ident].update({cle: montant * prix for cle, montant in lire_burns(reglage).items()})
        except Exception as erreur:  # nœud en panne ou réponse imprévue
            print(f"::warning::{by_id[ident]['n']} : montants illisibles on-chain ({erreur}), derniers montants publiés gardés")
            try:
                ancien = next(x for x in lire("data.json")["items"] if x[4] == ident)
                by_id[ident].update(r30=ancien[12], r7=ancien[13], rp=ancien[14])
            except Exception as absent:
                print(f"::warning::{by_id[ident]['n']} : montants de DefiLlama utilisés ({absent!r})")


def main():
    ov = get(OVERVIEW)
    p2 = get(PROTOCOLS)
    parents = {p["id"]: p for p in p2["parentProtocols"]}
    child = {str(p.get("defillamaId")): p for p in p2["protocols"]}

    # 1) regrouper les sous-protocoles sous leur parent (ex. Hyperliquid Perps + Spot)
    groups = {}
    lus = {reglage["groupe"] for reglage in RACHATS_LUS.values()}  # gardés même à 0 $ chez DefiLlama : seuil vérifié après la lecture
    for p in ov["protocols"]:
        v30 = p.get("total30d") or 0
        if v30 <= 0 and p.get("parentProtocol") not in lus:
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
        # à égalité (0 $), d'abord le produit dont DefiLlama décrit les rachats
        g["items"].sort(key=lambda i: (i.get("total30d") or 0, "HoldersRevenue" in (i.get("methodology") or {})), reverse=True)
        top = g["items"][0]
        gecko = (par or {}).get("gecko_id")
        if not gecko:
            for it in g["items"]:
                c = child.get(str(it["defillamaId"]))
                if c and c.get("geckoId"):
                    gecko = c["geckoId"]
                    break
        if not gecko or (g["r30"] < MIN_30D and key not in lus) or top.get("category") == "Chain":
            continue  # pas de token, trop petit, ou simple burn de frais de blockchain
        meth = []
        for it in g["items"]:
            t = (it.get("methodology") or {}).get("HoldersRevenue")
            if t and t not in meth and ((it.get("total30d") or 0) > 0 or key in lus):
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
    remplacer_par_montants_lus(by_id, mk)
    for ident in RACHATS_LUS:
        if ident in by_id and by_id[ident]["r30"] < MIN_30D:
            del by_id[ident]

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
