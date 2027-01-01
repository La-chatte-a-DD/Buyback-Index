"""Montants sur 30 jours mesurés à part, pour les projets que build.py ne peut pas lire lui-même (01/01/2027).

Règle, la même pour tous : quand notre lecture s'écarte de plus de 10 % du montant de DefiLlama, elle le remplace. build.py lit
lui-même THORSwap, Origin, Yearn, Beefy, SUN et Livepeer une fois par jour (LECTURES_DU_JOUR). Restent ici, à refaire chaque mois :
- ApeX (Arbitrum) : APEX envoyés chaque semaine à l'adresse des rachats, au prix du jour de l'envoi. Les nœuds gratuits d'Arbitrum
  n'ont pas l'historique : envois relevés sur arbitrum.blockscout.com (DEPOTS_APEX). Contrôle : les quatre envois d'août 2026 font
  200 000 APEX, exactement le rachat annoncé par le projet pour ce mois ;
- Quickswap (Polygon) : QUICK envoyés par les portefeuilles des frais vers l'adresse de burn, la trésorerie et un autre portefeuille,
  au prix du jour. Soldes lus chaque jour : les portefeuilles des frais envoient par 20 000 QUICK ; un jour qui contient un gros
  mouvement d'une autre origine (HORS_RACHATS) ne compte que l'envoi habituel quand il est connu, sinon 0 ;
- Maple : rachats publiés par le projet, mois par mois (https://maple.finance/transparency/syrup). r30 = dernier mois publié.
  Le projet ne publie pas de montant par semaine : r7 = 7/30 de r30, pour ne pas annoncer un ralentissement qu'on ne mesure pas.
Contrôle d'o1.exchange (Robinhood Chain) : hausse du O par wstO × wstO en circulation × prix du jour, face au montant de DefiLlama.

Usage : python recherche/montants_30_jours.py   (écrit recherche/montants_mesures.json ; environ cinq minutes ; mettre d'abord à
        jour DEPOTS_APEX, HORS_RACHATS et MAPLE). Contrôle : recherche/test_montants_30_jours.py.
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
import build  # noqa: E402

FICHIER = ICI / "montants_mesures.json"
VALIDITE = 40  # jours avant que le robot demande de refaire la mesure
DEPOTS_APEX = {"2026-08-05": 35000, "2026-08-12": 30000, "2026-08-19": 45000, "2026-08-26": 90000, "2026-11-04": 18000, "2026-11-11": 21000,
               "2026-11-18": 45000, "2026-11-25": 30000, "2026-12-02": 45000, "2026-12-09": 80000, "2026-12-16": 30000, "2026-12-23": 30000, "2026-12-30": 31000}
MAPLE = {"2026-10": {"usd": 146535.00, "syrup": 1083393.62}, "2026-11": {"usd": 132832.00, "syrup": 1839413.00}}
POLYGON, QUICK = "https://polygon.drpc.org", "0xb5c064f955d8e7f38fe0460c556a72987494ee17"
RECOIVENT = {"burn": "0x000000000000000000000000000000000000dead", "tresorerie": "0x861d45bf90fcd16646459487af406ffd9f2af15c",
             "autre": "0x96e363c9411a8e2aee6711ab74e468f39bbd386f"}
# {jour: {destination: QUICK venus des portefeuilles des frais}} : anciens QUICK jamais convertis, envois d'un autre contrat…
HORS_RACHATS = {"2026-11-07": {"burn": 0}, "2026-11-12": {"burn": 0, "tresorerie": 0}, "2026-12-08": {"burn": 100000}, "2026-12-10": {"autre": 0}}
ROBINHOOD, COFFRE_O1 = "https://robinhood.drpc.org", "0xe92bd1c05e4e308792003c8205127a6fa662b4d4"


def blocs(url, ages, recul):
    """{âge en jours: bloc} d'après la durée moyenne d'un bloc entre maintenant et « recul » blocs plus tôt."""
    dernier = int(build.rpc(url, "eth_blockNumber", [], essais=12), 16) - 20
    heure = lambda b: int(build.rpc(url, "eth_getBlockByNumber", [hex(b), False], essais=12)["timestamp"], 16)
    duree = (heure(dernier) - heure(dernier - recul)) / recul
    return {a: dernier - round(a * 86_400 / duree) for a in ages}


def sommes(lignes, aujourdhui):
    """{r30, r7, rp} de [(jour, dollars)]."""
    return {cle: round(sum(v for j, v in lignes if bas <= (aujourdhui - date.fromisoformat(j)).days < haut), 2) for cle, bas, haut in build.FENETRES}


def apex(aujourdhui):
    prix = build.prix_par_jour("apex-token-2")
    lignes = [(j, v * build.prix_a(prix, date.fromisoformat(j))) for j, v in DEPOTS_APEX.items() if (aujourdhui - date.fromisoformat(j)).days < 60]
    return {**sommes(lignes, aujourdhui), "depots_apex": DEPOTS_APEX}


def quickswap(aujourdhui):
    prix, reperes = build.prix_par_jour("quickswap"), blocs(POLYGON, range(60, -1, -1), 3_000_000)
    solde = lambda a, b: build.uints(POLYGON, QUICK, "0x70a08231" + a[2:].zfill(64), b)[0] / 1e18
    lus, jours, lignes = {a: {n: solde(x, b) for n, x in RECOIVENT.items()} for a, b in reperes.items()}, {}, []
    for a in range(60, 0, -1):
        # le jour se termine à l'heure de la lecture, a − 1 jours avant maintenant
        j = str(aujourdhui - timedelta(days=a - 1))
        recus = {n: round(lus[a - 1][n] - lus[a][n]) for n in RECOIVENT}
        retenus = {n: HORS_RACHATS.get(j, {}).get(n, max(0, v)) for n, v in recus.items()}
        jours[j] = {"recus": recus, "retenus": retenus}
        lignes.append((j, sum(retenus.values()) * build.prix_a(prix, date.fromisoformat(j))))
    return {**sommes(lignes, aujourdhui), "quick_par_jour": jours}


def maple():
    avant, dernier = sorted(MAPLE)[-2:]
    r30 = MAPLE[dernier]["usd"]
    return {"r30": r30, "r7": round(r30 * 7 / 30, 2), "rp": MAPLE[avant]["usd"], "mois_publies": MAPLE, "dernier_mois": dernier}


def o1(_):
    """Par pas de 6 heures, au prix horaire moyen : le cours du O a perdu plus de 80 % du 17 au 24/12/2026, un prix par jour ne suffit pas."""
    url = "https://api.coingecko.com/api/v3/coins/o1-exchange/market_chart?vs_currency=usd&days=35"  # 90 jours au plus : un prix par heure
    prix, maintenant = build.get(url)["prices"], datetime.now(timezone.utc).timestamp()
    pas = [n / 4 for n in range(120, -1, -1)]
    reperes, jours, total, o = blocs(ROBINHOOD, pas, 5_000_000), {}, 0, 0
    lus = {a: (build.uints(ROBINHOOD, COFFRE_O1, "0x01e1d114", b)[0], build.uints(ROBINHOOD, COFFRE_O1, "0x18160ddd", b)[0]) for a, b in reperes.items()}
    for a, b in zip(pas, pas[1:]):
        (actifs, parts), (actifs2, parts2) = lus[a], lus[b]
        du, au = (maintenant - x * 86_400 for x in (a, b))
        cours = [v for ms, v in prix if du - 1800 <= ms / 1000 <= au + 1800]
        gagne = (actifs2 / parts2 - actifs / parts) * (parts + parts2) / 2 / 1e18
        j = str(datetime.fromtimestamp(au, timezone.utc).date())
        jours[j] = round(jours.get(j, 0) + gagne * sum(cours) / len(cours))
        total, o = total + gagne * sum(cours) / len(cours), o + gagne
    return {"usd_30j": round(total), "o_gagnes": round(o), "usd_par_jour": jours}


def main():
    maintenant = datetime.now(timezone.utc)
    jour = maintenant.date()
    projets = {"apex-token-2": apex(jour), "quickswap": quickswap(jour), "syrup": maple()}
    for p in projets.values():
        p.update(au=str(jour), a_refaire_avant=str(jour + timedelta(days=VALIDITE)))
    objet = {"a_propos": "Montants sur 30 jours lus par build.py. Méthode : en-tête de recherche/montants_30_jours.py.",
             "calcule_le": maintenant.isoformat(timespec="seconds"), "projets": projets, "controles": {"o1-exchange": o1(jour)}}
    FICHIER.write_text(json.dumps(objet, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print({k: {c: p[c] for c in ("r30", "r7", "rp")} for k, p in projets.items()}, objet["controles"]["o1-exchange"]["usd_30j"])


if __name__ == "__main__":
    main()
