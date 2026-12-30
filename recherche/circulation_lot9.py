"""Circulation de KITTEN (Kittenswap) et SHADOW (Shadow Exchange) pour le facteur de dilution de la grille E2.1, lue
on-chain au début et à la fin de la fenêtre. Pour BLACK (Blackhole) : circulation_blackhole.py.

Règle : celle que CoinGecko applique, la même au début et à la fin : offre totale − tokens détenus par le contrat de
blocage (veKITTEN) ou de conversion (xSHADOW).

Contrôle : la règle doit redonner le chiffre de CoinGecko (écart d'au plus 0,1 %) le dernier jour de la fenêtre, et chaque
jour où sa série varie de plus de 3 % ainsi que la veille ; à 0 h UTC ou, s'il a relevé son chiffre plus tôt, 30 minutes à
12 heures avant (circulation_lot3.py). Le 11/02/2026, au milieu d'une anomalie commune à plusieurs tokens (sauts_communs.json),
il a publié le chiffre du lendemain : une lecture 25 heures plus tard est donc aussi essayée (recul négatif). Certains jours (de janvier à mars et en juin 2026), CoinGecko a affiché à la place
l'offre totale, tokens bloqués compris : ces jours sont reconnus en comparant son chiffre à l'offre totale lue le même jour
(même tolérance) et marqués « offre_totale_affichee ». Tout autre écart arrête le script, sauf les jours de EXCEPTIONS, publiés
avec leur écart.

Usage : python recherche/circulation_lot9.py [identifiants]   (après pilote_v3.py, qui fixe la fenêtre ; environ
        10 minutes ; écrit circulation_<identifiant>.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

ICI = lot3.ICI
SONIC = "https://sonic-rpc.publicnode.com"
TOKENS = {
    "kittenswap": {"rpc": lot3.HYPEREVM, "contrat": "0x618275f8efe54c2afa87bfb9f210a52f0ff89364",
                   "exclus": {"contrat_veKITTEN": "0x29d3a21ff35a519e00cf6d272f2ad897b109bd84"},
                   "source": "https://docs.kittenswap.finance/tokenomics/deployed-contracts.md"},
    "shadow-exchange": {"rpc": SONIC, "contrat": "0x3333b97138d4b086720b5ae8a7844b1345a33333",
                        "exclus": {"contrat_xSHADOW": "0x5050bc082FF4A74Fb6B0B04385dEfdDB114b2424"},
                        "source": "https://docs.shadow.so/pages/contract-addresses"},
}
RECULS = lot3.RECULS + (-90000,)  # secondes avant 0 h UTC ; -90000 = le lendemain à 1 h
EXCEPTIONS = {}  # {identifiant: {jour, ...}} : écart non expliqué, publié


def ecart_total(lecture, publiee):
    return abs(int(lecture["offre_totale"]) / lot3.UNITE / publiee - 1)


def controle(ident, lecture, publiee):
    """Une ligne de contrôle ; ValueError si CoinGecko ne montre ni la circulation lue ni l'offre totale lue."""
    ecart, total = lot3.ecart(lecture, publiee), ecart_total(lecture, publiee)
    affiche_total = ecart > lot3.ECART_MAX and total <= lot3.ECART_MAX
    exception = ecart > lot3.ECART_MAX and not affiche_total and lecture["date"] in EXCEPTIONS.get(ident, ())
    if ecart > lot3.ECART_MAX and not affiche_total and not exception:
        raise ValueError(f"{ident}, {lecture['date']} : lu {lot3.circulation(lecture):,.0f} (offre totale "
                         f"{int(lecture['offre_totale']) / lot3.UNITE:,.0f}), CoinGecko {publiee:,.0f} ; règle à revoir")
    return {"date": lecture["date"], "bloc": lecture["bloc"], "recul_secondes": lecture["recul_secondes"],
            "offre_totale": lecture["offre_totale"], "lue": lot3.circulation(lecture), "coingecko": publiee,
            "ecart_pct": (total if affiche_total else ecart) * 100, "offre_totale_affichee": affiche_total, "exception": exception}


def lire_controle(token, jour, dernier, publiee):
    """Lecture la plus proche du chiffre de CoinGecko (circulation, sinon offre totale), de 0 h à 12 h avant, sinon le lendemain."""
    proche = lambda x: min(lot3.ecart(x, publiee), ecart_total(x, publiee))
    meilleure = None
    for recul in RECULS:
        lecture = lot3.lire(token, jour, dernier, recul)
        if meilleure is None or proche(lecture) < proche(meilleure):
            meilleure = lecture
        if proche(meilleure) <= lot3.ECART_MAX / 2:
            break
    return meilleure


def construire(ident, debut, fin, controles):
    """debut, fin : lectures ; controles : [(lecture, circulation CoinGecko)], dont le dernier jour de la fenêtre."""
    token = TOKENS[ident]
    if any(set(x["exclus"]) != set(token["exclus"]) for x in (debut, fin)):
        raise ValueError(f"{ident} : lecture incomplète des soldes exclus")
    lignes = [controle(ident, l, v) for l, v in controles]
    if not any(x["date"] == fin["date"] and not x["offre_totale_affichee"] and not x["exception"] for x in lignes):
        raise ValueError(f"{ident} : règle non vérifiée contre CoinGecko à la fin de la fenêtre")
    c_debut, c_fin = lot3.circulation(debut), lot3.circulation(fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": f"Circulation de {ident} lue on-chain. Méthode : en-tête de recherche/circulation_lot9.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "controles_coingecko": lignes, **token}


def main():
    resultats = pilote.lire(pilote.RESULTATS)
    jour_fin = resultats["date_fin"]
    demandes = sys.argv[1:] or list(TOKENS)
    if set(demandes) - set(TOKENS):
        raise ValueError(f"identifiants inconnus : {sorted(set(demandes) - set(TOKENS))}")
    for ident in demandes:
        token, c = TOKENS[ident], resultats["projets"][ident]["coingecko"]
        dernier = int(lot3.appel(token["rpc"], "eth_blockNumber", []), 16)
        publiees = {jour_fin: c["circulation_fin"]}
        for e in c["evenements"]:
            if e["jours"] == 1:
                publiees[str(date.fromisoformat(e["date"]) - pilote.JOUR)] = e["avant"]
                publiees[e["date"]] = e["apres"]
        jours = sorted(publiees)
        with ThreadPoolExecutor(6) as groupe:
            lectures = list(groupe.map(lambda j: lire_controle(token, j, dernier, publiees[j]), jours))
        objet = construire(ident, lot3.lire(token, pilote.debut_attendu(c, jour_fin), dernier),
                           lot3.lire(token, jour_fin, dernier), [(l, publiees[l["date"]]) for l in lectures])
        (ICI / f"circulation_{ident}.json").write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n",
                                                       encoding="utf-8", newline="\n")
        lignes = objet["controles_coingecko"]
        print(f"{ident} : {objet['debut']:,.0f} ({objet['date_debut']}) → {objet['fin']:,.0f} ; facteur "
              f"{objet['facteur_dilution']:.4f} ; {len(lignes)} jours contrôlés, dont "
              f"{sum(x['offre_totale_affichee'] for x in lignes)} où CoinGecko affiche l'offre totale ; écart maximal "
              f"{max(x['ecart_pct'] for x in lignes if not x['exception']):.3f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
