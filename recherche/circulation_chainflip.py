"""Circulation de FLIP (Chainflip) pour le facteur de dilution de la grille E2.1, lue on-chain au début et à la fin
de la fenêtre.

Règle : celle que CoinGecko applique depuis le 04/03/2026, la même au début et à la fin : offre totale du contrat
FLIP (Ethereum) − tokens de l'équipe pas encore débloqués. L'offre totale contient les émissions versées aux
validateurs et baisse avec les burns. Les tokens de l'équipe sont un nombre publié, pas une adresse : on le déduit
en retirant le chiffre de CoinGecko de l'offre totale. Il vaut 0 depuis le 01/10/2026 ; la documentation donnait
1 625 969 le 27/02/2026, exactement l'écart mesuré ce jour-là.

Jusqu'au 03/03/2026, CoinGecko retirait en plus 25 000 000 de FLIP de trésorerie. Il les compte depuis, d'où une
hausse de 25 M en un jour qui n'est pas un mouvement de tokens : sa série ne peut pas mesurer la dilution.

Début : l'écart du 15/12/2025 (27 542 290) moins ces 25 M, soit 2 542 290, plus que les 1 875 969 du 30/12/2025
(tokens débloqués entre-temps, ou décalage d'heure). Ce choix donne l'offre de début la plus basse, donc le
facteur le moins favorable.

Contrôle : la règle doit redonner le chiffre de CoinGecko (écart d'au plus 0,1 %) aux jours de RELEVES. Seuls les trois
jours depuis le 01/10/2026 (aucun token bloqué) sont un vrai contrôle ; avant, le nombre de tokens bloqués vient du chiffre
de CoinGecko, et l'accord vérifie seulement qu'il est le même que celui de la documentation (1 625 969) début mars.

Usage : python recherche/circulation_chainflip.py   (après pilote_v3.py, qui fixe la fenêtre ; écrit
        circulation_chainflip.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
from datetime import datetime, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

SORTIE = pilote.ICI / "circulation_chainflip.json"
TOKEN = {"rpc": lot3.ETHEREUM, "contrat": "0x826180541412D574cf1336d22c0C0a287822678A", "exclus": {}}
SOURCE = "https://docs.chainflip.io/protocol/token-economics/current-token-economics-2025-and-beyond"
TRESORERIE = 25_000_000  # retirée par CoinGecko jusqu'au 03/03/2026
EQUIPE = {"2025-12-15": 2542290, "2026-12-15": 0}  # tokens de l'équipe encore bloqués
RELEVES = {  # jour : (circulation CoinGecko = market cap ÷ prix à 0 h UTC, relevée le 29/12/2026 ; équipe bloquée)
    "2026-03-05": (90890177, 1625969), "2026-05-15": (89424131, 1375969), "2026-07-15": (88807739, 825969),
    "2026-10-01": (88366445, 0), "2026-11-15": (86404717, 0), "2026-12-15": (86082190, 0),
}


def circulation(lecture, equipe):
    valeur = lot3.circulation(lecture) - equipe
    if equipe < 0 or valeur <= 0:
        raise ValueError(f"{lecture['date']} : circulation impossible ({valeur})")
    return valeur


def construire(debut, fin, controles):
    """debut, fin : lectures on-chain ; controles : [(lecture, circulation CoinGecko, équipe bloquée)]."""
    if not controles:
        raise ValueError("règle non vérifiée contre CoinGecko")
    verifies = []
    for lecture, publiee, equipe in controles:
        lue = circulation(lecture, equipe)
        if abs(lue / publiee - 1) > lot3.ECART_MAX:
            raise ValueError(f"{lecture['date']} : lu {lue:,.0f}, CoinGecko {publiee:,.0f} ; écart de plus de 0,1 %")
        verifies.append({"date": lecture["date"], "bloc": lecture["bloc"], "offre_totale": lecture["offre_totale"],
                         "equipe_bloquee": equipe, "lue": lue, "coingecko": publiee,
                         "ecart_pct": abs(lue / publiee - 1) * 100})
    c_debut, c_fin = (circulation(x, EQUIPE[x["date"]]) for x in (debut, fin))
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": "Circulation de Chainflip lue on-chain. Méthode : en-tête de recherche/circulation_chainflip.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "equipe_bloquee": EQUIPE, "tresorerie_retiree_avant_le_2026-03-04": TRESORERIE,
            "controles_coingecko": verifies, **TOKEN, "source": SOURCE}


def main():
    resultats = pilote.lire(pilote.RESULTATS)
    fin = resultats["date_fin"]
    debut = pilote.debut_attendu(resultats["projets"]["chainflip"]["coingecko"], fin)
    dernier = int(lot3.appel(TOKEN["rpc"], "eth_blockNumber", []), 16)
    controles = [(lot3.lire(TOKEN, j, dernier), publiee, equipe) for j, (publiee, equipe) in sorted(RELEVES.items())]
    objet = construire(lot3.lire(TOKEN, debut, dernier), lot3.lire(TOKEN, fin, dernier), controles)
    SORTIE.write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{objet['debut']:,.0f} ({debut}) → {objet['fin']:,.0f} ({fin}) ; facteur {objet['facteur_dilution']:.4f} ; "
          f"écart maximal {max(x['ecart_pct'] for x in objet['controles_coingecko']):.5f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
