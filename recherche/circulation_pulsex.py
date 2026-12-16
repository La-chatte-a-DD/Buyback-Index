"""Circulation de PLSX (PulseX) pour le facteur de dilution de la grille E2.1 : offre totale on-chain,
qui ne peut plus augmenter.

CoinGecko ne publie aucune circulation pour PLSX. Le contrat PLSX (PulseChain,
0x95B303987A60C71504D99Aa1b13B4DA07b0790ab) a une fonction mint réservée à son propriétaire, et ce
propriétaire est l'adresse zéro depuis la renonciation du 12/05/2023 (bloc 17 239 342, transaction
0x7a37feea3601fa7875768a138d32fb5de90e4f7bb7c4c4812732bcb254d27a44) : aucun PLSX ne peut plus être
créé, l'offre ne peut que baisser (burns). Le site officiel ne mentionne aucune réserve d'équipe.

Méthode : on lit sur la blockchain, APRÈS la fin de la fenêtre du pilote, l'offre totale (totalSupply)
et le propriétaire (owner) du contrat. Le nœud gratuit n'a pas d'archive : on ne peut lire ni le début
ni la fin exacts de la fenêtre. Comme rien ne peut être créé, l'offre au début de la fenêtre et à sa fin
est au moins égale à l'offre lue. On note donc début = fin = offre lue, et le facteur de dilution vaut 1,
ce qui est exact puisque le facteur est plafonné à 1 (une offre qui baisse ne donne pas de bonus).
Exemple : 141,32 T lus le 16/12 → au moins 141,32 T le 15/12 et au début → facteur 1.
Le script s'arrête si le propriétaire n'est plus l'adresse zéro, ou si la lecture date d'avant la fin
de la fenêtre.

Usage : python recherche/circulation_pulsex.py   (après pilote_v3.py, qui fixe la fenêtre ; écrit
        recherche/circulation_pulsex.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "circulation_pulsex.json"
RPC = "https://pulsechain-rpc.publicnode.com"
CONTRAT = "0x95B303987A60C71504D99Aa1b13B4DA07b0790ab"
ZERO = "0x" + "0" * 40
DECIMALES = 18
TOTAL_SUPPLY, OWNER = "0x18160ddd", "0x8da5cb5b"
RENONCIATION = {"date": "2023-05-12", "bloc": 17239342,
                "transaction": "0x7a37feea3601fa7875768a138d32fb5de90e4f7bb7c4c4812732bcb254d27a44"}


def appel(methode, params):
    requete = urllib.request.Request(RPC, json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode,
                                                     "params": params}).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=60) as reponse:
        resultat = json.load(reponse)
    if "result" not in resultat:
        raise ValueError(f"{methode} : réponse sans résultat ({resultat.get('error')})")
    return resultat["result"]


def lire_chaine():
    """Offre totale (en unités de base, texte), propriétaire et bloc de la lecture, au même bloc."""
    bloc = appel("eth_getBlockByNumber", ["latest", False])
    numero = bloc["number"]
    lire = lambda selecteur: appel("eth_call", [{"to": CONTRAT, "data": selecteur}, numero])
    return {"bloc": int(numero, 16), "horodatage": int(bloc["timestamp"], 16),
            "offre_totale_brute": str(int(lire(TOTAL_SUPPLY), 16)),
            "proprietaire": "0x" + lire(OWNER)[-40:]}


def construire(debut, fin, lecture):
    lu_le = datetime.fromtimestamp(lecture["horodatage"], timezone.utc)
    if lecture["proprietaire"].lower() != ZERO:
        raise ValueError(f"le propriétaire du contrat PLSX n'est plus l'adresse zéro ({lecture['proprietaire']}) : "
                         "une création de PLSX redevient possible, méthode à revoir")
    if lu_le.date() <= date.fromisoformat(fin):
        raise ValueError(f"lecture du {lu_le.date()} : elle doit être faite après la fin de la fenêtre ({fin})")
    offre = int(lecture["offre_totale_brute"]) / 10 ** DECIMALES
    if not offre > 0:
        raise ValueError("offre totale nulle")
    return {
        "a_propos": "Circulation de PLSX = offre totale on-chain, qui ne peut plus augmenter (propriétaire du "
                    "contrat = adresse zéro). Début et fin notés égaux à l'offre lue après la fenêtre : facteur 1. "
                    "Méthode : en-tête de recherche/circulation_pulsex.py.",
        "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date_debut": debut, "date_fin": fin, "debut": offre, "fin": offre,
        "facteur_dilution": 1, "facteur_dilution_prudent": 1,
        "lecture": dict(lecture, lu_le=lu_le.isoformat(timespec="seconds"), rpc=RPC, contrat=CONTRAT),
        "controles": {"proprietaire_adresse_zero": True, "renonciation": RENONCIATION,
                      "creation_impossible": "mint réservé au propriétaire (adresse zéro depuis la renonciation)"},
    }


def main(arguments):
    resultats = json.loads((ICI / "pilote_v3_resultats.json").read_text(encoding="utf-8"))
    fin = resultats["date_fin"]
    debut = pilote.debut_attendu(resultats["projets"]["pulsex"]["coingecko"], fin)
    objet = construire(debut, fin, lire_chaine())
    SORTIE.write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"offre totale PLSX lue au bloc {objet['lecture']['bloc']} ({objet['lecture']['lu_le']}) : "
          f"{objet['fin']:,.0f} ; fenêtre {debut} → {fin} ; facteur de dilution 1")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
