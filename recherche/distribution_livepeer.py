"""Frais vraiment versés aux détenteurs qui stakent leurs LPT (Livepeer), grille E2.1, règle « manuel ».

Les clients de Livepeer paient en ETH les opérateurs (« orchestrators ») qui font le calcul vidéo ou IA. DefiLlama compte
100 % de ces paiements comme reversés aux détenteurs. En réalité, chaque opérateur choisit la part (feeShare) qu'il partage avec
les LPT stakés chez lui, les siens compris ; il garde le reste comme prix de son travail.

Lecture : le contrat BondingManager (Arbitrum) garde pour toujours, round par round (environ 21 h) et opérateur par opérateur,
le total staké et deux compteurs cumulés (récompenses et frais). La part partagée d'un round se déduit du compteur de frais :
(compteur du round − compteur d'avant) ÷ compteur de récompenses du round précédent × total staké (EarningsPoolLIP36.sol).
Aucun nœud d'archive n'est donc nécessaire. Prix : ETH du jour (bougies Hyperliquid) au début du round.

Opérateurs lus : les 100 du groupe actif le jour de la lecture, plus tous ceux de TICKETS (payés au moins une fois un jour
d'ÉCHANTILLON, un jour sur dix). part_des_operateurs_actifs mesure ce que pèsent les autres : c'est l'ordre de grandeur de ce qui
peut manquer.

ÉCHANTILLON : tous les tickets gagnants payés un jour sur dix (événements WinningTicketRedeemed du contrat TicketBroker), relevés à
part car le nœud ne cherche que 100 blocs à la fois ; il sert à vérifier les revenus de DefiLlama.

Usage : python recherche/distribution_livepeer.py   (environ 20 minutes ; écrit distribution_livepeer.json ; reporter ensuite
        les montants dans pilote_v3_retenu.json, règle « manuel » ; à refaire à chaque nouvelle fenêtre)
        python recherche/distribution_livepeer.py --echantillon   (relève d'abord l'échantillon, environ 40 minutes)
"""
import json
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import circulation_lot3 as chaine
import distribution_ramses as prix
import pilote_v3 as pilote

SORTIE, ECHANTILLON = pilote.ICI / "distribution_livepeer.json", pilote.ICI / "echantillon_livepeer.json"
ARBITRUM, ETHEREUM = "https://arbitrum.drpc.org", chaine.ETHEREUM
BONDING, BROKER = "0x35Bcf3c30594191d53231E4FF333E8A770453e40", "0xa8bB618B1520E284046F3dFc448851A1Ff26e41B"
TICKET = "0xc389eb51ed006dbf2528507f010efdf5225ea596e1e1741d74f550dab1925ee7"  # WinningTicketRedeemed
UN = 10 ** 27  # PreciseMathUtils : 100 %
# RoundsManager : longueur d'un round en blocs Ethereum, inchangée depuis le round 2725
ROUND, BLOC, LONGUEUR = 2725, 15_696_000, 6377
FILS = 16
AVANT = 40  # rounds lus avant la fenêtre : un compteur peut rester plusieurs rounds sans mise à jour


def mots(reponse):
    return [int(reponse[i:i + 64], 16) for i in range(2, len(reponse), 64)]


def lire(donnees, rpc=ARBITRUM, contrat=BONDING):
    return mots(chaine.appel(rpc, "eth_call", [{"to": contrat, "data": donnees}, "latest"], essais=30))


def adresse(a):
    return a[2:].lower().rjust(64, "0")


def groupe_actif():
    """Opérateurs du groupe actif : getFirstTranscoderInPool puis getNextTranscoderInPool."""
    liste, suivant = [], lire("0x88a6c749")[0]
    while suivant:
        liste.append("0x" + format(suivant, "040x"))
        suivant = lire("0x235c9603" + adresse(liste[-1]))[0]
    return liste


def pools(operateur, rounds):
    """{round: (total staké, compteur de récompenses, compteur de frais)} : getTranscoderEarningsPoolForRound."""
    resultat = {}
    for r in rounds:
        total, _, _, recompenses, frais = lire("0x24454fc4" + adresse(operateur) + format(r, "064x"))
        resultat[r] = (total, recompenses, frais)
    return resultat


def partages(lus):
    """{round: frais partagés avec les LPT stakés, en ETH} d'un opérateur, d'après ses compteurs (0 = round sans mise à jour).
    Le premier round où le compteur de frais n'est pas nul compte depuis 0 : à ignorer s'il est avant la fenêtre."""
    resultat, recompenses, frais = {}, 0, 0
    for r in sorted(lus):
        total, nouvelles, nouveaux = lus[r]
        if nouveaux > frais:
            resultat[r] = (nouveaux - frais) * total / (recompenses or UN) / 1e18
        recompenses, frais = nouvelles or recompenses, nouveaux or frais
    return resultat


def horodatage(bloc):
    return int(chaine.appel(ETHEREUM, "eth_getBlockByNumber", [hex(bloc), False])["timestamp"], 16)


def dates_des_rounds(premier, dernier):
    """{round: jour UTC de son premier bloc}, d'après l'heure d'un bloc sur dix rounds et une interpolation."""
    reperes = sorted({*range(premier, dernier + 1, 10), dernier})
    heures = {r: horodatage(BLOC + (r - ROUND) * LONGUEUR) for r in reperes}
    resultat = {}
    for a, b in zip(reperes, reperes[1:]):
        for r in range(a, b + 1):
            resultat[r] = datetime.fromtimestamp(heures[a] + (heures[b] - heures[a]) * (r - a) / (b - a), timezone.utc).date()
    return resultat


def bornes(fin):
    """Premier et dernier round qui commencent dans la fenêtre de 365 jours."""
    def premier_round(jour):
        instant = int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())
        dernier = int(chaine.appel(ETHEREUM, "eth_blockNumber", []), 16)
        return ROUND + -(-(chaine.premier_bloc(ETHEREUM, instant, dernier) - BLOC) // LONGUEUR)
    return premier_round(fin - timedelta(364)), premier_round(fin + timedelta(1)) - 1


def sommes(par_jour, fin):
    return {f"{n}j": round(sum(v for j, v in par_jour.items() if fin - timedelta(n) < date.fromisoformat(j) <= fin), 2)
            for n in pilote.DUREES}


def relever_echantillon(fin):
    objet = {"a_propos": "Tickets gagnants payés aux opérateurs Livepeer, un jour sur dix. Méthode : en-tête de recherche/distribution_livepeer.py.",
             "jours": {}}
    dernier = int(chaine.appel(ARBITRUM, "eth_blockNumber", []), 16)
    for k in range(0, 365, 10):
        jour = fin - timedelta(364 - k)
        minuit = int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())
        bas, haut = (chaine.premier_bloc(ARBITRUM, minuit + s, dernier) for s in (0, 86400))
        demande = lambda b: chaine.appel(ARBITRUM, "eth_getLogs", [{"address": BROKER, "topics": [TICKET], "fromBlock": hex(b),
                                                                    "toBlock": hex(min(b + 99, haut - 1))}], essais=30)
        par, nombre = defaultdict(float), 0
        with ThreadPoolExecutor(FILS) as groupe:
            for lot in groupe.map(demande, range(bas, haut, 100)):
                for e in lot:
                    par["0x" + e["topics"][2][-40:]] += int(e["data"][2:66], 16) / 1e18
                    nombre += 1
        objet["jours"][str(jour)] = {"tickets": nombre, "eth_par_operateur": {a: round(v, 6) for a, v in sorted(par.items())}}
        print(jour, nombre, round(sum(par.values()), 4), flush=True)
    ECHANTILLON.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def main(arguments=()):
    fin = date.fromisoformat(pilote.lire(pilote.RESULTATS)["date_fin"])
    if "--echantillon" in arguments:
        relever_echantillon(fin)
    jours = pilote.lire(ECHANTILLON)["jours"]
    payes = defaultdict(float)
    for v in jours.values():
        for a, x in v["eth_par_operateur"].items():
            payes[a] += x
    actifs = groupe_actif()
    operateurs = sorted({*actifs, *payes})
    premier, dernier = bornes(fin)
    with ThreadPoolExecutor(FILS) as groupe:
        lus = dict(zip(operateurs, groupe.map(lambda a: pools(a, range(premier - AVANT, dernier + 1)), operateurs)))
        # compteur pas encore vu avant la fenêtre : opérateur nouveau, ou resté longtemps sans frais partagés → lire plus loin
        a_completer = [a for a in operateurs if any(v[2] for v in lus[a].values()) and not any(lus[a][r][2] for r in range(premier - AVANT, premier))]
        for a, plus in zip(a_completer, groupe.map(lambda a: pools(a, range(premier - 10 * AVANT, premier - AVANT)), a_completer)):
            lus[a] |= plus
    dates, eth = dates_des_rounds(premier, dernier), prix.bougies("ETH")
    par_jour, par_jour_eth, par_operateur = defaultdict(float), defaultdict(float), defaultdict(float)
    for a, l in lus.items():
        for r, v in partages(l).items():
            if r >= premier:
                j = str(dates[r])
                par_jour[j] += v * prix.prix_du_jour(eth, j)
                par_jour_eth[j] += v
                par_operateur[a] += v
    verifies = {j: {"eth": round(sum(v["eth_par_operateur"].values()), 4),
                    "usd": round(sum(v["eth_par_operateur"].values()) * prix.prix_du_jour(eth, j))} for j, v in jours.items()}
    objet = {"a_propos": "Frais de Livepeer partagés avec les LPT stakés. Méthode : en-tête de recherche/distribution_livepeer.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin),
             "contrat": BONDING, "rounds": [premier, dernier], "operateurs_lus": len(operateurs), "operateurs_actifs": len(actifs),
             "part_des_operateurs_actifs": round(sum(v for a, v in payes.items() if a in set(actifs)) / sum(payes.values()), 4),
             "partage_usd": sommes(par_jour, fin), "partage_eth_365j": round(sum(par_jour_eth.values()), 4),
             "partage_eth_par_operateur": {a: round(v, 4) for a, v in sorted(par_operateur.items(), key=lambda x: -x[1]) if v >= 0.00005},
             "partage_usd_par_jour": {j: round(v, 2) for j, v in sorted(par_jour.items())}, "echantillon": verifies}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print({k: v for k, v in objet.items() if k in ("rounds", "operateurs_lus", "part_des_operateurs_actifs", "partage_usd", "partage_eth_365j")})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
