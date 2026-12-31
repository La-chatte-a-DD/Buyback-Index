"""Mesures on-chain demandées par les règles de notation, version 3 (31/12/2026). Aucune note n'est changée par ce script.

1. rocket-pool (règle A2 : la paie d'un travail reste dans les revenus). DefiLlama ne compte comme revenus que la part des RPL
   stakés. Les opérateurs gardent pourtant une commission sur ce que rapporte l'ETH des détenteurs de rETH. Mesure, mois par mois :
   - ce que gagnent les détenteurs de rETH = rETH existants × hausse du taux de change du rETH (lus sur Ethereum) ;
   - ETH des détenteurs de rETH confiés à chaque opérateur, et commission de chaque opérateur (4 177 opérateurs) ;
   - l'ETH rapporte autant partout, donc : rendement brut = gain des rETH ÷ (anciens validateurs × (1 − leur commission) + nouveaux
     validateurs × (1 − 5 % − 9 %)). La commission des opérateurs est la part de ce rendement brut qui leur revient ; 9 % des
     nouveaux validateurs va aux RPL stakés (la seule part que DefiLlama compte).
   Exemple : 100 ETH confiés rapportent 3 ETH ; avec 12 % de commission, 0,36 ETH à l'opérateur et 2,64 aux rETH.
   Limite : l'ETH confié aux nouveaux validateurs comprend celui qui attend encore d'être activé et ne rapporte rien (près de la
   moitié d'avril à octobre 2026). La part des RPL ainsi calculée est donc trop haute (184 ETH, contre 64 vraiment versés) et la
   commission un peu trop basse. Fourchette d'après la relecture : 950 à 1 310 ETH. À préciser avec getUserCapital de chaque megapool.
2. thorchain (règle A2 bis). Les frais versés aux nœuds sont partagés d'après les RUNE bloqués. La commission de l'opérateur, prise
   sur la part des RUNE des autres, est la paie d'un travail ; le reste est versé au prorata des RUNE bloqués, ceux de l'opérateur
   compris, comme pour dYdX et Livepeer. Lecture des nœuds actifs du jour : pas d'historique.
3. nest (règles B3 et C1). NEST bloqués par les poches que le projet publie : part des votes chaque mois, pondérée par les frais ;
   NEST aux mains des détenteurs, bloqués compris, au début et à la fin.
4. blackhole (règle du facteur de dilution). BLACK créés chaque jeudi de la période, lus on-chain (transferts venant de l'adresse
   zéro). Ils sont tous créés vers le contrat qui les répartit ensuite : la part versée à l'équipe n'est pas encore lue.

Usage : python recherche/mesures_regles.py [rocket-pool] [thorchain] [nest] [blackhole]   (sans nom : tout, environ 20 minutes ;
        écrit mesures_regles.json en gardant les mesures non demandées)
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import circulation_blackhole as noir
import circulation_lot3 as lot3
import circulation_nest as nest_
import pilote_v3 as pilote

FICHIER = pilote.ICI / "mesures_regles.json"
ETH = lot3.ETHEREUM
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
STOCKAGE, RETH = "0x1d8f8f00cfa6758d7bE78336684788Fb0ee0Fa46", "0xae78736Cd615f374D3085123A210448E74Fc6393"
# empreintes de « contract.address<nom> » dans le registre de Rocket Pool, et premiers octets des fonctions lues
CLES = {"rocketNodeManager": "af00be55c9fb8f543c04e0aa0d70351b880c1bfafffd15b60065a4a50c85ec94", "rocketNodeStaking": "8fc06385de84508eaf7eb3d75b93167987c9629589fe0a868a2b4e0e90862dd8"}
ADRESSE, TAUX = "0x21f8a721", "0xe6aa216c"  # getAddress(bytes32), getExchangeRate()
NOMBRE, NOEUD, COMMISSION = "0x39bf397e", "0xba75d806", "0x414dd1d2"
ANCIENS_AVANT, ANCIENS, NOUVEAUX = "0xa493e6a2", "0x479c5047", "0xb770f86e"
NOUVEAU_OPERATEUR, NOUVEAU_RPL = 0.05, 0.09  # getCurrentNodeShare, getCurrentVoterShare de rocketNetworkRevenues, lus le 31/12/2026
NOEUDS_THOR = "https://gateway.liquify.com/chain/thorchain_api/thorchain/nodes"
VENEST = nest_.VENEST
POCHES_BLOQUEES = ("fonds_ecosysteme", "hype_engine", "equipe", "fonds_assistance")
COFFRE_HYPE = "0x96f7b8ba7580d3e510b0fb3f0e135a743d8eb17a"  # « HYPE Engine Vault » : un verrou qui y est déposé garde son propriétaire, balanceOf(numéro) donne ses NEST
SOLDE_VERROU = "0x9cc7f708"  # balanceOf(uint256)
JETON, ETAT_JETON = "0x2f745c59", "0x7c50c498"  # tokenOfOwnerByIndex, getNftState


def mot(v):
    return (v[2:].lower() if isinstance(v, str) else format(v, "x")).rjust(64, "0")


def coder(appels):
    """Données d'un appel groupé (Multicall3.aggregate3, échecs permis) : appels = [(adresse, données)]."""
    tetes, corps, place = "", "", 32 * len(appels)
    for adresse, donnees in appels:
        brut = donnees[2:]
        n = len(brut) // 2
        element = mot(adresse) + mot(1) + mot(96) + mot(n) + brut.ljust((n + 31) // 32 * 64, "0")
        tetes, corps, place = tetes + mot(place), corps + element, place + len(element) // 2
    return "0x82ad56cb" + mot(32) + mot(len(appels)) + tetes + corps


def decoder(reponse):
    """[entier ou None] : premier mot de chaque réponse d'un appel groupé, None si l'appel a échoué ou n'a rien renvoyé."""
    r = bytes.fromhex(reponse[2:])
    entier = lambda p: int.from_bytes(r[p:p + 32], "big")
    base = entier(0)
    valeurs = []
    for i in range(entier(base)):
        o = base + 32 + entier(base + 32 + 32 * i)
        p = o + entier(o + 32)
        valeurs.append(entier(p + 32) if entier(o) and entier(p) >= 32 else None)
    return valeurs


def grouper(appels, bloc, lot=300):
    valeurs = []
    for k in range(0, len(appels), lot):
        valeurs += decoder(lot3.appel(ETH, "eth_call", [{"to": MULTICALL, "data": coder(appels[k:k + lot])}, hex(bloc)]))
    return valeurs


def bornes(date_fin):
    """Début de la fenêtre, premier jour de chaque mois, lendemain de la fin (0 h UTC)."""
    fin = datetime.fromisoformat(date_fin).date() + timedelta(1)
    debut, jours = fin - timedelta(365), []
    jour = debut
    while jour < fin:
        jours.append(jour)
        jour = (jour.replace(day=1) + timedelta(32)).replace(day=1)
    return [str(j) for j in jours + [fin]]


def instant(jour):
    return int(datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp())


def commission_rocket(mois):
    """(ETH de commission des opérateurs, ETH pour les RPL des nouveaux validateurs) d'un mois. mois : gain des rETH, ETH confiés
    aux anciens validateurs, commission moyenne de ceux-ci, ETH confiés aux nouveaux."""
    anciens, c, nouveaux = mois["anciens_eth"], mois["commission_anciens"], mois["nouveaux_eth"]
    brut = mois["gain_reth_eth"] / (anciens * (1 - c) + nouveaux * (1 - NOUVEAU_OPERATEUR - NOUVEAU_RPL))
    return brut * (anciens * c + nouveaux * NOUVEAU_OPERATEUR), brut * nouveaux * NOUVEAU_RPL


def prix_du_mois(prix, du, au):
    jours = [v for j, v in prix.items() if du <= j < au]
    return sum(jours) / len(jours) if jours else prix[min(prix)]


def rocket_pool(date_fin):
    dernier = int(lot3.appel(ETH, "eth_blockNumber", []), 16)
    prix = pilote.obtenir(pilote.url_coingecko("ethereum"), "ethereum", a := [], gecko=True)
    if not prix:
        raise ValueError(f"CoinGecko : {a}")
    prix = {str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in prix["prices"] if t % 86_400_000 == 0}
    releves, noeuds = [], []
    for jour in reversed(bornes(date_fin)):
        bloc = lot3.premier_bloc(ETH, instant(jour), dernier)
        contrat = {n: "0x" + format(lot3.nombre(ETH, STOCKAGE, ADRESSE + c, bloc), "x").rjust(40, "0") for n, c in CLES.items()}
        gestion, mises = contrat["rocketNodeManager"], contrat["rocketNodeStaking"]
        if not noeuds:  # le jour le plus récent en premier : la liste ne fait que s'allonger
            n = lot3.nombre(ETH, gestion, NOMBRE, bloc)
            noeuds = ["0x" + format(v, "x").rjust(40, "0") for v in grouper([(gestion, NOEUD + mot(i)) for i in range(n)], bloc)]
        lire = lambda c, f: [(v or 0) / lot3.UNITE for v in grouper([(c, f + mot(a)) for a in noeuds], bloc)]
        anciens = lire(mises, ANCIENS)
        if not sum(anciens):  # avant la mise à jour Saturn 1, l'ancienne fonction
            anciens = lire(mises, ANCIENS_AVANT)
        nouveaux, commissions = lire(mises, NOUVEAUX), lire(gestion, COMMISSION)
        releves.append({"date": jour, "bloc": bloc, "operateurs": len(noeuds), "taux_reth": lot3.nombre(ETH, RETH, TAUX, bloc) / lot3.UNITE,
                        "reth": lot3.nombre(ETH, RETH, lot3.TOTAL_SUPPLY, bloc) / lot3.UNITE, "anciens_eth": sum(anciens), "nouveaux_eth": sum(nouveaux),
                        "commission_anciens": sum(x * y for x, y in zip(anciens, commissions)) / sum(anciens)})
        print(releves[-1], flush=True)
    releves.reverse()
    mois = []
    for x, y in zip(releves, releves[1:]):
        m = {"du": x["date"], "au": y["date"], "gain_reth_eth": (x["reth"] + y["reth"]) / 2 * (y["taux_reth"] - x["taux_reth"]),
             **{k: (x[k] + y[k]) / 2 for k in ("anciens_eth", "nouveaux_eth", "commission_anciens")}, "prix_eth": prix_du_mois(prix, x["date"], y["date"])}
        m["commission_operateurs_eth"], m["part_rpl_calculee_eth"] = commission_rocket(m)
        m["commission_operateurs_usd"] = m["commission_operateurs_eth"] * m["prix_eth"]
        mois.append(m)
    somme = lambda k: sum(m[k] for m in mois)
    return {"releves": releves, "mois": mois, "commission_operateurs_eth": somme("commission_operateurs_eth"),
            "commission_operateurs_usd": round(somme("commission_operateurs_usd"), 2), "part_rpl_calculee_eth": somme("part_rpl_calculee_eth")}


def partage_noeuds(noeuds):
    """Parts des RUNE bloqués chez les nœuds actifs : détenteurs (tout sauf la commission), commission, et pour information
    RUNE de l'opérateur lui-même (compris dans la part des détenteurs)."""
    total = autres = commission = 0
    for n in noeuds:
        taux = int(n["bond_providers"]["node_operator_fee"]) / 10_000
        for p in n["bond_providers"]["providers"] or []:
            v = int(p["bond"]) / 1e8
            total += v
            if p["bond_address"] != n["node_operator_address"]:
                autres += v
                commission += v * taux
    if not total:
        raise ValueError("aucun RUNE bloqué")
    return {"rune_bloques": total, "part_detenteurs": 1 - commission / total, "part_commission": commission / total,
            "dont_rune_des_operateurs": 1 - autres / total}


def thorchain(_):
    anomalies = []
    noeuds = [n for n in pilote.obtenir(NOEUDS_THOR, "nœuds THORChain", anomalies) or [] if n["status"] == "Active"]
    if not noeuds:
        raise ValueError(f"nœuds THORChain : {anomalies}")
    return {"lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": NOEUDS_THOR, "noeuds_actifs": len(noeuds), **partage_noeuds(noeuds)}


def lire_nest(jour, dernier):
    lecture = nest_.lire_jour(jour, dernier)
    bloc, bloques = lecture["bloc"], {}
    lire = lambda donnees: int(nest_.appel("eth_call", [{"to": VENEST, "data": donnees}, hex(bloc)])[2:66], 16)
    coffre = nest_.appel("eth_getCode", [COFFRE_HYPE, hex(bloc)]) != "0x"

    def depose(verrou):
        """NEST d'un verrou déposés dans le coffre (0 avant sa création)."""
        return int(nest_.appel("eth_call", [{"to": COFFRE_HYPE, "data": SOLDE_VERROU + mot(verrou)}, hex(bloc)])[2:66], 16) if coffre else 0

    for nom in POCHES_BLOQUEES:
        adresse = nest_.POCHES[nom]
        verrous = [lire(JETON + mot(adresse) + mot(i)) for i in range(lire(nest_.BALANCE_OF + mot(adresse)))]
        bloques[nom] = (sum(lire(ETAT_JETON + mot(v)) for v in verrous) + sum(depose(v) for v in verrous)) / nest_.UNITE
    total, ve = int(lecture["offre_totale"]) / nest_.UNITE, int(lecture["bloque_venest"]) / nest_.UNITE
    libres = sum(int(v) for v in lecture["poches"].values()) / nest_.UNITE
    return {"date": jour, "bloc": bloc, "offre_totale": total, "veNEST": ve, "veNEST_du_projet": bloques, "NEST_libres_du_projet": libres,
            "part_du_projet": sum(bloques.values()) / ve, "aux_detenteurs": total - libres - sum(bloques.values())}


def part_ponderee(releves, frais):
    """Part du projet pondérée par les frais de chaque jour : la part lue au dernier relevé d'avant ce jour."""
    dates = {r["date"]: r["part_du_projet"] for r in releves}
    return sum(v * dates[max(d for d in dates if d <= j)] for j, v in frais.items()) / sum(frais.values())


def nest(date_fin):
    dernier, jours = int(nest_.appel("eth_blockNumber", []), 16), bornes(date_fin)
    with ThreadPoolExecutor(4) as groupe:
        releves = list(groupe.map(lambda j: lire_nest(j, dernier), jours))
    d = pilote.obtenir("https://api.llama.fi/summary/fees/nest?dataType=dailyHoldersRevenue", "nest", a := [])
    frais = {str(j): v for j, v in pilote.serie(d.get("totalDataChart") or []).items() if jours[0] <= str(j) <= date_fin}
    if not frais:
        raise ValueError(f"nest : {a}")
    return {"releves": releves, "part_du_projet_ponderee": part_ponderee(releves, frais), "rpc": nest_.RPC}


def jeudis(date_fin):
    """Jeudis de la fenêtre : les BLACK de la semaine sont créés le jeudi, peu après 0 h UTC."""
    jours = bornes(date_fin)
    debut, fin = (datetime.fromisoformat(jours[i]).date() for i in (0, -1))
    premier = debut + timedelta((3 - debut.weekday()) % 7)
    return [str(premier + timedelta(7 * k)) for k in range((fin - premier).days // 7 + (1 if (fin - premier).days % 7 else 0))]


def bloc_proche(voulu, dernier, heure):
    """Bloc à moins de 15 minutes de l'heure voulue, en corrigeant l'estimation d'après la durée moyenne des blocs."""
    repere = dernier - 10_000_000
    duree, bloc = (heure(dernier) - heure(repere)) / 10_000_000, dernier
    for _ in range(20):
        ecart = voulu - heure(bloc)
        if abs(ecart) < 900:
            return bloc
        bloc = min(dernier, bloc + int(ecart / duree))
    raise ValueError(f"bloc introuvable pour {voulu}")


def resumer_creations(evenements):
    """{destinataire: BLACK créés}, d'après les transferts venant de l'adresse zéro, sans doublon."""
    vus = {(e["transactionHash"], e["logIndex"]): ("0x" + e["topics"][2][-40:], int(e["data"], 16) / lot3.UNITE) for e in evenements}
    totaux = {}
    for adresse, montant in vus.values():
        totaux[adresse] = totaux.get(adresse, 0) + montant
    return totaux


def blackhole(date_fin):
    dernier = int(noir.demander("eth_blockNumber", []), 16) - 20
    heure = lambda b: int(noir.demander("eth_getBlockByNumber", [hex(b), False])["timestamp"], 16)

    def lire(jour):
        depart, evenements = bloc_proche(instant(jour), dernier, heure) - 2_500, []
        for a in range(depart, depart + 100_000, 45_000):
            evenements += noir.demander("eth_getLogs", [{"address": noir.BLACK, "topics": [noir.TRANSFERT, noir.sujet(noir.ZERO)],
                                                         "fromBlock": hex(a), "toBlock": hex(a + 44_999)}])
        totaux = resumer_creations(evenements)
        if not totaux:
            raise ValueError(f"blackhole : aucune création lue le {jour}")
        return jour, totaux

    with ThreadPoolExecutor(8) as groupe:
        semaines = list(groupe.map(lire, jeudis(date_fin)))
    par_adresse = {}
    for _, totaux in semaines:
        for adresse, v in totaux.items():
            par_adresse[adresse] = par_adresse.get(adresse, 0) + v
    return {"rpc": noir.RPC, "semaines": [{"date": j, "crees": sum(t.values())} for j, t in semaines], "crees": sum(par_adresse.values()),
            "destinataires": dict(sorted(par_adresse.items(), key=lambda x: -x[1])[:5])}


MESURES = {"rocket-pool": rocket_pool, "thorchain": thorchain, "nest": nest, "blackhole": blackhole}


def main(arguments):
    demandes = arguments or list(MESURES)
    if set(demandes) - set(MESURES):
        raise ValueError(f"mesures inconnues : {sorted(set(demandes) - set(MESURES))}")
    date_fin = pilote.lire(pilote.RESULTATS)["date_fin"]
    objet = pilote.lire(FICHIER) if FICHIER.exists() else {}
    if objet.get("date_fin") != date_fin:
        objet = {"a_propos": "Mesures des règles de notation, version 3. Méthode : en-tête de recherche/mesures_regles.py.", "date_fin": date_fin, "mesures": {}}
    for nom in demandes:
        objet["mesures"][nom] = {"calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), **MESURES[nom](date_fin)}
        FICHIER.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(nom, {k: v for k, v in objet["mesures"][nom].items() if not isinstance(v, (list, dict))}, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
