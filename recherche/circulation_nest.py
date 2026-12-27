"""Circulation de NEST (nest, HyperEVM) pour le facteur de dilution de la grille E2.1, lue on-chain.

CoinGecko ne donne la circulation de NEST que depuis le 16/04/2026, alors que le token circule depuis le
20/11/2025 (premiers blocages veNEST lus on-chain). Le nœud public de HyperEVM garde l'historique : on lit
directement les soldes au premier bloc de chaque jour (0 h UTC), au début et à la fin de la fenêtre.

Règle : circulation = offre totale (totalSupply)
  − NEST bloqués dans le contrat veNEST (même règle que CoinGecko) ;
  − NEST non bloqués encore détenus par le projet, aux adresses qu'il a publiées (documentation officielle
    7.4 et déclaration de transparence Blockworks) : trésorerie de croissance (« hors de l'offre en
    circulation » d'après la documentation 2.7), fonds écosystème, HYPE Engine, équipe, fonds d'assistance,
    multisig d'administration, et contrat de l'airdrop (les 16,56 M NEST non réclamés sont revenus au
    multisig d'administration le 08/12/2026 : ils n'ont jamais quitté le projet).
Les récompenses attribuées aux fournisseurs de liquidité mais pas encore réclamées (contrat GaugeRewarder)
restent comptées en circulation : elles leur appartiennent déjà.

Exemple : le 15/12/2026, 2 048 M existants − 1 721 M bloqués − 103 M détenus par le projet = 224 M.

Contrôle : « offre totale − veNEST », sans retirer les poches, doit redonner la circulation de CoinGecko au
premier jour où il la publie et le dernier jour de la fenêtre (écart d'au plus 1 %). Le script s'arrête sinon.
Le facteur avec cette règle de CoinGecko est noté dans le fichier (regle_coingecko), pour comparaison.

Usage : python recherche/circulation_nest.py   (après pilote_v3.py, qui fixe la fenêtre ; écrit
        recherche/circulation_nest.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "circulation_nest.json"
RPC = "https://hyperliquid-rpc.publicnode.com"
CONTRAT = "0x07c57e32a3c29d5659bda1d3efc2e7bf004e3035"
VENEST = "0x2f2Ae07e3cc3391A2E27825652BA8DcdD5412074"
POCHES = {  # adresses publiées par le projet
    "tresorerie_croissance": "0xB59cd99f88cACc73adA8D7701197B1B3a7B9c6eC",
    "fonds_ecosysteme": "0x8CE4d7F93f8A55E6d120F302C0BcCE502B640827",
    "hype_engine": "0xbA6f01324F61aD4F5997C44580CF21A80655B969",
    "equipe": "0x90D39920c60953A96BfAAFbA55F909697F55a7cC",
    "fonds_assistance": "0x0Ccd34Be3C5F4f905308B0eF898E870Fb7930354",
    "multisig_administration": "0x6652173b0Cb3d96d8f0198bc49670440Dec69e79",
    "airdrop_non_reclame": "0xB97B9217B55F322F7105f34777Af9F63B3b720A6",
}
SOURCES = ["https://docs.usenest.xyz/protocol-and-security/7.4-contracts",
           "https://blockworks.com/token-transparency/filing/nest-exchange",
           "https://docs.usenest.xyz/nest-explained/2.7-tokenomics"]
TOTAL_SUPPLY, BALANCE_OF = "0x18160ddd", "0x70a08231"
UNITE = 10 ** 18
ECART_MAX = 0.01  # avec CoinGecko, même règle


def appel(methode, params, essais=4):
    requete = urllib.request.Request(RPC, json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode,
                                                     "params": params}).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "buyback-index"})
    for essai in range(essais):
        try:
            with urllib.request.urlopen(requete, timeout=60) as reponse:
                resultat = json.load(reponse)
            if resultat.get("result") is not None:
                return resultat["result"]
            erreur = resultat.get("error")
        except OSError as e:
            erreur = e
        if essai < essais - 1:
            time.sleep(2 * (essai + 1))
    raise ValueError(f"{methode} : pas de résultat ({erreur})")


def horodatage(bloc):
    return int(appel("eth_getBlockByNumber", [hex(bloc), False])["timestamp"], 16)


def premier_bloc(jour, dernier):
    """Premier bloc dont l'heure est au moins 0 h UTC du jour demandé (recherche par moitiés)."""
    voulu = int(datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp())
    if horodatage(dernier) < voulu:
        raise ValueError(f"{jour} : jour pas encore atteint par la chaîne")
    bas, haut = 1, dernier
    while bas < haut:
        milieu = (bas + haut) // 2
        if horodatage(milieu) < voulu:
            bas = milieu + 1
        else:
            haut = milieu
    return bas


def lire_nombre(donnees, bloc):
    """Entier renvoyé par le contrat NEST. Une réponse vide (contrat absent à ce bloc) est une erreur."""
    reponse = appel("eth_call", [{"to": CONTRAT, "data": donnees}, hex(bloc)])
    if len(reponse) != 66:
        raise ValueError(f"bloc {bloc} : réponse inattendue du contrat NEST ({reponse[:20]})")
    return int(reponse, 16)


def lire_jour(jour, dernier):
    bloc = premier_bloc(jour, dernier)
    solde = lambda adresse: str(lire_nombre(BALANCE_OF + adresse[2:].lower().rjust(64, "0"), bloc))
    return {"date": jour, "bloc": bloc, "horodatage": horodatage(bloc),
            "offre_totale": str(lire_nombre(TOTAL_SUPPLY, bloc)), "bloque_venest": solde(VENEST),
            "poches": {nom: solde(adresse) for nom, adresse in POCHES.items()}}


def circulations(lecture):
    """(circulation retenue, circulation selon la règle de CoinGecko), en NEST."""
    non_bloque = int(lecture["offre_totale"]) - int(lecture["bloque_venest"])
    retenue = non_bloque - sum(int(v) for v in lecture["poches"].values())
    if not 0 < retenue <= non_bloque:
        raise ValueError(f"{lecture['date']} : circulation impossible ({retenue / UNITE:,.0f} NEST)")
    return retenue / UNITE, non_bloque / UNITE


def construire(debut, fin, coingecko):
    """debut, fin : lectures du premier et du dernier jour. coingecko : [(lecture, circulation CoinGecko)]."""
    if set(debut["poches"]) != set(POCHES) or set(fin["poches"]) != set(POCHES):
        raise ValueError("lecture incomplète des poches du projet")
    controles = []
    for lecture, publiee in coingecko:
        lue = circulations(lecture)[1]
        if abs(lue / publiee - 1) > ECART_MAX:
            raise ValueError(f"{lecture['date']} : offre totale − veNEST = {lue:,.0f}, CoinGecko = {publiee:,.0f} ; "
                             "écart de plus de 1 %, règle à revoir")
        controles.append({"date": lecture["date"], "bloc": lecture["bloc"], "offre_moins_venest": lue,
                          "coingecko": publiee})
    (c_debut, g_debut), (c_fin, g_fin) = circulations(debut), circulations(fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {
        "a_propos": "Circulation de NEST lue on-chain : offre totale − NEST bloqués en veNEST − NEST non bloqués "
                    "détenus par le projet (adresses publiées). Méthode : en-tête de recherche/circulation_nest.py.",
        "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
        "facteur_dilution": facteur, "facteur_dilution_prudent": facteur,
        "regle_coingecko": {"debut": g_debut, "fin": g_fin, "facteur_dilution": pilote.dilution(g_debut, g_fin)},
        "lectures": [debut, fin], "controles_coingecko": controles,
        "rpc": RPC, "contrat": CONTRAT, "venest": VENEST, "poches": POCHES, "sources": SOURCES,
    }


def main(arguments):
    resultats = json.loads((ICI / "pilote_v3_resultats.json").read_text(encoding="utf-8"))
    c, jour_fin = resultats["projets"]["nest"]["coingecko"], resultats["date_fin"]
    dernier = int(appel("eth_blockNumber", []), 16)
    debut = lire_jour(pilote.debut_attendu(c, jour_fin), dernier)
    fin = lire_jour(jour_fin, dernier)
    controles = [(fin, c["circulation_fin"])]
    if c.get("premier_jour"):
        controles.insert(0, (lire_jour(c["premier_jour"], dernier), c["circulation_premier_jour"]))
    objet = construire(debut, fin, controles)
    SORTIE.write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"NEST en circulation : {objet['debut']:,.0f} ({objet['date_debut']}) → {objet['fin']:,.0f} ({objet['date_fin']}) ; "
          f"facteur {objet['facteur_dilution']:.4f} (règle de CoinGecko : {objet['regle_coingecko']['facteur_dilution']:.4f})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
