"""Circulation de BLACK (Blackhole, Avalanche) pour le facteur de dilution de la grille E2.1, reconstituée jour par jour.

Règle : celle que CoinGecko applique : offre totale − BLACK détenus par le contrat VotingEscrow (veBLACK bloqués). Les BLACK
convertis en « Supermassive » sont détruits : ils ne sont déjà plus dans l'offre totale.

Le nœud public d'Avalanche ne garde pas les anciens soldes, mais ses événements : on part des soldes lus au dernier bloc, puis
on remonte en annulant chaque transfert de BLACK depuis ou vers l'adresse zéro (créations, destructions) et le contrat
VotingEscrow (blocages, déblocages). Le nœud est servi par plusieurs machines qui ne gardent pas toutes la même durée : chaque
demande refusée est refaite jusqu'à la réponse. Un événement manquant se verrait au contrôle : tous les jours d'avant seraient décalés.

Contrôle : la circulation reconstituée doit redonner le chiffre de CoinGecko chaque jour de la fenêtre (écart d'au plus
0,1 %), à 0 h UTC ou jusqu'à 12 heures avant (RECULS : les BLACK de la semaine sont créés le jeudi à 0 h UTC, CoinGecko relève
son chiffre un peu avant ou un peu après). Au-delà, le jour est marqué « ecart » ; le script s'arrête s'il y en a plus de
JOURS_ECARTES. Heure des blocs : un point tous les PAS_HEURES blocs, interpolé entre deux.

Usage : python recherche/circulation_blackhole.py   (après pilote_v3.py, qui fixe la fenêtre ; environ 20 minutes ; écrit
        circulation_blackhole.json, puis relancer pilote_v3.py --recalculer). À lancer sans attendre après la fin de la fenêtre.
"""
import bisect
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

FICHIER = lot3.ICI / "circulation_blackhole.json"
RPC = "https://avalanche-c-chain-rpc.publicnode.com"
BLACK, VE = "0xcd94a87696fac69edae3a70fe5725307ae1c43f6", "0xeac562811cc6abdbb2c9ee88719eca4ee79ad763"
ZERO = "0x" + "0" * 40
TRANSFERT = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
PAS_EVENEMENTS, PAS_HEURES = 50_000, 60_000
RECULS = (0, 600, 1200, 1800, 3600, 7200, 10800, 14400, 21600, 28800, 43200)
JOURS_ECARTES = 5


def demander(methode, params, essais=100):
    """Comme lot3.appel, mais avec beaucoup d'essais rapprochés : une machine du nœud sur quatre environ a tout l'historique."""
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params}).encode()
    for _ in range(essais):
        try:
            requete = urllib.request.Request(RPC, corps, {"Content-Type": "application/json", "User-Agent": "buyback-index"})
            with urllib.request.urlopen(requete, timeout=40) as reponse:
                resultat = json.load(reponse).get("result")
            if resultat is not None:
                return resultat
        except OSError:
            pass
        time.sleep(0.3)
    raise ValueError(f"{methode} {params} : pas de réponse")


def sujet(adresse):
    return "0x" + adresse[2:].lower().rjust(64, "0")


def mouvements(bas, haut):
    """{(transaction, rang): (bloc, variation de l'offre totale, variation du blocage)}, en unités du contrat."""
    trouves = {}
    for sujets in ([TRANSFERT, [sujet(ZERO), sujet(VE)]], [TRANSFERT, None, [sujet(ZERO), sujet(VE)]]):
        for e in demander("eth_getLogs", [{"address": BLACK, "topics": sujets, "fromBlock": hex(bas), "toBlock": hex(haut)}]):
            de, vers, montant = "0x" + e["topics"][1][-40:], "0x" + e["topics"][2][-40:], int(e["data"], 16)
            trouves[(e["transactionHash"], e["logIndex"])] = (int(e["blockNumber"], 16), montant * ((de == ZERO) - (vers == ZERO)),
                                                              montant * ((vers == VE) - (de == VE)))
    return trouves


def etats(total, bloque, evenements):
    """[(bloc, offre totale, bloqués)] du plus ancien au plus récent : l'état à partir de ce bloc, avant l'événement suivant."""
    suite = []
    for bloc, variation, blocage in sorted(evenements, reverse=True):
        suite.append((bloc, total, bloque))
        total, bloque = total - variation, bloque - blocage
    return [(0, total, bloque)] + suite[::-1]


def etat_au_bloc(suite, blocs, bloc):
    """État juste avant ce bloc : tous les événements des blocs précédents, et eux seuls. blocs = [s[0] for s in suite]."""
    return suite[bisect.bisect_left(blocs, bloc) - 1]


def bloc_a(points, voulu):
    """Bloc estimé à l'heure voulue (secondes UTC), entre deux points [bloc, heure]."""
    i = bisect.bisect_left([p[1] for p in points], voulu)
    if not 0 < i < len(points):
        raise ValueError("heure hors des points lus")
    (a, ta), (b, tb) = points[i - 1], points[i]
    return a + (b - a) * (voulu - ta) / (tb - ta)


def minuit(jour):
    return int(datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp())


def jour_par_jour(suite, points, publiees):
    """[{date, offre_totale, bloques, circulation, coingecko, recul_secondes, ecart_pct}] pour chaque jour publié."""
    lignes, blocs = [], [s[0] for s in suite]
    for jour, publiee in sorted(publiees.items()):
        _, total, bloque = etat_au_bloc(suite, blocs, bloc_a(points, minuit(jour)))
        choix = None
        for recul in RECULS:
            _, t, b = etat_au_bloc(suite, blocs, bloc_a(points, minuit(jour) - recul))
            ecart = abs((t - b) / lot3.UNITE / publiee - 1) * 100
            if choix is None or ecart < choix[0]:
                choix = (ecart, recul)
            if ecart <= 0.05:
                break
        lignes.append({"date": jour, "offre_totale": total / lot3.UNITE, "bloques": bloque / lot3.UNITE,
                       "circulation": (total - bloque) / lot3.UNITE, "coingecko": publiee, "recul_secondes": choix[1],
                       "ecart_pct": round(choix[0], 4)})
    return lignes


def construire(lignes, jour_debut, jour_fin):
    ecartes = [x["date"] for x in lignes if x["ecart_pct"] > lot3.ECART_MAX * 100]
    if len(ecartes) > JOURS_ECARTES:
        raise ValueError(f"{len(ecartes)} jours sans correspondance avec CoinGecko : événements manquants ou règle à revoir")
    par_jour = {x["date"]: x for x in lignes}
    debut, fin = par_jour[jour_debut]["circulation"], par_jour[jour_fin]["circulation"]
    facteur = pilote.dilution(debut, fin)
    return {"a_propos": "Circulation de Blackhole reconstituée on-chain. Méthode : en-tête de recherche/circulation_blackhole.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": jour_debut, "date_fin": jour_fin, "debut": debut, "fin": fin, "facteur_dilution": facteur,
            "facteur_dilution_prudent": facteur, "jours_controles": len(lignes), "jours_ecartes": ecartes,
            "rpc": RPC, "contrat": BLACK, "exclus": {"contrat_VotingEscrow": VE},
            "source": "https://docs.blackhole.xyz/technical-amm-documentation", "par_jour": lignes}


def publiees_coingecko(ident, jour_debut, jour_fin):
    donnees = pilote.obtenir(pilote.url_coingecko(ident), f"CoinGecko {ident}", a := [], gecko=True)
    if not donnees:
        raise ValueError(f"CoinGecko : {a}")
    prix = {t: p for t, p in donnees["prices"] if t % 86_400_000 == 0 and p}
    resultat = {str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): m / prix[t] for t, m in donnees["market_caps"]
                if t in prix and m}
    for jour, p in pilote.lire_points()[ident]["jours"].items():
        resultat.setdefault(jour, p["market_cap"] / p["prix"])
    return {j: v for j, v in resultat.items() if jour_debut <= j <= jour_fin}


def main():
    jour_fin = pilote.lire(pilote.RESULTATS)["date_fin"]
    jour_debut = str(date.fromisoformat(jour_fin) - timedelta(365))
    dernier = int(demander("eth_blockNumber", []), 16) - 20
    total = int(demander("eth_call", [{"to": BLACK, "data": lot3.TOTAL_SUPPLY}, hex(dernier)]), 16)
    bloque = int(demander("eth_call", [{"to": BLACK, "data": lot3.BALANCE_OF + sujet(VE)[2:]}, hex(dernier)]), 16)
    points, voulu = [], minuit(jour_debut) - 2 * 86400
    heure = lambda b: (b, int(demander("eth_getBlockByNumber", [hex(b), False])["timestamp"], 16))
    with ThreadPoolExecutor(8) as groupe:
        haut = dernier
        while not points or points[0][1] > voulu:
            paquet = [haut - PAS_HEURES * i for i in range(40)]
            points = sorted(groupe.map(heure, paquet)) + points
            haut = paquet[-1] - PAS_HEURES
        premier = next(b for b, t in reversed(points) if t <= voulu)
        evenements = {}
        for trouves in groupe.map(lambda b: mouvements(b, min(b + PAS_EVENEMENTS - 1, dernier)), range(premier, dernier + 1, PAS_EVENEMENTS)):
            evenements.update(trouves)
    suite = etats(total, bloque, evenements.values())
    objet = construire(jour_par_jour(suite, points, publiees_coingecko("blackhole", jour_debut, jour_fin)), jour_debut, jour_fin)
    objet["evenements_lus"] = len(evenements)
    FICHIER.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"BLACK : {objet['debut']:,.0f} ({jour_debut}) → {objet['fin']:,.0f} ; facteur {objet['facteur_dilution']:.4f} ; "
          f"{objet['jours_controles']} jours comparés, écartés : {objet['jours_ecartes']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
