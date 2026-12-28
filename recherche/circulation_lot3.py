"""Circulation de RAM (RamsesX), SSV (SSV Network) et THOR (THORSwap) pour le facteur de dilution de la
grille E2.1, lue on-chain au début et à la fin de la fenêtre.

Règle : celle que CoinGecko applique aujourd'hui, la même au début et à la fin.
- RAM : offre totale sur HyperEVM − RAM détenus par le contrat xRAM (tokens convertis en xRAM).
- SSV : offre totale (CoinGecko ne retire rien). Son chiffre, 14 699 173, est l'offre lue on-chain le
  01/12/2025 ; il n'a plus suivi les créations de SSV depuis. L'offre totale lue est donc utilisée.
- THOR : 500 M − THOR envoyés à l'adresse de burn. CoinGecko retirait aussi deux autres soldes jusqu'aux
  01/04 et 11/06/2026 ; depuis le 12/06/2026, son chiffre est exactement celui de cette règle.

Contrôle : la règle doit redonner le chiffre de CoinGecko (écart d'au plus 0,1 %) aux jours de RELEVES et,
pour RAM, chaque jour où sa série varie de plus de 3 % et la veille ; à 0 h UTC ou, si CoinGecko a relevé
son chiffre plus tôt, 30 minutes à 12 heures avant. Les jours de EXCEPTIONS sont lus et publiés avec leur
écart, sans bloquer. Le script s'arrête sinon.

Usage : python recherche/circulation_lot3.py   (après pilote_v3.py, qui fixe la fenêtre ; écrit
        circulation_<identifiant>.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
ETHEREUM, HYPEREVM = "https://eth.drpc.org", "https://hyperliquid-rpc.publicnode.com"
TOTAL_SUPPLY, BALANCE_OF = "0x18160ddd", "0x70a08231"
UNITE = 10 ** 18
ECART_MAX = 0.001  # 0,1 %
RECULS = (0, 1800, 3600, 7200, 14400, 28800, 43200)  # secondes avant 0 h UTC
TOKENS = {
    "ramses": {"rpc": HYPEREVM, "contrat": "0x555570a286F15EbDFE42B66eDE2f724Aa1AB5555",
               "exclus": {"contrat_xRAM": "0xAE6D5FcE541216BDA471D311425B5412D9f1DEb9"},
               "source": "https://www.ramses.xyz/docs/contract-addresses"},
    "ssv-network": {"rpc": ETHEREUM, "contrat": "0x9D65fF81a3c488d585bBfb0Bfe3c7707c7917f54", "exclus": {},
                    "source": "https://www.coingecko.com/en/coins/ssv-network"},
    "thorswap": {"rpc": ETHEREUM, "contrat": "0xa5f2211B9b8170F694421f2046281775E8468044",
                 "exclus": {"adresse_de_burn": "0x000000000000000000000000000000000000dEaD"},
                 "source": "https://docs.thorswap.finance/thorswap/thor/about/thor-buyback-+-burn-programme"},
}
RELEVES = {  # circulation CoinGecko (market cap ÷ prix, 0 h UTC), relevée le 28/12/2026
    "ramses": {},
    "ssv-network": {"2025-12-01": 14699173.1},  # chiffre publié encore le 28/12/2026, voir l'en-tête
    "thorswap": {"2026-06-12": 254433891, "2026-08-01": 254004112, "2026-10-01": 253199506,
                 "2026-11-01": 253198368, "2026-12-15": 251852834},
}
NOTES_CONTROLES = {"ssv-network": "Chiffre CoinGecko publié le 28/12/2026 (figé), comparé à l'offre lue on-chain au 01/12/2025 : "
                                  "ce n'est pas le chiffre que CoinGecko publiait ce jour-là."}
EXCEPTIONS = {"ramses": {"2026-09-01"}}  # un seul jour à +29,9 M chez CoinGecko, non retrouvé on-chain


def appel(rpc, methode, params, essais=8):
    requete = urllib.request.Request(rpc, json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode,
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


def horodatage(rpc, bloc):
    return int(appel(rpc, "eth_getBlockByNumber", [hex(bloc), False])["timestamp"], 16)


def premier_bloc(rpc, voulu, dernier):
    """Premier bloc dont l'heure est au moins « voulu » (secondes UTC), par moitiés."""
    if horodatage(rpc, dernier) < voulu:
        raise ValueError("heure pas encore atteinte par la chaîne")
    bas, haut = 1, dernier
    while bas < haut:
        milieu = (bas + haut) // 2
        if horodatage(rpc, milieu) < voulu:
            bas = milieu + 1
        else:
            haut = milieu
    return bas


def nombre(rpc, contrat, donnees, bloc):
    reponse = appel(rpc, "eth_call", [{"to": contrat, "data": donnees}, hex(bloc)])
    if len(reponse) != 66:
        raise ValueError(f"bloc {bloc} : réponse inattendue du contrat ({reponse[:20]})")
    return int(reponse, 16)


def lire(token, jour, dernier, recul=0):
    rpc, contrat = token["rpc"], token["contrat"]
    bloc = premier_bloc(rpc, int(datetime.fromisoformat(f"{jour}T00:00:00+00:00").timestamp()) - recul, dernier)
    return {"date": jour, "bloc": bloc, "recul_secondes": recul,
            "offre_totale": str(nombre(rpc, contrat, TOTAL_SUPPLY, bloc)),
            "exclus": {nom: str(nombre(rpc, contrat, BALANCE_OF + a[2:].lower().rjust(64, "0"), bloc))
                       for nom, a in token["exclus"].items()}}


def circulation(lecture):
    valeur = int(lecture["offre_totale"]) - sum(int(v) for v in lecture["exclus"].values())
    if valeur <= 0:
        raise ValueError(f"{lecture['date']} : circulation impossible ({valeur})")
    return valeur / UNITE


def ecart(lecture, publiee):
    return abs(circulation(lecture) / publiee - 1)


def lire_controle(token, jour, dernier, publiee):
    """Lecture la plus proche du chiffre de CoinGecko, de 0 h à 12 h avant ; s'arrête dès qu'il est retrouvé."""
    meilleure = None
    for recul in RECULS:
        lecture = lire(token, jour, dernier, recul)
        if meilleure is None or ecart(lecture, publiee) < ecart(meilleure, publiee):
            meilleure = lecture
        if ecart(meilleure, publiee) <= ECART_MAX / 2:
            break
    return meilleure


def construire(ident, debut, fin, controles):
    """debut, fin : lectures ; controles : [(lecture, circulation CoinGecko)]."""
    token = TOKENS[ident]
    if any(set(x["exclus"]) != set(token["exclus"]) for x in (debut, fin)):
        raise ValueError(f"{ident} : lecture incomplète des soldes exclus")
    verifies = []
    for lecture, publiee in controles:
        exception = lecture["date"] in EXCEPTIONS.get(ident, ())
        if ecart(lecture, publiee) > ECART_MAX and not exception:
            raise ValueError(f"{ident}, {lecture['date']} : lu {circulation(lecture):,.0f}, CoinGecko {publiee:,.0f} ; "
                             "écart de plus de 0,1 %, règle à revoir")
        verifies.append({"date": lecture["date"], "bloc": lecture["bloc"], "recul_secondes": lecture["recul_secondes"],
                         "lue": circulation(lecture), "coingecko": publiee, "ecart_pct": ecart(lecture, publiee) * 100,
                         "exception": exception})
    if not any(not v["exception"] for v in verifies):
        raise ValueError(f"{ident} : règle non vérifiée contre CoinGecko")
    c_debut, c_fin = circulation(debut), circulation(fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": f"Circulation de {ident} lue on-chain. Méthode : en-tête de recherche/circulation_lot3.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "controles_coingecko": verifies, "note_controles": NOTES_CONTROLES.get(ident), **token}


def main():
    resultats = json.loads((ICI / "pilote_v3_resultats.json").read_text(encoding="utf-8"))
    jour_fin = resultats["date_fin"]
    for ident, token in TOKENS.items():
        c = resultats["projets"][ident]["coingecko"]
        dernier = int(appel(token["rpc"], "eth_blockNumber", []), 16)
        publiees = dict(RELEVES[ident])
        if ident == "ramses":
            publiees[jour_fin] = c["circulation_fin"]
            for e in c["evenements"]:
                if e["jours"] == 1:
                    publiees[str(date.fromisoformat(e["date"]) - pilote.JOUR)] = e["avant"]
                    publiees[e["date"]] = e["apres"]
        controles = [(lire_controle(token, j, dernier, v), v) for j, v in sorted(publiees.items())]
        objet = construire(ident, lire(token, pilote.debut_attendu(c, jour_fin), dernier),
                           lire(token, jour_fin, dernier), controles)
        (ICI / f"circulation_{ident}.json").write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n",
                                                       encoding="utf-8", newline="\n")
        normaux = [x["ecart_pct"] for x in objet["controles_coingecko"] if not x["exception"]]
        print(f"{ident} : {objet['debut']:,.0f} ({objet['date_debut']}) → {objet['fin']:,.0f} ; facteur "
              f"{objet['facteur_dilution']:.4f} ; {len(normaux)} jours contrôlés, écart maximal {max(normaux):.3f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
