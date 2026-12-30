"""Circulation de RPL (Rocket Pool) et BIFI (Beefy) pour le facteur de dilution de la grille E2.1, lue on-chain au début et à la
fin de la fenêtre.

Règle : celle de CoinGecko, l'offre totale sur Ethereum (il ne retire rien ; les RPL des autres blockchains sont garantis par
des RPL d'Ethereum). Sa série ne convient pas pour le premier jour, relevé à la main : market cap ÷ prix y donne 21 903 169 RPL,
soit 0,22 % de moins que l'offre lue, et 79 893 BIFI pour une offre fixe de 80 000.

Contrôle : l'offre totale lue doit redonner le chiffre de CoinGecko (écart d'au plus 0,1 %) aux jours de RELEVES et le dernier
jour de la fenêtre, à 0 h UTC ou, s'il a relevé son chiffre plus tôt, 30 minutes à 12 heures avant (circulation_lot3.py).

TOPAZ (Topaz) : règle de CoinGecko = offre totale − TOPAZ du contrat de blocage (veTOPAZ). Départ : notre lecture on-chain du
18/05/2026, 0 h UTC, lendemain du lancement (lectures_lot10.json : 500 M créés, 450 M bloqués), car CoinGecko ne publie rien avant le
15/06 et rien d'utilisable avant le 19/06. Fin : le chiffre de CoinGecko, car le nœud public de BNB Chain ne garde pas le solde passé
du contrat de blocage. Contrôle : la règle redonne son chiffre aux jours de JOURS_TOPAZ et le jour de la lecture.

LPT (Livepeer) garde la série CoinGecko, vérifiée on-chain dans lectures_lot10.py.

Usage : python recherche/circulation_lot10.py   (après pilote_v3.py, qui fixe la fenêtre, et lectures_lot10.py ; écrit circulation_<identifiant>.json,
        puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
from datetime import date, datetime, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

TOKENS = {
    "rocket-pool": {"rpc": lot3.ETHEREUM, "contrat": "0xD33526068D116cE69F19A9ee46F0bd304F21A51f", "exclus": {},
                    "source": "https://www.coingecko.com/en/coins/rocket-pool"},
    "beefy": {"rpc": lot3.ETHEREUM, "contrat": "0xB1F1ee126e9c96231Cc3d3fAD7C08b4cf873b1f1", "exclus": {},
              "source": "https://docs.beefy.finance/ecosystem/bifi-token"},
}
# circulation CoinGecko (market cap ÷ prix, 0 h UTC), relevée le 30/12/2026
RELEVES = {"rocket-pool": {"2026-03-15": 22283476, "2026-06-15": 22535095, "2026-09-15": 22789554}, "beefy": {"2026-06-15": 80000}}


def construire(ident, debut, fin, controles):
    """debut, fin : lectures ; controles : [(lecture, circulation CoinGecko)], dont le dernier jour de la fenêtre."""
    lignes = []
    for lecture, publiee in controles:
        ecart = lot3.ecart(lecture, publiee)
        if ecart > lot3.ECART_MAX:
            raise ValueError(f"{ident}, {lecture['date']} : lu {lot3.circulation(lecture):,.0f}, CoinGecko {publiee:,.0f} ; règle à revoir")
        lignes.append({"date": lecture["date"], "bloc": lecture["bloc"], "recul_secondes": lecture["recul_secondes"],
                       "lue": lot3.circulation(lecture), "coingecko": publiee, "ecart_pct": ecart * 100})
    if fin["date"] not in [x["date"] for x in lignes]:
        raise ValueError(f"{ident} : règle non vérifiée contre CoinGecko à la fin de la fenêtre")
    c_debut, c_fin = lot3.circulation(debut), lot3.circulation(fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": f"Circulation de {ident} lue on-chain. Méthode : en-tête de recherche/circulation_lot10.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "controles_coingecko": lignes, **TOKENS[ident]}


JOURS_TOPAZ = ("2026-06-19", "2026-06-25")  # avant que des TOPAZ bloqués soient déplacés hors du contrat de blocage


def topaz(lectures, c, debut, jour_fin):
    """Objet de circulation_topaz.json, d'après la partie « topaz » de lectures_lot10.json et la série CoinGecko du pilote."""
    lignes = {x["date"]: x for x in lectures["circulation"]}
    jour = lectures["offre_aujourdhui"]
    controles = [{"date": j, "lue": lignes[j]["circulation"], "coingecko": lignes[j]["coingecko"]} for j in JOURS_TOPAZ]
    controles.append({"date": jour["date"], "lue": jour["lue"] - jour["dans_veTOPAZ"], "coingecko": jour["coingecko"]})
    for x in controles:
        x["ecart_pct"] = abs(x["lue"] / x["coingecko"] - 1) * 100
        if x["ecart_pct"] > lot3.ECART_MAX * 100:
            raise ValueError(f"topaz, {x['date']} : lu {x['lue']:,}, CoinGecko {x['coingecko']:,} ; règle à revoir")
    depart, fin = lignes[debut], c["circulation_fin"]
    facteur = pilote.dilution(depart["circulation"], fin)
    return {"a_propos": "Circulation de Topaz depuis le lancement. Méthode : en-tête de recherche/circulation_lot10.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut, "date_fin": jour_fin, "debut": float(depart["circulation"]), "fin": fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "source_debut": "notre lecture on-chain (lectures_lot10.json)",
            "source_fin": "CoinGecko", "lecture_debut": {k: depart[k] for k in ("offre", "bloques", "circulation")}, "controles_coingecko": controles}


def ecrire(ident, objet):
    (pilote.ICI / f"circulation_{ident}.json").write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{ident} : {objet['debut']:,.0f} ({objet['date_debut']}) → {objet['fin']:,.0f} ; facteur {objet['facteur_dilution']:.4f}")


def main():
    resultats = pilote.lire(pilote.RESULTATS)
    jour_fin = resultats["date_fin"]
    dernier = int(lot3.appel(lot3.ETHEREUM, "eth_blockNumber", []), 16)
    for ident, token in TOKENS.items():
        c = resultats["projets"][ident]["coingecko"]
        controles = [(lot3.lire_controle(token, j, dernier, v), v) for j, v in sorted((RELEVES[ident] | {jour_fin: c["circulation_fin"]}).items())]
        objet = construire(ident, lot3.lire(token, pilote.debut_attendu(c, jour_fin), dernier), lot3.lire(token, jour_fin, dernier), controles)
        ecrire(ident, objet)
    c, lance = resultats["projets"]["topaz"]["coingecko"], pilote.lire(pilote.ICI / "pilote_v3_projets.json")["projets"]["topaz"]["lancement"]["date"]
    lectures = pilote.lire(pilote.ICI / "lectures_lot10.json")["topaz"]
    ecrire("topaz", topaz(lectures, c, pilote.debut_attendu(c, jour_fin, date.fromisoformat(lance)), jour_fin))
    return 0


if __name__ == "__main__":
    sys.exit(main())
