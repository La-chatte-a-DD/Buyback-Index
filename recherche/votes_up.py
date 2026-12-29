"""Part des votes d'up (veUP) exprimée par le projet lui-même, semaine par semaine, lue on-chain.

Les frais des pools stakés d'up vont en entier aux veUP qui votent. Le multisig du projet détient lui aussi
des veUP et vote : ce script mesure sa part des votes à la fin de chaque semaine (le jeudi à 0 h UTC) et la
pondère par les frais de la semaine (Holders Revenue de DefiLlama). C'est une estimation : les frais sont
partagés pool par pool, ici on suppose que la part de votes du projet est la même dans tous les pools.
Cette part est indiquée dans la fiche ; elle n'est pas retirée de la note (même règle que nest et dYdX).

Usage : python recherche/votes_up.py   (écrit votes_up.json)
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

RPC = "https://robinhood.drpc.org"
VEUP = "0x5d321de36f0bf98d92b291280514f3878582b7b6"
VOTER = "0x7f749fdd351c1ceed82d76d7699cb631eb8332a7"
PROJET = "0x0eea30aba3f07abfa20e4b544f55e0f917d9dfd8"
# premiers octets du hachage de la signature des fonctions lues
SOLDE, LISTE = "0x70a08231", "0x8bf9d84c"  # balanceOf(address), ownerToNFTokenIdList(address,uint256)
POIDS, TOTAL = "0x79e93824", "0x96c82e57"  # usedWeights(uint256), totalWeight()
PREMIERE, JOUR = date(2026, 7, 16), timedelta(days=1)


def mot(valeur):
    return (valeur[2:].lower() if isinstance(valeur, str) else format(valeur, "x")).rjust(64, "0")


def part_ponderee(semaines):
    """Somme des (part × frais) ÷ somme des frais."""
    frais = sum(s["frais_usd"] for s in semaines)
    return sum(s["part_projet"] * s["frais_usd"] for s in semaines) / frais


def main():
    fin = date.fromisoformat(pilote.lire(pilote.RESULTATS)["date_fin"])
    frais = {j: v for j, v in pilote.serie(pilote.obtenir(
        "https://api.llama.fi/summary/fees/up?dataType=dailyHoldersRevenue", "up", [])["totalDataChart"]).items()}
    dernier = int(lot3.appel(RPC, "eth_blockNumber", []), 16)
    semaines, jeudi = [], PREMIERE
    while jeudi <= fin + 6 * JOUR:
        instant = int(datetime(jeudi.year, jeudi.month, jeudi.day, tzinfo=timezone.utc).timestamp())
        bloc = lot3.premier_bloc(RPC, instant, dernier) - 20  # juste avant le changement de semaine
        n = lot3.nombre(RPC, VEUP, SOLDE + mot(PROJET), bloc)
        ids = [lot3.nombre(RPC, VEUP, LISTE + mot(PROJET) + mot(i), bloc) for i in range(n)]
        projet = sum(lot3.nombre(RPC, VOTER, POIDS + mot(i), bloc) for i in ids) / lot3.UNITE
        total = lot3.nombre(RPC, VOTER, TOTAL, bloc) / lot3.UNITE
        semaines.append({"fin": jeudi.isoformat(), "bloc": bloc, "votes_projet": projet, "votes_total": total,
                         "part_projet": projet / total, "frais_usd": sum(frais.get(jeudi - i * JOUR, 0) for i in range(1, 8))})
        print(f"{jeudi} : {projet / total:6.1%} des votes, {semaines[-1]['frais_usd']:,.0f} $ de frais")
        jeudi += 7 * JOUR
    objet = {"a_propos": "Part des votes d'up exprimée par le multisig du projet. Méthode : en-tête de recherche/votes_up.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rpc": RPC, "contrat_veUP": VEUP,
             "contrat_Voter": VOTER, "multisig_du_projet": PROJET, "part_ponderee_par_les_frais": part_ponderee(semaines),
             "semaines": semaines}
    (lot3.ICI / "votes_up.json").write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Part du projet, pondérée par les frais : {objet['part_ponderee_par_les_frais']:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
