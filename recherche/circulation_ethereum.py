"""Circulation de TORN (Tornado Cash) et YB (Yield Basis) pour le facteur de dilution de la grille E2.1, lue
on-chain sur Ethereum au début et à la fin de la fenêtre.

Règle : celle que CoinGecko applique aujourd'hui, retrouvée ici et appliquée du début à la fin.
- TORN : offre totale − TORN du contrat de gouvernance − TORN du contrat de récompenses des stakers.
  CoinGecko a changé plusieurs fois sa liste d'adresses retirées pendant la période (d'où ses sauts) ; depuis
  le 13/08/2026, son chiffre est celui de cette règle.
- YB : offre totale − YB bloqués en veYB − YB du contrat InflationaryVest, libérés au rythme des émissions
  (sans doute la part « licence Curve » : 75 M, déduit du montant) − YB pas encore débloqués par le calendrier
  de six contrats (lockedSupply).
  Avant le 17/03/2026 à 8 h 49 UTC, tous les YB de l'équipe et des investisseurs passaient par des contrats qui
  interdisaient de les transférer (yield-basis_cliffs.json). lockedSupply ne connaît pas ce blocage : jusqu'à
  cette date, on retire tout le solde de leurs deux contrats de déblocage et des 92 contrats bénéficiaires
  (décision du 28/12/2026 : un token impossible à transférer ne circule pas ; sans cela, 17,9 M YB de plus au
  18/12/2025). CoinGecko, figé à 87,91 M du début de la fenêtre au 03/05/2026, ne permet pas de contrôler ce point.

Contrôle : aux jours de RELEVES, la lecture à 0 h UTC doit redonner le chiffre de CoinGecko à 0,1 % près ; le
script s'arrête sinon.

Usage : python recherche/circulation_ethereum.py   (après pilote_v3.py, qui fixe la fenêtre ; écrit
        circulation_<identifiant>.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
RPC = "https://eth.drpc.org"
TOTAL_SUPPLY, BALANCE_OF, LOCKED_SUPPLY = "0x18160ddd", "0x70a08231", "0xca5c7b91"
UNITE = 10 ** 18
ECART_MAX = 0.001  # 0,1 %
TOKENS = {
    "tornado-cash": {
        "contrat": "0x77777FeDdddFfC19Ff86DB637967013e6C6A116C",
        "soldes_exclus": {"gouvernance": "0x5efda50f22d34F262c29268506C5Fa42cB56A1Ce",
                          "recompenses_des_stakers": "0x5B3f656C80E8ddb9ec01Dd9018815576E9238c29"}},
    "yield-basis": {
        "contrat": "0x01791F726B4103694969820be083196cC7c045fF",
        "soldes_exclus": {"veYB": "0x8235c179E9e84688FBd8B12295EfC26834dAC211",
                          "liberes_selon_emissions": "0x36e36D5D588D480A15A40C7668Be52D36eb206A8"},
        "non_debloques": {"deblocage_1_equipe": "0x93Eb25E380229bFED6AB4bf843E5f670c12785e3",
                          "deblocage_2_investisseurs": "0x11988547B064CaBF65c431c14Ef1b7435084602e",
                          "deblocage_3": "0x525443603D6D0955142FaC8820b64Ae701F40065",
                          "deblocage_4": "0x7aC5922776034132D9ff5c7889d612d98e052Cf2",
                          "deblocage_5": "0x1cb8f667de695f3d126534d9808567f299b90a86",
                          "deblocage_6": "0x7b5c75512C1b3749eb0ffE583C1349D02803CB13"},
        "intransferables": {"liste": "yield-basis_cliffs.json",
                            "deblocages": ["deblocage_1_equipe", "deblocage_2_investisseurs"],
                            "mention": " ; avant le 17/03/2026, YB intransférables de l'équipe et des investisseurs "
                                       "retirés en plus de la règle de CoinGecko"}},
}
CLIFFS = "contrats_beneficiaires_intransferables"
# Circulation de CoinGecko (market cap ÷ prix, 0 h UTC), relevée le 28/12/2026.
RELEVES = {
    "tornado-cash": {"2026-08-13": 4802788.3, "2026-09-01": 4789282.5, "2026-10-01": 4800604.7,
                     "2026-11-01": 4787906.9, "2026-12-01": 4769259.9, "2026-12-15": 4745242.7},
    "yield-basis": {"2026-05-04": 182823796.5, "2026-06-15": 214507802.5, "2026-07-15": 232062567.0,
                    "2026-08-21": 260957002.6, "2026-08-22": 250832352.5, "2026-09-14": 235729344.3,
                    "2026-10-15": 268297001.1, "2026-11-01": 284032002.6, "2026-11-15": 297048952.3,
                    "2026-12-01": 305228081.9, "2026-12-15": 316910100.2},
}


def appel(methode, params, essais=12):
    requete = urllib.request.Request(RPC, json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode,
                                                     "params": params}).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "buyback-index"})
    for essai in range(essais):
        time.sleep(0.1)  # nœud gratuit, débit limité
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
    """Premier bloc à partir de 0 h UTC, par moitiés."""
    voulu = int(datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp())
    if horodatage(dernier) < voulu:
        raise ValueError(f"{jour} : pas encore atteint par la chaîne")
    bas, haut = 1, dernier
    while bas < haut:
        milieu = (bas + haut) // 2
        if horodatage(milieu) < voulu:
            bas = milieu + 1
        else:
            haut = milieu
    return bas


def nombre(contrat, donnees, bloc):
    reponse = appel("eth_call", [{"to": contrat, "data": donnees}, hex(bloc)])
    if len(reponse) != 66:
        raise ValueError(f"bloc {bloc} : réponse inattendue du contrat ({reponse[:20]})")
    return int(reponse, 16)


def cliffs(token):
    return json.loads((ICI / token["intransferables"]["liste"]).read_text(encoding="utf-8"))


def avant_cliff(token, jour):
    """Vrai si, ce jour à 0 h UTC, des YB débloqués par le calendrier sont encore intransférables."""
    return "intransferables" in token and datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp() < cliffs(token)["unlock_time"]


def noms_exclus(token, jour):
    noms = {*token["soldes_exclus"], *token.get("non_debloques", {})}
    return noms | {CLIFFS} if avant_cliff(token, jour) else noms


def lire(token, jour, dernier):
    bloc = premier_bloc(jour, dernier)
    solde = lambda a: nombre(token["contrat"], BALANCE_OF + a[2:].lower().rjust(64, "0"), bloc)
    bloques = avant_cliff(token, jour)
    exclus = {nom: solde(a) for nom, a in token["soldes_exclus"].items()}
    for nom, a in token.get("non_debloques", {}).items():
        exclus[nom] = solde(a) if bloques and nom in token["intransferables"]["deblocages"] else nombre(a, LOCKED_SUPPLY, bloc)
    if bloques:
        exclus[CLIFFS] = sum(solde(a) for a in cliffs(token)["contrats"])
    return {"date": jour, "bloc": bloc, "offre_totale": str(nombre(token["contrat"], TOTAL_SUPPLY, bloc)),
            "exclus": {nom: str(v) for nom, v in exclus.items()}}


def circulation(ident, lecture):
    token = TOKENS[ident]
    if set(lecture["exclus"]) != noms_exclus(token, lecture["date"]):
        raise ValueError(f"{ident}, {lecture['date']} : lecture incomplète des tokens exclus")
    valeur = int(lecture["offre_totale"]) - sum(int(v) for v in lecture["exclus"].values())
    if valeur <= 0:
        raise ValueError(f"{ident}, {lecture['date']} : circulation impossible")
    return valeur / UNITE


def comparer(ident, lecture, publiee):
    lue = circulation(ident, lecture)
    return {"date": lecture["date"], "bloc": lecture["bloc"], "lue": lue, "coingecko": publiee,
            "ecart_pct": abs(lue / publiee - 1) * 100}


def construire(ident, debut, fin, controles):
    """debut, fin : lectures ; controles : [(lecture, circulation CoinGecko)]."""
    compares = [comparer(ident, *x) for x in controles]
    if not compares:
        raise ValueError(f"{ident} : règle non vérifiée contre CoinGecko")
    for x in compares:
        if x["ecart_pct"] > ECART_MAX * 100:
            raise ValueError(f"{ident}, {x['date']} : lu {x['lue']:,.0f}, CoinGecko {x['coingecko']:,.0f} ; "
                             "écart de plus de 0,1 %, règle à revoir")
    c_debut, c_fin = circulation(ident, debut), circulation(ident, fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": f"Circulation de {ident} lue on-chain{TOKENS[ident].get('intransferables', {}).get('mention', '')}. Méthode : en-tête de recherche/circulation_ethereum.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "controles_coingecko": compares,
            "rpc": RPC, **TOKENS[ident]}


def main():
    resultats = json.loads((ICI / "pilote_v3_resultats.json").read_text(encoding="utf-8"))
    fin, dernier = resultats["date_fin"], int(appel("eth_blockNumber", []), 16)
    for ident, token in TOKENS.items():
        lectures = lambda jours: [(lire(token, j, dernier), v) for j, v in sorted(jours.items())]
        debut = pilote.debut_attendu(resultats["projets"][ident]["coingecko"], fin)
        objet = construire(ident, lire(token, debut, dernier), lire(token, fin, dernier),
                           lectures(RELEVES[ident]))
        (ICI / f"circulation_{ident}.json").write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n",
                                                       encoding="utf-8", newline="\n")
        print(f"{ident} : {objet['debut']:,.0f} ({debut}) → {objet['fin']:,.0f} ({fin}) ; facteur "
              f"{objet['facteur_dilution']:.4f} ; {len(objet['controles_coingecko'])} jours contrôlés, écart maximal "
              f"{max(x['ecart_pct'] for x in objet['controles_coingecko']):.3f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
