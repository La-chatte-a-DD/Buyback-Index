"""Preuves on-chain du lot 8 : ce que Yearn et Origin versent vraiment à leurs détenteurs.

Yearn (YFI), sur Ethereum :
- RewardDistributor : yvUSDC prévus pour chaque période de 14 jours (epoch_rewards), versés aux détenteurs qui
  stakent (stYFI, stYFIx), aux anciens blocages veYFI migrés et aux « liquid lockers ». Valeur en dollars : prix de
  la part du coffre yvUSDC (pricePerShare) au début de chaque période, 1 USDC = 1 $ ;
- TeamAccountant : revenus et coûts déclarés par les équipes, par période budgétaire de 84 jours ;
- RevenueRecipient : partage des revenus (stYFI, trésorerie, remboursement de yETH).
  Les revenus d'une période budgétaire sont versés pendant la suivante (6 périodes de 14 jours) : c'est ce que
  vérifie part_versee(). Comparaison avec le Revenue de DefiLlama sur les mêmes jours.

Origin (OGN), sur Ethereum : le contrat de staking xOGN tient un compteur de récompenses par part
(accRewardPerShare, à 12 décimales). OGN versés entre deux relevés = hausse du compteur × nombre de parts (moyenne
des deux relevés). Un relevé tous les 7 jours : 0,2 % d'écart avec un relevé chaque jour. Valeur en dollars : prix
moyen de CoinGecko entre les deux relevés.

Une grande part de ces versements revient au projet : COFFRES_LIES. Leur part des xOGN, lue tous les 28 jours, est
appliquée aux versements de la période (moyenne des deux lectures).

Les autres preuves (Origin en octobre 2026, Chainflip, Metaplex, Nexus Mutual) sont des lectures ponctuelles, recopiées dans
CONSTATS. Contrôle : recherche/test_lectures_lot8.py.

Usage : python recherche/lectures_lot8.py   (écrit lectures_lot8.json ; environ 5 minutes)
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

FICHIER = pilote.ICI / "lectures_lot8.json"
RPC, HEURES = lot3.ETHEREUM, "https://ethereum-rpc.publicnode.com"  # le second ne sert qu'à dater les blocs
YVUSDC = "0xBe53A109B494E5c9f97b9Cd39Fe969BE68BF6204"
DISTRIBUTEUR = "0xd31911a33a5577Be233Dc096F6F5a7e496fF5934"
COMPTABLE = "0x1c221980AAb2E52Ccc02180E0c171Ca5E5ffDFD6"
RECEVEUR = "0x5B5AB518F532Ce260A5d2795E1eEc544FC159587"
XOGN = "0x63898b3b6Ef3d39332082178656E9862bee45C57"
# Sélecteurs : epoch_rewards(uint256), pricePerShare(), global_revenues(uint256), global_costs(uint256),
# token_split(uint256), accRewardPerShare()
EPOCH_REWARDS, PRIX_PART, REVENUS, COUTS, PARTAGE, COMPTEUR = (
    "0x875397dd", "0x99530b06", "0xf915293a", "0xb21dc5e5", "0x9d48dc71", "0x939d6237")
DEBUT_EPOCHS, DEBUT_BUDGETS = date(2026, 2, 5), date(2025, 11, 13)  # genesis() de DISTRIBUTEUR et de RECEVEUR
NOMBRE_EPOCHS, NOMBRE_BUDGETS = 24, 5
PAS = 7  # jours entre deux relevés d'Origin
# Coffre d'administration d'Origin (5 signatures sur 8, adresse publiée), puis coffres Safe qui stakent des OGN et ont au
# moins deux signataires en commun avec lui (getOwners() lu le 30/12/2026, parmi les 14 plus gros stakers).
COFFRES_LIES = {
    "0xbe2ab3d3d8f6a32b96414ebbd865dbd276d3d899": 8, "0xa2cc2eae69cbf04a3d5660bc3e689b035324fc3f": 2,
    "0x8ac3b96d118288427055ae7f62e407fc7c482f57": 2, "0x5c8228e709d7f91209de898f6a7b8c6035a7b78f": 2,
    "0x6e75645eedcccaa0f472323afce8f82b875c8cb9": 2, "0x69497a2a170c138876f05df01bffdd5c4b651cf2": 2,
    "0x684b38997afbbbc055e0beb6d536686ebd171bdb": 2, "0x49afbb19ebad01274707a7226a34d5297b6daf75": 3,
    "0x9870121cdf8c60eac263ac10fe26c9213d5500b7": 2, "0x0791b91ecb61b6f2a95b206dfd5b0dad88bba7aa": 2,
}
PAS_PARTS = 4  # leur part des xOGN est lue tous les 4 relevés (28 jours)
PRIX_AVANT = {"2025-12-15": 0.03311410718011653, "2025-12-18": 0.030076574639004774,
              "2025-12-22": 0.0311405899517641, "2025-12-26": 0.02895852790452264}  # OGN, circulation_points.json

CONSTATS = {
    "origin-protocol": {
        # Portefeuilles exclus du décompte officiel (api.originprotocol.com/circulating-ogn, repris par CoinGecko) :
        # déduit de la concordance entre leurs sorties et la hausse de la circulation, Origin ne publie pas la liste.
        # date = jour de la transaction (UTC) ; jour_coingecko = premier relevé de CoinGecko (0 h UTC) qui la compte,
        # déduit des montants : son relevé peut avoir plusieurs minutes de retard sur la chaîne.
        "octobre_2026": {
            "circulation_coingecko": {"2026-10-08": 693148651, "2026-10-09": 730533328, "2026-10-10": 750478541,
                                      "2026-10-11": 756938684},
            "sorties": [
                {"date": "2026-10-08", "jour_coingecko": "2026-10-09", "de": "0x6e75645eedcccaa0f472323afce8f82b875c8cb9", "ogn": 15000000, "tx": "0x52e668903f86827a042ecffc1535c31c63ba4009240491a667172b968fb48347"},
                {"date": "2026-10-08", "jour_coingecko": "2026-10-09", "de": "0x5c8228e709d7f91209de898f6a7b8c6035a7b78f", "ogn": 15000000, "tx": "0x0cd3385b8f33f87a5e59291f84ff18a32fe272810a164bc3ee89d2b9122c019b"},
                {"date": "2026-10-08", "jour_coingecko": "2026-10-09", "de": "0x8ac3b96d118288427055ae7f62e407fc7c482f57", "ogn": 5000000, "tx": "0x42d6b3fd4d3a4dffa22f3d8fc9c0043517cb13ccb270d5f77208ad367fac0fb2"},
                {"date": "2026-10-08", "jour_coingecko": "2026-10-10", "de": "0x8ac3b96d118288427055ae7f62e407fc7c482f57", "ogn": 10000000, "tx": "0x94902e8816bea180d9d67f3bceeb5db4f3eb9b5a32471f3a4f48c3da4f4690d0"},
                {"date": "2026-10-08", "jour_coingecko": "2026-10-10", "de": "0x8ac3b96d118288427055ae7f62e407fc7c482f57", "ogn": 5000000, "tx": "0x774c2d208f1c8e2650c58678c1554e4831b01dd968cabd2fdfc4eef9ff6a372c"},
                {"date": "2026-10-09", "jour_coingecko": "2026-10-10", "de": "0xa2cc2eae69cbf04a3d5660bc3e689b035324fc3f", "ogn": 5000000, "tx": "0xcb79235f08539c60374e21fb493a0483e0b0bdfbc559c88ae28f30960e5943a6"},
                {"date": "2026-10-10", "jour_coingecko": "2026-10-11", "de": "0x6e75645eedcccaa0f472323afce8f82b875c8cb9", "ogn": 5000000, "tx": "0x7006ec9e9fcf94ce7cb0d5b4a168137d7350b72e17461c57676aa94d016de159"},
                {"date": "2026-10-10", "jour_coingecko": "2026-10-11", "de": "0x6e75645eedcccaa0f472323afce8f82b875c8cb9", "ogn": 1525083, "tx": "0xc9c7347941801de69051090c36666ae0da7ac145913e4289a515d81b3b310f21"},
            ],
            # 5 + 4 + 6 + 5 + 5 M via 0x38ea037a… puis 0x78b5e3b3…, vers 0x28c6c062… (Binance)
            "vers_binance_ogn": 25000000,
        },
        # Destinataire des frais : coffre de rachat 0xBB077E71… (Safe, 1 signature sur 3), puis FeeSplitter 0xbbE56118…
        # depuis le 08/10/2026 pour OETH et OUSD, le 18/11/2026 pour l'ARM stETH. Sa part « operations » vaut 0 ; le
        # contrat la limite à 50 % (MAX_OPERATIONS_BPS).
        "coffre_de_rachat": {"adresse": "0xBB077E716A5f1F1B63ed5244eBFf5214E50fec8c", "seuil": 1, "signataires": 3},
        "repartiteur": {"adresse": "0xbbE561181D831e2a0fAd54C2c27F159a20B60464", "depuis": "2026-10-08", "operationsBps": 0,
                        "maximum_operationsBps": 5000},
    },
    "metaplex": {
        "lu_le": "2026-12-29",
        "tresorerie_des_rachats": "E7Hzc1cQwx5BgJa8hJGVuDF2G2f2penLrhiKU6nU53gK",
        "mplx_detenus": 146790702,
        "compte_de_gouvernance": "F1V4b3V89yEpskjroHbU1pZTkEc9WawwEPbDTz1WFjY7",
        "programme": "AEauWRrpn9Cs6GXujzdp1YhMmv2288kBt3SdEcPYEerr",
        "conseil": {"jetons": 5, "seuil_pct": 60, "veto_pct": 60},
        "detenteurs": {"seuil_pct": 60, "poids_maximal_pct_offre": 10, "mplx_pour_proposer": 1000000000},
        "vote_secondes": 432000,
        "delai_execution_secondes": 0,
        "retour_mplx": {"2026-07-16": 640000},
        "sorties_mplx": {"2025-12-20": 1000000, "2026-02-20": 200000, "2026-03-13": 7812500, "2026-08-27": 100000},
    },
    # Offre totale de FLIP à 0 h UTC. 13 et 14/09 : hausse de 9 430 par jour, donc presque aucun burn. Du 21/11 au 15/12 :
    # offre figée, les frais du 21/11 ne sont pas encore brûlés sur Ethereum à la fin de la période.
    "chainflip": {"offre_flip": {"2026-09-13": 88885167, "2026-09-14": 88894597, "2026-09-15": 88904031,
                                 "2026-11-21": 86082190, "2026-12-15": 86082190}},
    "nexus-mutual": {"nxm_existants": {"2025-12-15": 1904813, "2026-12-15": 1497367}},
}


def mot(n):
    return format(n, "064x")


def blocs_des(jours, dernier):
    """Premier bloc de chaque jour (0 h UTC). Un bloc Ethereum dure 12 secondes, un peu plus en moyenne quand un
    créneau est vide : le bloc cherché est donc après l'estimation, à moins de 2 % près."""
    heure = lot3.horodatage(HEURES, dernier)

    def un(jour):
        voulu = int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())
        bas = dernier - (heure - voulu) // 12
        haut = min(dernier, bas + (dernier - bas) // 50 + 10)
        if lot3.horodatage(HEURES, bas - 1) >= voulu or lot3.horodatage(HEURES, haut) < voulu:
            raise ValueError(f"{jour} : bloc hors de l'intervalle estimé")
        while bas < haut:
            milieu = (bas + haut) // 2
            if lot3.horodatage(HEURES, milieu) < voulu:
                bas = milieu + 1
            else:
                haut = milieu
        return bas

    with ThreadPoolExecutor(3) as groupe:
        return dict(zip(jours, groupe.map(un, jours)))


def part_versee(epochs, budgets):
    """Pour chaque période budgétaire close : dollars versés pendant les 6 périodes suivantes ÷ revenus déclarés."""
    return [round(sum(e["usd"] for e in epochs[6 * i:6 * i + 6]) / b["revenus_usd"], 3)
            for i, b in enumerate(budgets) if b["revenus_usd"] and len(epochs) >= 6 * i + 6]


def revenus_defillama(slug):
    """{jour: Revenue en dollars} d'après DefiLlama."""
    points = pilote.obtenir(f"https://api.llama.fi/summary/fees/{slug}?dataType=dailyRevenue", f"DefiLlama {slug}", a := [])
    if not points:
        raise ValueError(f"DefiLlama : {a}")
    return {str(datetime.fromtimestamp(t, timezone.utc).date()): v for t, v in points["totalDataChart"]}


def yearn(dernier):
    epochs, debuts = [], [DEBUT_EPOCHS + timedelta(14 * n) for n in range(NOMBRE_EPOCHS)]
    blocs = blocs_des(debuts, dernier)
    for n, jour in enumerate(debuts):
        prevu = lot3.nombre(RPC, DISTRIBUTEUR, EPOCH_REWARDS + mot(n), dernier) / 1e6
        prix = lot3.nombre(RPC, YVUSDC, PRIX_PART, blocs[jour]) / 1e6
        epochs.append({"debut": str(jour), "yvusdc": round(prevu, 2), "prix": prix, "usd": round(prevu * prix, 2)})
    llama = revenus_defillama("yearn")
    budgets = []
    for n in range(NOMBRE_BUDGETS):
        du = DEBUT_BUDGETS + timedelta(84 * n)
        jours = [str(du + timedelta(i)) for i in range(84)]
        budgets.append({"du": jours[0], "au": jours[-1],
                        "revenus_usd": round(lot3.nombre(RPC, COMPTABLE, REVENUS + mot(n), dernier) / 1e18),
                        "couts_usd": round(lot3.nombre(RPC, COMPTABLE, COUTS + mot(n), dernier) / 1e18),
                        "revenus_defillama_usd": round(sum(llama.get(j, 0) for j in jours))})
    return {"distributeur": DISTRIBUTEUR, "comptable": COMPTABLE, "receveur": RECEVEUR,
            "partage_pct": dict(zip(("stYFI", "tresorerie", "yETH"),
                                    (lot3.nombre(RPC, RECEVEUR, PARTAGE + mot(i), dernier) / 100 for i in range(3)))),
            "periodes_de_14_jours": epochs, "periodes_budgetaires": budgets, "part_versee": part_versee(epochs, budgets)}


def versements(releves, prix, revenus):
    """[{du, au, ogn, usd, revenus_defillama_usd}] entre deux relevés successifs {date, compteur, parts}."""
    lignes = []
    for a, b in zip(releves, releves[1:]):
        du, au = date.fromisoformat(a["date"]), date.fromisoformat(b["date"])
        ogn = (int(b["compteur"]) - int(a["compteur"])) * (int(a["parts"]) + int(b["parts"])) / 2 / 1e30
        jours = [str(du + timedelta(i)) for i in range((au - du).days)]
        cotes = [prix[j] for j in jours if j in prix]
        if ogn < 0 or not cotes:
            raise ValueError(f"{du} : relevé incohérent ou prix manquant")
        lignes.append({"du": a["date"], "au": str(au - timedelta(1)), "ogn": round(ogn),
                       "usd": round(ogn * sum(cotes) / len(cotes)),
                       "revenus_defillama_usd": round(sum(revenus.get(j, 0) for j in jours))})
    return lignes


def recu(lignes, dates, parts):
    """(OGN, dollars) des versements qui reviennent à une part des xOGN, lue aux dates données (moyenne de deux lectures)."""
    ogn = usd = 0.0
    for du, au, a, b in zip(dates, dates[1:], parts, parts[1:]):
        periode = [x for x in lignes if du <= x["du"] < au]
        ogn += sum(x["ogn"] for x in periode) * (a + b) / 2
        usd += sum(x["usd"] for x in periode) * (a + b) / 2
    return round(ogn), round(usd)


def coffres_lies(releves, lignes):
    choix = releves[:-1:PAS_PARTS] + releves[-1:]
    dates, detail = [x["date"] for x in choix], []
    for adresse, communs in COFFRES_LIES.items():
        parts = []
        for x in choix:
            solde = lot3.nombre(RPC, XOGN, lot3.BALANCE_OF + adresse[2:].rjust(64, "0"), x["bloc"])
            parts.append(round(solde / int(x["parts"]), 6))
            time.sleep(0.2)  # limite de débit du nœud
        ogn, usd = recu(lignes, dates, parts)
        detail.append({"adresse": adresse, "signataires_communs": communs, "parts": parts, "ogn": ogn, "usd": usd})
    return {"dates": dates, "coffres": detail, "ogn_365j": sum(x["ogn"] for x in detail), "usd_365j": sum(x["usd"] for x in detail)}


def origin(dernier, fin):
    jours = [fin + timedelta(1) - timedelta(365) + timedelta(i) for i in range(0, 365, PAS)] + [fin + timedelta(1)]
    releves, blocs = [], blocs_des(jours, dernier)
    for jour in jours:
        bloc = blocs[jour]
        releves.append({"date": str(jour), "bloc": bloc, "compteur": str(lot3.nombre(RPC, XOGN, COMPTEUR, bloc)),
                        "parts": str(lot3.nombre(RPC, XOGN, lot3.TOTAL_SUPPLY, bloc))})
    donnees = pilote.obtenir(pilote.url_coingecko("origin-protocol"), "CoinGecko OGN", a := [], gecko=True)
    if not donnees:
        raise ValueError(f"CoinGecko : {a}")
    prix = PRIX_AVANT | {str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in donnees["prices"]
                         if t % 86_400_000 == 0 and p}
    lignes = versements(releves, prix, revenus_defillama("origin-protocol"))
    return {"staking": XOGN, "ogn_365j": sum(x["ogn"] for x in lignes), "usd_365j": sum(x["usd"] for x in lignes),
            "versements": lignes, "releves": releves, "coffres_lies": coffres_lies(releves, lignes)}


def main():
    fin = date.fromisoformat(pilote.lire(pilote.RESULTATS)["date_fin"])
    dernier = int(lot3.appel(RPC, "eth_blockNumber", []), 16)
    objet = {"a_propos": "Preuves du lot 8. Méthode : en-tête de recherche/lectures_lot8.py. Contrôle : recherche/test_lectures_lot8.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin), "rpc": RPC,
             "yearn": yearn(dernier), "origin-protocol": origin(dernier, fin) | CONSTATS["origin-protocol"],
             **{k: v for k, v in CONSTATS.items() if k != "origin-protocol"}}
    FICHIER.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(objet["yearn"]["partage_pct"], objet["yearn"]["part_versee"],
          {k: objet["origin-protocol"][k] for k in ("ogn_365j", "usd_365j")},
          {k: objet["origin-protocol"]["coffres_lies"][k] for k in ("ogn_365j", "usd_365j")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
