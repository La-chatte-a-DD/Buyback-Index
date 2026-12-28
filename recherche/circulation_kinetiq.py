"""Circulation de KNTQ (Kinetiq, HyperEVM) pour le facteur de dilution de la grille E2.1, lue on-chain.

Règle : celle de CoinGecko, soit circulation = offre totale − soldes des cinq portefeuilles qui ont reçu les
parts du projet au lancement (27/11/2025, 12 h 07 UTC) : croissance du protocole, équipe, fondation,
investisseurs et une partie de la liquidité. CoinGecko ne publie pas sa liste : elle est retrouvée ici, et
prouvée par le contrôle ci-dessous. Le nom de chaque portefeuille est déduit du montant reçu, égal à la
répartition annoncée (30 %, 23,5 %, 10 %, 7,5 %, et 2 des 4 % de liquidité).

Pourquoi ne pas garder la série de CoinGecko : son chiffre ne bouge plus après le 27/11/2026, alors que des
KNTQ ont encore quitté ces portefeuilles (21,8 M au 15/12/2026, dont 20 M envoyés le 30/11 à une seule adresse non
identifiée, qui en garde 19,2 M : sans eux, la note serait de 31,1).

Contrôle : le jour de chaque saut de la série CoinGecko (plus de 3 % en un jour), donc juste après une mise à
jour de son chiffre, et les jours de RELEVES, la lecture on-chain doit redonner ce chiffre à 0,05 % près. Le
script s'arrête sinon. CoinGecko met parfois son chiffre à jour en retard : l'écart la veille de chaque saut,
au premier et au dernier jour de la fenêtre est écrit dans le fichier (retards_coingecko), sans bloquer.

Usage : python recherche/circulation_kinetiq.py   (après pilote_v3.py, qui fixe la fenêtre ; écrit
        recherche/circulation_kinetiq.json, puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
from datetime import date, datetime, timezone

import circulation_nest as chaine
import pilote_v3 as pilote

SORTIE = chaine.ICI / "circulation_kinetiq.json"
CONTRAT = "0x000000000000780555bD0BCA3791f89f9542c2d6"
EXCLUS = {  # portefeuilles retirés de la circulation
    "croissance_du_protocole": "0x5bd9e766c0151dcfbc4246e5f8b3193c4beeaae4",
    "equipe": "0x373e0b6b57818ac2bb3a3e55e31128d5f880d90e",
    "fondation": "0xf50ad63714f10f4e96eeabd43d549c8232992b36",
    "investisseurs": "0x9ef3b3a49ee9a2fd28a10f6e9407219e7ceca1a2",
    "liquidite": "0x4664b0453c7c483e2e262ca54351ade71b6be734",
}
SOURCES = ["https://thedefiant.io/news/defi/hyperliquid-based-kinetiq-unveils-kntq-governance-token",
           "https://kinetiq.xyz/docs/kntq", "https://support.coingecko.com/hc/en-us/articles/32294647667865"]
# Autres mises à jour de la circulation de CoinGecko (market cap ÷ prix), relevées le 27/12/2026.
RELEVES = {"2026-01-01": 270000000.0, "2026-05-27": 280476190.5, "2026-08-19": 275476190.5,
           "2026-08-25": 280476190.5, "2026-10-17": 314983794.6, "2026-10-23": 315918523.6,
           "2026-10-31": 319623645.8, "2026-11-07": 321523645.8, "2026-11-20": 324523645.8,
           "2026-11-06": 320523645.8, "2026-11-09": 324023645.8}
UNITE, ECART_MAX = chaine.UNITE, chaine.ECART_MAX


def lire_nombre(donnees, bloc):
    reponse = chaine.appel("eth_call", [{"to": CONTRAT, "data": donnees}, hex(bloc)])
    if len(reponse) != 66:
        raise ValueError(f"bloc {bloc} : réponse inattendue du contrat KNTQ ({reponse[:20]})")
    return int(reponse, 16)


def lire_jour(jour, dernier):
    bloc = chaine.premier_bloc(jour, dernier)
    return {"date": jour, "bloc": bloc, "horodatage": chaine.horodatage(bloc),
            "offre_totale": str(lire_nombre(chaine.TOTAL_SUPPLY, bloc)),
            "exclus": {nom: str(lire_nombre(chaine.BALANCE_OF + a[2:].lower().rjust(64, "0"), bloc))
                       for nom, a in EXCLUS.items()}}


def circulation(lecture):
    if set(lecture["exclus"]) != set(EXCLUS):
        raise ValueError(f"{lecture['date']} : lecture incomplète des portefeuilles exclus")
    valeur = int(lecture["offre_totale"]) - sum(int(v) for v in lecture["exclus"].values())
    if valeur <= 0:
        raise ValueError(f"{lecture['date']} : circulation impossible")
    return valeur / UNITE


def comparer(lecture, publiee):
    lue = circulation(lecture)
    return {"date": lecture["date"], "bloc": lecture["bloc"], "lue": lue, "coingecko": publiee,
            "ecart_pct": abs(lue / publiee - 1) * 100}


def construire(debut, fin, controles, retards=()):
    """debut, fin : lectures. controles, retards : [(lecture, circulation CoinGecko ce jour-là)]."""
    compares = [comparer(lecture, publiee) for lecture, publiee in controles]
    if not compares:
        raise ValueError("aucun jour à comparer à CoinGecko : règle non vérifiée")
    for x in compares:
        if x["ecart_pct"] > ECART_MAX * 100:
            raise ValueError(f"{x['date']} : on-chain {x['lue']:,.0f}, CoinGecko {x['coingecko']:,.0f} ; "
                             "écart de plus de 0,05 %, règle à revoir")
    c_debut, c_fin = circulation(debut), circulation(fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": "Circulation de KNTQ lue on-chain : offre totale − cinq portefeuilles du projet (règle de "
                        "CoinGecko, retrouvée et vérifiée). Méthode : en-tête de recherche/circulation_kinetiq.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "controles_coingecko": compares,
            "retards_coingecko": [comparer(lecture, publiee) for lecture, publiee in retards], "rpc": chaine.RPC, "contrat": CONTRAT, "exclus": EXCLUS,
            "sources": SOURCES}


def main():
    resultats = json.loads((chaine.ICI / "pilote_v3_resultats.json").read_text(encoding="utf-8"))
    c, jour_fin = resultats["projets"]["kinetiq"]["coingecko"], resultats["date_fin"]
    dernier = int(chaine.appel("eth_blockNumber", []), 16)
    debut, fin = lire_jour(pilote.debut_attendu(c, jour_fin), dernier), lire_jour(jour_fin, dernier)
    controles, retards = dict(RELEVES), {debut["date"]: c["circulation_debut"], fin["date"]: c["circulation_fin"]}
    for e in c["evenements"]:
        if e["jours"] == 1:
            controles[e["date"]] = e["apres"]
            retards[str(date.fromisoformat(e["date"]) - pilote.JOUR)] = e["avant"]
    lire = lambda jours: [(lire_jour(j, dernier), v) for j, v in sorted(jours.items())]
    objet = construire(debut, fin, lire({j: v for j, v in controles.items() if debut["date"] <= j <= fin["date"]}),
                       lire(retards))
    SORTIE.write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(objet['controles_coingecko'])} jours comparés, écart maximal {max(x['ecart_pct'] for x in objet['controles_coingecko']):.4f} %")
    print(f"KNTQ : {objet['debut']:,.0f} ({objet['date_debut']}) → {objet['fin']:,.0f} ({objet['date_fin']}) ; "
          f"facteur {objet['facteur_dilution']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
