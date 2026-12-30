"""Preuves on-chain du lot 9 : ce que Kittenswap, Shadow Exchange, Blackhole, VVS Finance et Metronome versent vraiment à
leurs détenteurs, et comparaison des revenus de Stake DAO avec ses rapports mensuels.

Relus à chaque lancement (nœuds publics qui gardent tout l'historique) :
- Kittenswap (HyperEVM) : tokens reçus par le contrat Voter, qui les répartit aussitôt entre les votants (tout ce qui entre
  en ressort). Les KITTEN créés pour les fournisseurs de liquidité (envoyés par le contrat d'émission) ne comptent pas. Valeur :
  prix du jour (Hyperliquid pour HYPE, BTC, ETH, SOL et PUMP, CoinGecko pour KITTEN ; HYPE staké compté au prix du HYPE) ; les
  tokens sans prix comptent pour 0 (liste dans le fichier).
- Shadow (Sonic) : tokens envoyés aux contrats des votants par le contrat qui collecte les frais, dans les tokens de
  TOKENS_SONIC seulement ; les pools de l'ancienne version, collectées par d'autres contrats, ne sont pas dedans.
  DefiLlama, par libellé : jusqu'au 11/08/2026, « Bribes Revenue » additionne les événements NotifyReward des contrats des
  votants, c'est-à-dire ces mêmes frais, déjà comptés dans « Token Swap Fees To Holders ». montants_retenus() retire ce double ;
  ce sont les montants écrits dans pilote_v3_retenu.json (règle « manuel »), à refaire à chaque nouvelle fenêtre.
  Votes de la trésorerie : part des xSHADOW stakés dans VoteModule au début ; ensuite, sa part passe par le coffre AutoVault.
- Part du projet (Kittenswap et Shadow) : votes de sa trésorerie lus au début de chaque mois. part_du_projet() en fait une moyenne,
  chaque mois comptant selon ses frais. C'est une estimation : un votant ne reçoit que les frais des pools pour lesquelles il vote.
- Stake DAO : libellés de DefiLlama, mois par mois, face aux rapports (RAPPORTS_STAKE_DAO, en milliers de dollars). Les rapports
  de janvier à mai 2026 ne donnent pas les commissions en texte (images).

Lectures ponctuelles, recopiées dans CONSTATS : Blackhole (quatre semaines de versements) et VVS Finance (rachats du 07/09 au
28/12/2026), car les nœuds publics d'Avalanche et de Cronos ne gardent que quelques mois ; Metronome (12 versements et soldes) et
Stake DAO (soldes) sur Ethereum, dont le nœud ne cherche que 100 blocs à la fois.
Contrôle : recherche/test_lectures_lot9.py.

Usage : python recherche/lectures_lot9.py   (écrit lectures_lot9.json ; environ 15 minutes)
"""
import json
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import circulation_lot3 as lot3
import circulation_lot9 as lot9
import distribution_ramses as prix
import pilote_v3 as pilote

FICHIER = pilote.ICI / "lectures_lot9.json"
TRANSFERT = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
TRANCHE = 40_000  # blocs par demande

KITTEN = lot9.TOKENS["kittenswap"]["contrat"]
VOTER, EMISSION = "0xb7f7053f7e6c210e6777d5ba758e4b3eca6c88a0", "0xac36d3671f21a5056cd1751e201574d702748c7a"
VEKITTEN, TRESORERIE_KITTEN = lot9.TOKENS["kittenswap"]["exclus"]["contrat_veKITTEN"], "0x5FFF54dEeB9CDBC7Af6299B05766b6DfA05b016b"
# adresse : (nom, décimales, source du prix) ; 1 = dollar, "HL:" bougie Hyperliquid, "CG:" CoinGecko
TOKENS_HYPEREVM = {
    "0x5555555555555555555555555555555555555555": ("WHYPE", 18, "HL:HYPE"), KITTEN: ("KITTEN", 18, "CG:kittenswap"),
    "0xfd739d4e423301ce9385c1fb8850539d657c296d": ("kHYPE", 18, "HL:HYPE"), "0x5748ae796ae46a4f1348a1693de4b50560485562": ("LHYPE", 18, "HL:HYPE"),
    "0xb8ce59fc3717ada4c02eadf9682a9e934f625ebb": ("USDT0", 6, 1), "0xb88339cb7199b77e23db6e890353e22632ba630f": ("USDC", 6, 1),
    "0x9fdbda0a5e284c32744d2f17ee5c74b284993463": ("UBTC", 8, "HL:BTC"), "0xbe6727b535545c67d5caa73dea54865b92cf7907": ("UETH", 18, "HL:ETH"),
    "0x068f321fa8fb9f0d135f290ef6a3e2813e1c8a29": ("USOL", 9, "HL:SOL"), "0x27ec642013bcb3d80ca3706599d3cda04f6f4452": ("UPUMP", 6, "HL:PUMP"),
}
COLLECTEUR = "0x949e7b2f3f66eae761a9397346ddbd719f046c0e"
XSHADOW, VOTE_MODULE, AUTOVAULT = (lot9.TOKENS["shadow-exchange"]["exclus"]["contrat_xSHADOW"], "0xDCB5A24ec708cc13cee12bFE6799A78a79b666b4",
                                   "0x1a99E55A2F6ae7d64bcfeDE80837b5884b1B1D74")
TRESORERIE_SHADOW = "0xE25E95F75432A79D31256CC3026E24AAA5540882"
TOKENS_SONIC = {
    "0x039e2fb66102314ce7b64ce5ce3e5183bc94ad38": ("wS", 18, "HL:S"), "0x29219dd400f2bf60e5a23d13be72b486d4038894": ("USDC.e", 6, 1),
    "0x50c42deacd8fc9773493ed674b675be577f2634b": ("WETH", 18, "HL:ETH"), "0x0555e30da8f98308edb960aa94c0db47230d2b9c": ("WBTC", 8, "HL:BTC"),
    lot9.TOKENS["shadow-exchange"]["contrat"]: ("SHADOW", 18, "CG:shadow-2"),
}
# La trésorerie de Shadow est passée de VoteModule à AutoVault entre le 25/03 et le 03/04/2026 : au 1er avril, ses xSHADOW n'étaient
# ni dans l'un ni dans l'autre. Lecture faite deux jours plus tard, pour ne pas compter un demi-mois sans votes.
DATE_AUTOVAULT = {"2026-04-01": "2026-04-03"}
DOUBLE = "Bribes Revenue"  # libellé DefiLlama des frais de Shadow comptés une seconde fois

# Rapports mensuels de l'association Stake DAO, en milliers de dollars : commissions des produits (dont Votemarket), versements
# aux détenteurs qui stakent (en plus des commissions, qui vont à la trésorerie) et rachats de SDT.
RAPPORTS_STAKE_DAO = {
    "2026-06": {"commissions": 74.1, "votemarket": 40.4, "versements": 26.4, "rachats": 22.5, "url": "https://gov.stakedao.org/t/stake-dao-association-june-2026-report/1143"},
    "2026-07": {"commissions": 88.8, "votemarket": 43.6, "versements": 35.4, "rachats": 15.0, "url": "https://gov.stakedao.org/t/stake-dao-association-july-2026-report/1170"},
    "2026-08": {"commissions": 102.5, "votemarket": 57.5, "versements": 32.0, "rachats": 22.5, "url": "https://gov.stakedao.org/t/stake-dao-association-august-2026-report/1172"},
    "2026-09": {"commissions": 77.0, "votemarket": 38.2, "versements": 34.1, "rachats": 0, "url": "https://gov.stakedao.org/t/stake-dao-association-september-2026-report/1178"},
    "2026-10": {"commissions": 79.3, "votemarket": 36.7, "versements": 41.5, "rachats": 0, "url": "https://gov.stakedao.org/t/stake-dao-association-october-2026-report/1204"},
    "2026-11": {"commissions": 96.4, "votemarket": 45.8, "versements": 20.6, "rachats": 0, "url": "https://gov.stakedao.org/t/stake-dao-association-november-2026-report/1241"},
}

CONSTATS = {
    "blackhole": {
        # Transferts vers les 148 contrats des votants (internal_bribes du GaugeManager), dans six tokens (USDC, WAVAX, BTC.b,
        # USDt, WETH.e, BLACK), au prix du jour. Chaque versement porte sur les frais de la semaine d'avant.
        "lu_le": "2026-12-30", "gauge_manager": "0x59aa177312Ff6Bdf39C8Af6F46dAe217bf76CBf6",
        "versements_usd": {"2026-11-19": 14171, "2026-11-26": 10437, "2026-12-05": 10163, "2026-12-10": 5500},
        "par_token_usd": {"USDC": 14970, "WAVAX": 14798, "BTC.b": 4711, "USDt": 4361, "WETH.e": 773, "BLACK": 659},
        "defillama_usd": {"du": "2026-11-12", "au": "2026-12-09", "montant": 43410},
        "black_detruits_supermassive": 1014459702,
    },
    "vvs-finance": {
        # Contrat 0x3bc41521a7bf38b279fc5c3bd6c0dc290767b115 : à chaque passage, il retire les frais en parts de pools, achète des VVS et en envoie 80 % au contrat xVVS
        # et 20 % à la trésorerie (0xe09f3b486c6d45cf7017d5d45dfb3ab35f8a51b8). Tous les VVS entrés dans xVVS sans créer de xVVS viennent de lui. Prix CoinGecko
        # du jour. Une tranche de 10 000 blocs sur 2 262 n'a pas pu être lue pour les soldes des gros comptes, aucune pour les rachats.
        "lu_le": "2026-12-30", "du": "2026-09-07", "au": "2026-12-28", "vvs_verses_xvvs": 115800000000, "passages": 67,
        "usd_par_mois": {"2026-09": 23996, "2026-10": 14162, "2026-11": 23186, "2026-12": 23771},
        "defillama_usd_par_mois": {"2026-09": 27741, "2026-10": 31751, "2026-11": 30505, "2026-12": 27230},
        "part_xvvs_pct": 80, "vvs_par_xvvs": {"2026-09-06": 1.4900945, "2026-12-30": 1.5302713},
        "creations_vvs": 0, "offre_hors_adresse_de_burn": 95109368254448, "offre_coingecko_2025-12-17": 95109375961781,
        "contrat_equipe": {"adresse": "0x025322f210e6a7546C3F080325eDbE692B25C1Ea", "vvs": 20397544490075, "mouvements": 0},
        "contrat_recompenses": {"adresse": "0xDccd6455AE04b03d785F12196B492b18129564bc", "vvs": 15261338930682},
        "xvvs": {"adresse": "0x7fE4DB9063b7Dd7ba55313B9c258070bEd2C143A", "vvs": 4229283795961},
    },
    "metronome": {
        # MET envoyés au contrat de versement des esMET (dripRewardAmount), par le portefeuille
        # 0xb3983cddba4b127960a4cdd531ab989264509e23 du projet.
        "lu_le": "2026-12-30", "tresorerie": "0xd1DE3F9CD4AE2F23DA941a67cA4C739f8dD9Af33",
        "coffre": "0xce3187216b39ed222319d877956ac6b2ef1961e9", "contrat_de_versement": "0x33f081A0f0240d0ed7e45C36848c01D7Ad8038E9",
        "met_verses": {"2026-01-05": 127900, "2026-02-05": 146372, "2026-03-04": 151118, "2026-04-02": 152882, "2026-05-02": 137966,
                       "2026-06-01": 128718, "2026-07-02": 116890, "2026-08-05": 89754, "2026-09-09": 100000, "2026-10-07": 100000,
                       "2026-11-10": 100000, "2026-12-11": 100000},
        "novembre": {"sortie_du_coffre": "2026-11-10T05:03:59Z", "tx_sortie": "0x61f2fc0534364ab6c5067ee53a7644d37a345b5cf6e8e4422c63f74f673c4511",
                     "versement": "2026-11-10T05:08:47Z", "tx_versement": "0xe45cdd627da84037bd9ab4743bb21926074eac9b988be898f110f2ff1f6cf2e4"},
        "soldes_met": {"2025-12-15": {"tresorerie": 4071460, "coffre": 0, "esMET": 1493482},
                       "2026-12-15": {"tresorerie": 5053730, "coffre": 394019, "esMET": 2476046}},
        # Baisse de 850 000 MET chez CoinGecko : ce même montant est retiré de pools puis envoyé à la trésorerie.
        "decembre": {"date": "2026-12-11", "met_vers_tresorerie": 850000, "tx": "0x4537a142bf0ee2ce1456d65d8a62df0dd37a446b958bf6503c8a5abbae87c666",
                     "circulation_coingecko": {"2026-12-11": 8521347, "2026-12-12": 7671347}},
    },
    "stake-dao": {"soldes_sdt_2026-12-15": {"offre_ethereum": 70639383, "vlSDT": 42518608, "veSDT": 5092035}},
}


def sujet(adresse):
    return "0x" + adresse[2:].lower().rjust(64, "0")


def transferts(rpc, sujets, bas, haut, adresses=None, pas=TRANCHE):
    """[(bloc, token, expéditeur, montant)] ; une tranche trop grosse pour le nœud est coupée en quatre."""
    demande = {"topics": sujets, "fromBlock": hex(bas), "toBlock": hex(min(bas + pas - 1, haut))} | ({"address": adresses} if adresses else {})
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs", "params": [demande]}).encode()
    for essai in range(8):
        try:
            requete = urllib.request.Request(rpc, corps, {"Content-Type": "application/json", "User-Agent": "buyback-index"})
            with urllib.request.urlopen(requete, timeout=90) as reponse:
                resultat = json.load(reponse)
        except OSError as erreur:
            resultat = {"error": str(erreur)}
        if "result" in resultat:
            return [(int(e["blockNumber"], 16), e["address"], "0x" + e["topics"][1][-40:], int(e["data"], 16))
                    for e in resultat["result"] if len(e["topics"]) == 3 and e["data"] != "0x"]
        if "too many" in str(resultat["error"]) and pas > 10:
            quart = pas // 4
            return [x for b in range(bas, min(bas + pas, haut + 1), quart) for x in transferts(rpc, sujets, b, min(b + quart - 1, haut), adresses, quart)]
        time.sleep(2 * (essai + 1))
    raise ValueError(f"transferts depuis le bloc {bas} : {resultat['error']}")


def valeurs(rpc, sujets, tokens, blocs, sauf=(), adresses=None):
    """({mois: dollars}, {token: dollars}, {token sans prix: nombre}) entre le premier et le dernier jour de blocs {jour: bloc}."""
    jours = sorted(blocs)
    bas, haut = blocs[jours[0]], blocs[jours[-1]] - 1
    with ThreadPoolExecutor(6) as groupe:
        lots = groupe.map(lambda b: transferts(rpc, sujets, b, min(b + TRANCHE - 1, haut), adresses), range(bas, haut + 1, TRANCHE))
        lignes = [x for lot in lots for x in lot]
    series = {s: prix.prix_coingecko(s[3:]) if s[:3] == "CG:" else prix.bougies(s[3:]) for s in {t[2] for t in tokens.values() if t[2] != 1}}
    bornes, mois, par_token, sans = [(blocs[j], j) for j in jours], Counter(), Counter(), Counter()
    i = 0
    for bloc, token, de, montant in sorted(lignes):
        while i + 1 < len(bornes) and bornes[i + 1][0] <= bloc:
            i += 1
        jour = bornes[i][1]
        if (token, de) in sauf:
            continue
        if token not in tokens:
            sans[token] += 1
            continue
        nom, decimales, source = tokens[token]
        usd = montant / 10 ** decimales * (1 if source == 1 else prix.prix_du_jour(series[source], jour))
        mois[jour[:7]] += usd
        par_token[nom] += usd
    return ({m: round(v) for m, v in sorted(mois.items())}, {t: round(v) for t, v in par_token.most_common()}, dict(sans))


def libelles(slug, donnee, fin):
    """{jour: {libellé: dollars}} de DefiLlama sur la fenêtre de 365 jours."""
    url = f"https://api.llama.fi/v2/chart/fees/protocol/{slug}/label-breakdown?dataType={donnee}"
    points = pilote.obtenir(url, f"DefiLlama {slug}", a := [])
    if not points:
        raise ValueError(f"DefiLlama : {a}")
    jours = {str(datetime.fromtimestamp(t, timezone.utc).date()): v for t, v in points}
    return {j: v for j, v in jours.items() if str(fin - timedelta(364)) <= j <= str(fin)}


def reverses_par_mois(slug, fin):
    """{mois: dollars} reversés aux détenteurs d'après DefiLlama (Holders Revenue) sur la fenêtre de 365 jours."""
    donnees = pilote.obtenir(f"https://api.llama.fi/summary/fees/{slug}?dataType=dailyHoldersRevenue", f"DefiLlama {slug}", a := [])
    if not donnees:
        raise ValueError(f"DefiLlama : {a}")
    mois = Counter()
    for t, v in donnees["totalDataChart"]:
        jour = str(datetime.fromtimestamp(t, timezone.utc).date())
        if str(fin - timedelta(364)) <= jour <= str(fin):
            mois[jour[:7]] += v
    return {m: round(v) for m, v in sorted(mois.items())}


def montants_retenus(jours, fin):
    """Montants de la règle « manuel » de Shadow : {période: {retenu, double, dernier_jour_double}}."""
    resultat = {}
    for n in pilote.DUREES:
        periode = {j: v for j, v in jours.items() if j > str(fin - timedelta(n))}
        resultat[f"{n}j"] = {"retenu": round(sum(x for v in periode.values() for l, x in v.items() if l != DOUBLE), 2),
                             "double": round(sum(v.get(DOUBLE, 0) for v in periode.values()), 2)}
    resultat["dernier_jour_double"] = max((j for j, v in jours.items() if v.get(DOUBLE)), default=None)
    return resultat


def par_mois(jours, choix):
    mois = Counter()
    for j, v in jours.items():
        mois[j[:7]] += sum(x for l, x in v.items() if choix(l))
    return {m: round(v) for m, v in sorted(mois.items())}


def uint(rpc, contrat, donnees, bloc):
    return lot3.nombre(rpc, contrat, donnees, bloc) / lot3.UNITE


def part_du_projet(usd_par_mois, parts):
    """Part des votes de la trésorerie sur la période : moyenne du début et de la fin de chaque mois, pondérée par ses frais.
    parts : {date: part}, une lecture au premier jour, au 1er de chaque mois et au dernier jour."""
    valeurs_lues = [parts[d] for d in sorted(parts)]
    if len(valeurs_lues) != len(usd_par_mois) + 1:
        raise ValueError("il faut une lecture au début et à la fin de chaque mois")
    mois = [usd_par_mois[m] for m in sorted(usd_par_mois)]
    return round(sum(usd * (a + b) / 2 for usd, a, b in zip(mois, valeurs_lues, valeurs_lues[1:])) / sum(mois), 4)


def votes_kittenswap(bloc):
    """Votes de la trésorerie : balanceOf, tokenOfOwnerByIndex puis balanceOfNFT, sur le total totalVotingPower."""
    lire = lambda selecteur, *mots: lot3.nombre(lot3.HYPEREVM, VEKITTEN, selecteur + "".join(format(m, "064x") for m in mots), bloc)
    proprietaire = int(TRESORERIE_KITTEN, 16)
    identifiants = [lire("0x2f745c59", proprietaire, i) for i in range(lire("0x70a08231", proprietaire))]
    votes = sum(lire("0xe7e242d4", i) for i in identifiants) / lot3.UNITE
    total = lire("0x671b3793") / lot3.UNITE
    return {"votes": round(votes), "votes_total": round(total), "part": round(votes / total, 4)}


def votes_shadow(bloc):
    total = uint(lot9.SONIC, VOTE_MODULE, lot3.TOTAL_SUPPLY, bloc)
    solde = lambda contrat: uint(lot9.SONIC, contrat, lot3.BALANCE_OF + sujet(TRESORERIE_SHADOW)[2:], bloc)
    existe = lot3.appel(lot9.SONIC, "eth_getCode", [AUTOVAULT, hex(bloc)]) != "0x"  # AutoVault n'existait pas au début de la période
    direct, coffre = solde(VOTE_MODULE), solde(AUTOVAULT) if existe else 0
    return {"direct": round(direct), "par_AutoVault": round(coffre), "votes_total": round(total), "part": round((direct + coffre) / total, 4)}


def main():
    fin = date.fromisoformat(pilote.lire(pilote.RESULTATS)["date_fin"])
    jours = [fin - timedelta(364) + timedelta(i) for i in range(366)]
    dates = [str(j) for j in jours[:365] if j in (jours[0], fin) or j.day == 1]  # lectures des votes
    objet = {"a_propos": "Preuves du lot 9. Méthode : en-tête de recherche/lectures_lot9.py. Contrôle : recherche/test_lectures_lot9.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin)}
    blocs = prix.blocs_des_jours(lot3.HYPEREVM, jours)
    mois, tokens, sans = valeurs(lot3.HYPEREVM, [TRANSFERT, None, sujet(VOTER)], TOKENS_HYPEREVM, blocs, {(KITTEN, EMISSION)})
    objet["kittenswap"] = {"voter": VOTER, "usd_365j": sum(mois.values()), "usd_par_mois": mois, "usd_par_token": tokens, "tokens_sans_prix": sans,
                           "defillama_reverse_par_mois": {s: reverses_par_mois(s, fin) for s in ("kittenswap-finance", "kittenswap-algebra")},
                           "tresorerie": TRESORERIE_KITTEN, "votes_de_la_tresorerie": {d: votes_kittenswap(blocs[d]) for d in dates}}
    objet["kittenswap"]["part_du_projet"] = part_du_projet(mois, {d: v["part"] for d, v in objet["kittenswap"]["votes_de_la_tresorerie"].items()})
    blocs = prix.blocs_des_jours(lot9.SONIC, jours)
    mois, tokens, _ = valeurs(lot9.SONIC, [TRANSFERT, sujet(COLLECTEUR)], TOKENS_SONIC, blocs, adresses=list(TOKENS_SONIC))
    detail, clmm = (libelles(s, "dailyHoldersRevenue", fin) for s in ("shadow-exchange", "shadow-exchange-clmm"))
    objet["shadow-exchange"] = {
        "collecteur": COLLECTEUR, "usd_365j": sum(mois.values()), "usd_par_mois": mois, "usd_par_token": tokens,
        "defillama_frais_par_mois": par_mois(detail, lambda l: l == "Token Swap Fees To Holders"),
        "defillama_double_par_mois": par_mois(detail, lambda l: l == DOUBLE), "montants_retenus": montants_retenus(detail, fin),
        # pools concentrées seules : celles dont les frais passent par ce collecteur
        "defillama_pools_concentrees": {l: par_mois(clmm, lambda x: x == l) for l in ("Token Swap Fees To Holders", DOUBLE)},
        "tresorerie": TRESORERIE_SHADOW, "votes_de_la_tresorerie": {d: votes_shadow(blocs[d]) for d in (DATE_AUTOVAULT.get(d, d) for d in dates)}}
    objet["shadow-exchange"]["part_du_projet"] = part_du_projet(mois, {d: v["part"] for d, v in objet["shadow-exchange"]["votes_de_la_tresorerie"].items()})
    detail = libelles("stake-dao", "dailyRevenue", fin)
    objet["stake-dao"] = {
        "rapports_milliers_usd": RAPPORTS_STAKE_DAO, "defillama_revenus_par_mois": par_mois(detail, lambda l: True),
        "defillama_versements_par_mois": par_mois(detail, lambda l: l == "Staking Rewards To Holders"),
        "defillama_incitations_par_mois": par_mois(detail, lambda l: l == "Bribes Revenue")} | CONSTATS["stake-dao"]
    objet |= {k: v for k, v in CONSTATS.items() if k != "stake-dao"}
    detail = libelles("metronome", "dailyRevenue", fin)
    objet["metronome"] |= {"defillama_reverse_par_mois": reverses_par_mois("metronome", fin),
                           "defillama_revenus_par_mois": par_mois(detail, lambda l: True),
                           "defillama_commissions_echange_par_mois": par_mois(detail, lambda l: l == "Synth Swap Fees")}
    objet["blackhole"] |= {"defillama_reverse_par_mois": reverses_par_mois("blackhole", fin)}
    FICHIER.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("Kittenswap", objet["kittenswap"]["usd_365j"], objet["kittenswap"]["part_du_projet"], "\nShadow", objet["shadow-exchange"]["usd_365j"],
          objet["shadow-exchange"]["montants_retenus"], objet["shadow-exchange"]["part_du_projet"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
