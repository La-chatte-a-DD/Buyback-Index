"""Preuves on-chain du lot 10 : ce que Rocket Pool, Beefy et Topaz versent vraiment à leurs détenteurs, circulation de LPT et de TOPAZ,
burns de Quickswap et données manquantes de Minswap. Pour les frais partagés de Livepeer : distribution_livepeer.py.

Relus à chaque lancement :
- Rocket Pool (Ethereum) : chaque megapool envoie la part des détenteurs (« voter share ») au contrat RocketRewardsPool ; il la
  distribue en une fois à la fin de chaque période de 28 jours. DefiLlama la compte dès l'envoi. a_verser() = ce qui attend
  encore à la fin de la fenêtre ; c'est le montant exclu dans pilote_v3_retenu.json, à refaire à chaque nouvelle fenêtre.
  Ce contrat est lu à chaque minuit UTC et comparé à DefiLlama : un jour très différent est un trou de DefiLlama (« trous »),
  à ajouter aux revenus (revenus_oublies) et, s'il n'est pas encore versé, aux exclusions.
- Beefy (Ethereum) : ETH versés chaque semaine au pool des stakers de BIFI (rBIFI), déduits de rewardInfo(0) (débit et date de fin)
  lu deux fois par jour. Valeur : prix de l'ETH du jour (Hyperliquid).
- Topaz (BNB Chain), sans nœud d'archive : les contrats gardent tout leur historique.
  · frais et incitations versés aux votants : tokenRewardsPerEpoch de chaque contrat de récompense, semaine par semaine. Le
    second token d'un couple, sans prix connu, est compté à la valeur du premier (« estime ») ;
  · circulation : 500 M au départ + créations hebdomadaires (Minter, RewardsDistributor) − tokens bloqués (pointHistory). Avec
    500 M, le chiffre de CoinGecko est retrouvé à 0,02 % près en juin ; l'offre d'aujourd'hui est alors calculée à 0,02 % près
    (0,19 M de trop : sans doute des TOPAZ envoyés au RewardsDistributor sans avoir été créés cette semaine-là). Chaque saut
    de CoinGecko est comparé à cette lecture (sauts_coingecko) ; un blocage à durée limitée n'y compte que pour ses votes.
    Au lancement (18/05/2026, 0 h UTC), cette lecture sert de départ à circulation_topaz.json (circulation_lot10.py) ;
  · votes du projet : les deux blocages de l'adresse « team » du contrat Minter.
- Livepeer (Arbitrum) : offre mondiale de LPT au début d'un round, = tokens créés ÷ taux du round (événement SetCurrentRewardTokens).

Lectures ponctuelles, recopiées dans CONSTATS : Quickswap (le nœud public de Polygon garde environ cinq semaines d'événements) et
Minswap (API du projet, lue dans un navigateur).
Contrôle : recherche/test_lectures_lot10.py.

Usage : python recherche/lectures_lot10.py [rocket-pool beefy topaz livepeer]   (écrit lectures_lot10.json ; environ 20 minutes)
"""
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import circulation_lot3 as lot3
import distribution_livepeer as livepeer
import distribution_ramses as prix
import lectures_lot9 as lot9
import pilote_v3 as pilote

FICHIER = pilote.ICI / "lectures_lot10.json"
ETHEREUM, BNB, ARBITRUM = lot3.ETHEREUM, "https://bsc-rpc.publicnode.com", livepeer.ARBITRUM
UNITE, SEMAINE = lot3.UNITE, 604800

REWARDS_POOL, NODE_STAKING = "0xCBa5951FC706fc783b7C142DAe8576EBe29C41FD", "0xedfc7dcae43ff954577a2875a9d805874490ee3e"
FEE_BATCH, POOL_BIFI = "0x65f2145693bE3E75B8cfB2E318A3a74D057e6c7B", "0xb1f131437e314614313aab3a3016fa05c1b0e087"
BIFI, TRESORERIE_BIFI = "0xB1F1ee126e9c96231Cc3d3fAD7C08b4cf873b1f1", "0xc9C61194682a3A5f56BF9Cd5B59EE63028aB6041"
TOPAZ, VETOPAZ = "0xdf002282c1474c9592780618adda7eaa99998abd", "0xe951ac65efe86682311ab0d8995e7a58750c5eb3"
VOTER, MINTER, REBASE = ("0x2F80F810a114223AC69E34E84E735CaD515dAD67", "0x606794d37991a426a189fd9fa8664d339a77f8ae",
                         "0x85e15e7ad4f20d5ca3a1104b1c2cce72f5f683db")
PREMIERE_SEMAINE, PREMIERE_CREATION = 1778716800, 1779321600  # 14/05 et 21/05/2026, 0 h UTC
OFFRE_DE_DEPART, LANCEMENT = 5e8, date(2026, 5, 18)  # premiers blocages le 17/05/2026 à 3 h 26 UTC : lecture le lendemain à 0 h
# token : source du prix ; 1 = dollar, sinon bougie Hyperliquid
PRIX_BNB = {"USDT": 1, "USDC": 1, "USD1": 1, "WBNB": "BNB", "BTCB": "BTC", "ETH": "ETH", "SOL": "SOL", "XRP": "XRP", "DOGE": "DOGE",
            "ZEC": "ZEC", "ASTER": "ASTER", "Cake": "CAKE"}
MINTER_LPT, TAUX_DU_ROUND = "0xc20de37170b45774e6cd3d2304017fc962f27252", "0x39567a366345edf17f50c1967a31b597745186c4632f34c4f8ebe06b6890784d"
DATES_LPT = ("2025-12-15", "2026-01-01", "2026-02-01", "2026-02-12", "2026-06-01", "2026-10-01", "2026-12-06", "2026-12-15")

CONSTATS = {
    "quickswap": {
        # QUICK envoyés à l'adresse de burn sur Polygon par les trois portefeuilles qui reçoivent les frais, au prix CoinGecko du jour.
        "lu_le": "2026-12-30", "du": "2026-11-21", "au": "2026-12-29", "quick_brules": 4200000, "usd_brules": 10974,
        "portefeuilles_des_frais": ["0x98081c719f3f77e997833b709448180d1c393348", "0x8927e103978f5f812b8cff3ca3479c640b167130",
                                    "0xe3af0aadfb19e3bdb889465d492451a17167d081"],
        "quick_vers_la_tresorerie": 660000, "tresorerie": "0x861d45bf90fcd16646459487af406ffd9f2af15c", "tresorerie_quick": 245000000,
        "quick_vers_un_autre_portefeuille": 400000, "autre_portefeuille": "0x96e363c9411a8e2aee6711ab74e468f39bbd386f",
        "defillama_usd": {"revenus": 52575, "reverses": 36802},
        "adresse_de_burn_quick": {"2026-06-29": 80047066, "2026-12-30": 154741911},
        # brûlés hors rachats : 20 M de la trésorerie (vote du 03/07/2026) et 15,8 M d'anciens QUICK jamais convertis (08/12/2026)
        "anciens_quick_brules": {"date": "2026-12-08", "quick": 15800000, "tx": "0xefcf9e356f5d58cedad8ccb8e46839b37a3e16cbe21543c5d85c21f4f34a9ee7"},
        "votes": [
            {"titre": "QUICK Tokenomics Update - The Ultimate Refresh", "fin": "2025-06-25", "url": "https://blog.quickswap.exchange/posts/governance-proposal-quick-tokenomics-update-the-ultimate-refresh",
             "part_de_la_dao_pct": {"recompenses_des_fournisseurs_de_liquidite": 50, "burn": 40, "liquidite_de_la_tresorerie": 10}},
            {"titre": "Temporary Revenue Reallocation to Accelerate QuickSwap Protocol Expansion", "fin": "2026-08-10", "fondation_pct": 80, "dao_pct": 20,
             "duree_mois": 3, "url": "https://snapshot.org/#/s:quickvote.eth"},
            {"titre": "Strategy Update for QuickSwap Protocol Revenue Reallocation", "fin": "2026-11-11", "fondation_pct": 80, "dao_pct": 20,
             "duree_mois": 3, "url": "https://snapshot.org/#/s:quickvote.eth/proposal/0x5f63f0a2d3c12a0eae3ce70577a32c4001dd035464f03ce18c8656e40edc76d1"}],
        # le troisième portefeuille a aussi envoyé 11 M QUICK à l'adresse zéro et en a reçu 11,08 M d'un contrat : aller-retour, non compté
        "part_reversee_chez_defillama_pct": {"du 2025-12-16 au 2026-07-06": 80, "depuis le 2026-07-07": 70}},
    "minswap": {
        # https://api-mainnet-prod.minswap.org/defillama/v2/fee-series?from_timestamp=…&to_timestamp=… (en ADA), la source de DefiLlama
        "lu_le": "2026-12-30", "premier_jour_defillama_minswap_dex": "2026-01-01",
        "manquant": {"du": "2025-12-16", "au": "2025-12-31", "jours": 16, "revenus_ada": 254450, "reverses_ada": 180771},
        "annee": {"du": "2025-12-16", "au": "2026-12-15", "revenus_ada": 3824803, "reverses_ada": 2279459}},
}


def uint(rpc, contrat, donnees, bloc="latest"):
    reponse = lot3.appel(rpc, "eth_call", [{"to": contrat, "data": donnees}, bloc if isinstance(bloc, str) else hex(bloc)], essais=20)
    return livepeer.mots(reponse)


def mot(valeur):
    return format(valeur, "064x") if isinstance(valeur, int) else valeur[2:].lower().rjust(64, "0")


def adresse(valeur):
    return "0x" + format(valeur, "040x")


def minuit(jour):
    return int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())


def jour_utc(instant):
    return str(datetime.fromtimestamp(instant, timezone.utc).date())


def holders_revenue(slug, fin):
    donnees = pilote.obtenir(f"https://api.llama.fi/summary/fees/{slug}?dataType=dailyHoldersRevenue", slug, a := [])
    if not donnees:
        raise ValueError(f"DefiLlama : {a}")
    jours = {jour_utc(t): v for t, v in donnees["totalDataChart"]}
    return {j: v for j, v in sorted(jours.items()) if str(fin - timedelta(364)) <= j <= str(fin)}


# --- Rocket Pool

def a_verser(reverses, derniere, reste_le_soir, prix_eth):
    """Dollars comptés par DefiLlama mais pas encore distribués à la fin de la fenêtre : montants des jours qui suivent la dernière
    distribution, plus ce qui était déjà entré le soir même (reste_le_soir, en ETH)."""
    return round(sum(v for j, v in reverses.items() if j > derniere) + reste_le_soir * prix_eth, 2)


def trous(jours):
    """Jours où DefiLlama s'écarte de la lecture on-chain de plus de 60 $ et de plus de 5 %."""
    return [x for x in jours if abs(x["usd"] - x["defillama"]) > max(60, 0.05 * x["usd"])]


def rocket_pool(fin, eth):
    dernier = int(lot3.appel(ETHEREUM, "eth_blockNumber", []), 16)
    fin_bloc = lot3.premier_bloc(ETHEREUM, minuit(fin + timedelta(1)), dernier)
    attente = lambda bloc: uint(ETHEREUM, REWARDS_POOL, "0xf96fef66", bloc)[0] / UNITE  # getPendingVoterShare()
    suivant, versements = uint(ETHEREUM, REWARDS_POOL, "0xf21c150c")[0], []  # getRewardIndex()
    for i in range(suivant - 1, 0, -1):
        bloc = uint(ETHEREUM, REWARDS_POOL, "0xab772cb1" + mot(i))[0]  # getClaimIntervalExecutionBlock(uint256)
        montant = attente(bloc - 1)
        if not montant:
            break
        versements.append({"periode": i, "date": jour_utc(lot3.horodatage(ETHEREUM, bloc)), "bloc": bloc, "eth": round(montant, 6)})
    versements.sort(key=lambda x: x["periode"])
    dans = [v for v in versements if v["date"] <= str(fin)]
    derniere = date.fromisoformat(dans[-1]["date"])
    reverses = holders_revenue("rocket-pool", fin)
    reste = attente(lot3.premier_bloc(ETHEREUM, minuit(derniere + timedelta(1)), dernier))
    jours, bloc, avant = [], None, 0
    for k in range((fin - date.fromisoformat(min(reverses))).days + 2):
        j = date.fromisoformat(min(reverses)) + timedelta(k)
        # un jour = environ 7 175 blocs de 12 s : on cherche seulement dans les 300 blocs autour
        suivant = lot3.premier_bloc(ETHEREUM, minuit(j), dernier) if bloc is None else bloc_du_minuit(j, bloc)
        lu = attente(suivant)
        if bloc is not None:
            veille = str(j - timedelta(1))
            mis = lu - avant + sum(v["eth"] for v in versements if bloc <= v["bloc"] < suivant)
            jours.append({"date": veille, "eth": round(mis, 6), "usd": round(mis * prix.prix_du_jour(eth, veille), 2), "defillama": round(reverses[veille], 2)})
        bloc, avant = suivant, lu
    soir = lot3.premier_bloc(ETHEREUM, minuit(fin), dernier)
    stakes = {n: round(uint(ETHEREUM, NODE_STAKING, s, soir)[0] / UNITE) for n, s in (("megapools", "0x978fe3ed"), ("ancien_modele", "0x68325022"))}
    return {"contrat": REWARDS_POOL, "rpl_stakes": stakes, "versements": versements, "eth_verses": round(sum(v["eth"] for v in dans), 4),
            "eth_en_attente_a_la_fin": round(attente(fin_bloc), 6), "defillama_usd": round(sum(reverses.values()), 2),
            "premier_jour_defillama": min(reverses), "lu_usd": round(sum(x["usd"] for x in jours), 2), "trous": trous(jours), "a_verser_usd": a_verser(reverses, str(derniere), reste, prix.prix_du_jour(eth, str(derniere)))}


def bloc_du_minuit(jour, veille):
    bas, haut, instant = veille + 7000, veille + 7300, minuit(jour)
    if not lot3.horodatage(ETHEREUM, bas) < instant <= lot3.horodatage(ETHEREUM, haut):
        raise ValueError(f"Ethereum, {jour} : minuit hors des blocs {bas} à {haut}")
    while haut - bas > 1:
        milieu = (bas + haut) // 2
        bas, haut = (milieu, haut) if lot3.horodatage(ETHEREUM, milieu) < instant else (bas, milieu)
    return haut


# --- Beefy

def versements(lectures):
    """[(jour, ETH)] : chaque changement de date de fin est un versement = débit × durée − ce qui restait à distribuer."""
    resultat, avant = [], None
    for _, fin, duree, _, debit in lectures:
        if avant and fin != avant[0]:
            resultat.append((jour_utc(fin - duree), (debit * duree - max(0, avant[0] - (fin - duree)) * avant[1]) / UNITE))
        avant = (fin, debit)
    return resultat


def beefy(fin, eth):
    dernier = int(lot3.appel(ETHEREUM, "eth_blockNumber", []), 16)
    bas, haut = (lot3.premier_bloc(ETHEREUM, minuit(j), dernier) for j in (fin - timedelta(364), fin + timedelta(1)))
    blocs = [bas + (haut - bas) * k // 730 for k in range(731)]
    with ThreadPoolExecutor(3) as groupe:
        lectures = list(groupe.map(lambda b: uint(ETHEREUM, POOL_BIFI, "0x81a00f83" + mot(0), b)[:5], blocs))
    lignes = versements(lectures)
    mois = Counter()
    for j, v in lignes:
        mois[j[:7]] += v * prix.prix_du_jour(eth, j)
    soir = lot3.premier_bloc(ETHEREUM, minuit(fin), dernier)
    soldes = {n: round(uint(ETHEREUM, BIFI, lot3.BALANCE_OF + mot(x), soir)[0] / UNITE) for n, x in (("stakes", POOL_BIFI), ("tresorerie", TRESORERIE_BIFI))}
    return {"pool": POOL_BIFI, "contrat_de_partage": FEE_BATCH, "soldes_bifi": soldes, "versements_eth": {j: round(v, 6) for j, v in lignes},
            "usd_par_mois": {m: round(v) for m, v in sorted(mois.items())}, "usd_365j": round(sum(mois.values())),
            "part_tresorerie_pour_mille": {n: uint(ETHEREUM, FEE_BATCH, "0xcc32d176", b)[0] for n, b in (("debut", bas), ("fin", haut))},
            "defillama_reverse_par_mois": lot9.reverses_par_mois("beefy", fin)}


# --- Topaz

def creations(rebases):
    """{jeudi 0 h UTC: tokens créés} : émission (10 M, +3 % par semaine 14 fois, puis −1 %) et rebase, plus 5 % du tout pour l'équipe."""
    resultat, semaine = {}, 1e7
    for n, instant in enumerate(sorted(rebases), 1):
        resultat[instant] = (semaine + rebases[instant]) / 0.95
        semaine *= 1.03 if n < 15 else 0.99
    return resultat


def point_avant(contrat, dernier, instant, memoire):
    """Dernier point de l'historique des blocages (pointHistory) avant un instant : [votes, pente, heure, bloc, blocages permanents]."""
    def lire(i):
        if i not in memoire:
            memoire[i] = [v - 2 ** 256 if v >> 255 else v for v in uint(BNB, contrat, "0x8ad4c447" + mot(i))]
        return memoire[i]
    bas, haut = 1, dernier
    while bas < haut:
        milieu = (bas + haut + 1) // 2
        bas, haut = (milieu, haut) if lire(milieu)[2] <= instant else (bas, milieu - 1)
    return lire(bas)


def contrats_de_recompense(i):
    pool = adresse(uint(BNB, VOTER, "0xac4afa38" + mot(i))[0])
    jauge = adresse(uint(BNB, VOTER, "0xb9a09fd5" + mot(pool))[0])
    return {nom: adresse(uint(BNB, VOTER, s + mot(jauge))[0]) for nom, s in (("frais", "0xc4f08165"), ("incitations", "0x929c8dcd"))}


def recompenses(contrat, semaines):
    """{token: {semaine: montant brut}} d'un contrat de récompense."""
    tokens = [adresse(uint(BNB, contrat, "0xf301af42" + mot(k))[0]) for k in range(uint(BNB, contrat, "0xe6886396")[0])]
    return {t: {s: v for s in semaines if (v := uint(BNB, contrat, "0x92777b29" + mot(t) + mot(s))[0])} for t in tokens}


def nom_et_decimales(token):
    brut = bytes.fromhex(lot3.appel(BNB, "eth_call", [{"to": token, "data": "0x95d89b41"}, "latest"])[2:])
    return brut[64:64 + int.from_bytes(brut[32:64], "big")].decode("utf8", "replace"), uint(BNB, token, "0x313ce567")[0]


def topaz(fin):
    serie = pilote.obtenir(pilote.url_coingecko("topaz"), "CoinGecko topaz", a := [], gecko=True)
    cours, caps = pilote.serie(serie["prices"], 1000), pilote.serie(serie["market_caps"], 1000)
    cg = {str(j): caps[j] / p for j, p in cours.items() if p > 0 and caps.get(j, 0) > 0}
    cours = {str(j): v for j, v in cours.items()}
    semaines = range(PREMIERE_SEMAINE, minuit(fin) + 1, SEMAINE)
    with ThreadPoolExecutor(12) as groupe:
        contrats = list(groupe.map(contrats_de_recompense, range(uint(BNB, VOTER, "0x1f7b6d32")[0])))
        lus = {nom: list(groupe.map(lambda c: recompenses(c[nom], semaines), contrats)) for nom in ("frais", "incitations")}
        tokens = sorted({t for l in lus.values() for r in l for t in r})
        noms = dict(zip(tokens, groupe.map(nom_et_decimales, tokens)))
    bougies = {s: prix.bougies(s) for s in set(PRIX_BNB.values()) - {1}}

    def valeur(token, montant, semaine):
        nom, decimales = noms[token]
        jour = jour_utc(semaine + 3 * 86400)
        source = PRIX_BNB.get(nom)
        cote = (cours.get(jour) or cours[min(cours)]) if token == TOPAZ else 1 if source == 1 else prix.prix_du_jour(bougies[source], jour) if source else None
        return None if cote is None else montant / 10 ** decimales * cote

    par_semaine = {k: Counter() for k in ("frais", "estime", "incitations")}
    en_topaz = 0
    for nom, l in lus.items():
        for r in l:
            for s in semaines:
                valeurs = {t: valeur(t, m[s], s) for t, m in r.items() if s in m}
                connus = [v for v in valeurs.values() if v is not None]
                par_semaine[nom][jour_utc(s)] += sum(connus)
                en_topaz += (valeurs.get(TOPAZ) or 0) if nom == "incitations" else 0
                if nom == "frais" and connus and len(connus) < len(valeurs):
                    par_semaine["estime"][jour_utc(s)] += max(connus)

    rebases = {s: uint(BNB, REBASE, "0x899519be" + mot(s - SEMAINE))[0] / UNITE for s in range(PREMIERE_CREATION, minuit(date.today()) + 1, SEMAINE)}
    rebases = {s: v for s, v in rebases.items() if s <= uint(BNB, MINTER, "0x0a441f7b")[0]}
    cree = creations(rebases)
    offre = uint(BNB, TOPAZ, lot3.TOTAL_SUPPLY)[0] / UNITE
    dernier, memoire = uint(BNB, VETOPAZ, "0x900cf0cf")[0], {}
    equipe = adresse(uint(BNB, MINTER, "0x85f2aef2")[0])
    blocages = []
    for i in (1, 2):
        points = [uint(BNB, VETOPAZ, "0x44acb42a" + mot(i) + mot(k)) for k in range(1, uint(BNB, VETOPAZ, "0xe58f5947" + mot(i))[0] + 1)]
        if adresse(uint(BNB, VETOPAZ, "0x6352211e" + mot(i))[0]) == equipe:
            blocages.append([(p[2], p[4] / UNITE) for p in points])

    def bloques(t):
        """Tokens bloqués à un instant : blocages permanents, plus les votes des blocages à durée limitée (moins que leurs tokens)."""
        p = point_avant(VETOPAZ, dernier, t, memoire)
        return p[4] / UNITE + (p[0] - p[1] * (t - p[2])) / UNITE

    def creee(t):
        return OFFRE_DE_DEPART + sum(v for s, v in cree.items() if s + 3600 <= t)

    sauts = []
    for e in pilote.lire(pilote.RESULTATS)["projets"].get("topaz", {"coingecko": {"evenements": []}})["coingecko"]["evenements"]:
        t = minuit(date.fromisoformat(e["date"]))
        sauts.append({"date": e["date"], "coingecko": round(e["apres"] - e["avant"]),
                      "lu": round(creee(t) - bloques(t) - creee(t - 86400) + bloques(t - 86400))})
    lignes = []
    for j in [LANCEMENT, date(2026, 6, 19), *(date(2026, 6, 25) + timedelta(7 * k) for k in range(25)), fin]:
        t = minuit(j)
        total, pris = creee(t), bloques(t)
        projet = sum(max([x for x in b if x[0] <= t], default=(0, 0))[1] for b in blocages)
        lignes.append({"date": str(j), "offre": round(total), "bloques": round(pris), "circulation": round(total - pris),
                       "coingecko": round(cg[str(j)]) if str(j) in cg else None, "part_du_projet": round(projet / pris, 4)})
    gerees = [i for i in (3083, 3087) if uint(BNB, VETOPAZ, "0x7c728000" + mot(i))[0] == 2]
    reserve = {adresse(uint(BNB, VETOPAZ, "0xa738da82" + mot(i))[0]) for i in gerees}
    total_frais = {k: round(sum(v.values())) for k, v in par_semaine.items()}
    parts = {x["date"]: x["part_du_projet"] for x in lignes}
    poids = {s: v + par_semaine["estime"][s] for s, v in par_semaine["frais"].items() if v}
    part = sum(v * parts[max(d for d in parts if d <= s or d == min(parts))] for s, v in poids.items()) / sum(poids.values())
    detail = lot9.libelles("topaz", "dailyHoldersRevenue", fin)
    return {"contrats": {"token": TOPAZ, "veTOPAZ": VETOPAZ, "voter": VOTER, "minter": MINTER, "equipe": equipe}, "pools": len(contrats),
            "verse_usd": total_frais, "incitations_en_TOPAZ_usd": round(en_topaz), "frais_par_semaine": {s: round(v) for s, v in sorted(par_semaine["frais"].items())},
            "defillama_par_mois": {l: lot9.par_mois(detail, lambda x: x == l) for l in sorted({x for v in detail.values() for x in v})},
            "offre_aujourdhui": {"date": str(date.today()), "calculee": round(OFFRE_DE_DEPART + sum(cree.values())), "lue": round(offre),
                                 "dans_veTOPAZ": round(uint(BNB, TOPAZ, lot3.BALANCE_OF + mot(VETOPAZ))[0] / UNITE), "coingecko": round(cg[max(cg)])},
            "premier_blocage": datetime.fromtimestamp(point_avant(VETOPAZ, 1, 0, memoire)[2], timezone.utc).isoformat(), "circulation": lignes, "sauts_coingecko": sauts, "part_du_projet": round(part, 4),
            "tokens_bloques_comptes_en_circulation": {"date": str(date.today()), "topaz": round(sum(uint(BNB, TOPAZ, lot3.BALANCE_OF + mot(a))[0] for a in reserve) / UNITE), "contrats": sorted(reserve)}}


# --- Livepeer

def offre_lpt(cg):
    lignes = []
    dernier_l1, dernier = (int(lot3.appel(r, "eth_blockNumber", []), 16) for r in (ETHEREUM, ARBITRUM))
    for j in DATES_LPT:
        bloc = lot3.premier_bloc(ETHEREUM, minuit(date.fromisoformat(j)), dernier_l1)
        numero = livepeer.ROUND + (bloc - livepeer.BLOC) // livepeer.LONGUEUR
        debut = lot3.horodatage(ETHEREUM, livepeer.BLOC + (numero - livepeer.ROUND) * livepeer.LONGUEUR)
        depart, trouve = lot3.premier_bloc(ARBITRUM, debut, dernier) - 400, []
        while not trouve and depart < dernier:
            demande = lambda b: lot3.appel(ARBITRUM, "eth_getLogs", [{"address": MINTER_LPT, "topics": [TAUX_DU_ROUND], "fromBlock": hex(b), "toBlock": hex(b + 99)}], essais=30)
            with ThreadPoolExecutor(10) as groupe:
                trouve = [e for l in groupe.map(demande, range(depart, depart + 3000, 100)) for e in l]
            depart += 3000
        crees, taux = livepeer.mots(trouve[0]["data"])
        lignes.append({"date": j, "round": numero, "tx": trouve[0]["transactionHash"], "offre": round(crees / taux * 1e9 / UNITE), "coingecko": round(cg[j])})
    return lignes


def main(demandes):
    fin = date.fromisoformat(pilote.lire(pilote.RESULTATS)["date_fin"])
    demandes = demandes or ["rocket-pool", "beefy", "topaz", "livepeer"]
    objet = pilote.lire(FICHIER) if FICHIER.exists() else {}
    objet |= {"a_propos": "Preuves du lot 10. Méthode : en-tête de recherche/lectures_lot10.py. Contrôle : recherche/test_lectures_lot10.py.",
              "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin), **CONSTATS}
    eth = prix.bougies("ETH")
    if "rocket-pool" in demandes:
        objet["rocket-pool"] = rocket_pool(fin, eth)
    if "beefy" in demandes:
        objet["beefy"] = beefy(fin, eth)
    if "topaz" in demandes:
        objet["topaz"] = topaz(fin)
    if "livepeer" in demandes:
        serie = pilote.obtenir(pilote.url_coingecko("livepeer"), "CoinGecko livepeer", [], gecko=True)
        cours, caps = pilote.serie(serie["prices"], 1000), pilote.serie(serie["market_caps"], 1000)
        cg = {str(j): caps[j] / p for j, p in cours.items() if p > 0 and caps.get(j, 0) > 0}
        cg |= {j: v["market_cap"] / v["prix"] for j, v in pilote.lire_points()["livepeer"]["jours"].items() if j not in cg}
        stakes = uint(ARBITRUM, livepeer.BONDING, "0x5c50c356")[0] / UNITE  # getTotalBonded()
        objet["livepeer"] = {"stakes": {"date": str(date.today()), "lpt": round(stakes)}, "offre": offre_lpt(cg)}
    FICHIER.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for k in demandes:
        print(k, json.dumps(objet[k], ensure_ascii=False)[:700], "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
