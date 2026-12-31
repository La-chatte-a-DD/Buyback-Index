"""Lit sur Ethereum l'offre totale de SKY et le solde de la trésorerie de Sky, et date chaque burn d'un an.

Usage : python recherche/lecture_sky.py            (écrit recherche/lecture_sky.json)
Bibliothèque standard seulement. Nœud public : https://eth.drpc.org (historique complet).
"""
import datetime
import json
import time
import urllib.request
from pathlib import Path

NOEUD = "https://eth.drpc.org"
SKY = "0x56072C95FAA701256059aa122697B133aDEd9279"
TRESORERIE = "0xBE8E3e3618f7474F8cB1d074A26afFef007E98FB"
SORTIE = Path(__file__).with_name("lecture_sky.json")


def rpc(methode, parametres):
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": parametres}).encode()
    for essai in range(12):
        try:
            demande = urllib.request.Request(NOEUD, corps, {"Content-Type": "application/json", "User-Agent": "curl/8"})
            with urllib.request.urlopen(demande, timeout=30) as reponse:
                resultat = json.load(reponse)
            if "result" in resultat:
                return resultat["result"]
        except OSError:
            pass
        time.sleep(1.5)
    raise SystemExit(f"lecture impossible : {methode}")


def heure(bloc):
    return int(rpc("eth_getBlockByNumber", [hex(bloc), False])["timestamp"], 16)


def lire(donnees, bloc):
    """Montant en unités entières (18 décimales) : pas d'arrondi avant l'affichage."""
    return int(rpc("eth_call", [{"to": SKY, "data": donnees}, hex(bloc)]), 16)


def offre(bloc):
    return lire("0x18160ddd", bloc)  # totalSupply()


def solde(bloc):
    return lire("0x70a08231" + "0" * 24 + TRESORERIE[2:].lower(), bloc)  # balanceOf(trésorerie)


def bloc_a(instant, dernier):
    bas, haut = dernier - 3_200_000, dernier
    while haut - bas > 1:
        milieu = (bas + haut) // 2
        bas, haut = (milieu, haut) if heure(milieu) <= instant else (bas, milieu)
    return bas


def changements(debut, fin, offre_debut, offre_fin):
    """Blocs où l'offre change ; une création et un burn égaux entre deux points lus se compenseraient."""
    if offre_debut == offre_fin:
        return []
    if fin - debut == 1:
        return [(fin, offre_fin - offre_debut)]
    milieu = (debut + fin) // 2
    valeur = offre(milieu)
    return changements(debut, milieu, offre_debut, valeur) + changements(milieu, fin, valeur, offre_fin)


def main():
    fin = int(rpc("eth_blockNumber", []), 16) - 20
    debut = bloc_a(heure(fin) - 365 * 86400, fin)
    points = [debut + (fin - debut) * i // 24 for i in range(25)]
    offres = [offre(b) for b in points]
    date = lambda b: datetime.datetime.fromtimestamp(heure(b), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    trouves = [c for i in range(24) for c in changements(points[i], points[i + 1], offres[i], offres[i + 1])]
    resultat = {
        "token": SKY, "tresorerie": TRESORERIE, "noeud": NOEUD,
        "debut": {"bloc": debut, "date": date(debut), "offre": offres[0] / 1e18, "tresorerie": solde(debut) / 1e18},
        "fin": {"bloc": fin, "date": date(fin), "offre": offres[-1] / 1e18, "tresorerie": solde(fin) / 1e18},
        "changements_offre": [{"bloc": b, "date": date(b), "variation": v / 1e18} for b, v in trouves],
    }
    SORTIE.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(SORTIE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
