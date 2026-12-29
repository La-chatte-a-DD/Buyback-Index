"""Contrôles on-chain du lot 6 : achats d'ORCA versés aux stakers et reUSD versés aux stakers de RSUP.

Relit les relevés hebdomadaires enregistrés dans lectures_lot6.json (aucune requête réseau) et refait les
totaux cités dans les notes. Pour Orca, c'est un contrôle : la note utilise
le montant de DefiLlama. Pour Resupply, la note utilise ces versements (voir distribution_resupply.py).

- Orca : chaque semaine (sauf celle du 21/04/2026), taux d'échange ORCA ÷ xORCA lu dans une mise en staking (transaction Solana citée par
  son heure) et solde du coffre. ORCA achetés pour les stakers entre deux relevés = xORCA existants (solde du
  coffre ÷ taux, moyenne des deux relevés) × hausse du taux. C'est une approximation : les ORCA en attente de
  retrait sont encore dans le coffre, ce qui grossit le total de quelques %. Montant en dollars : au prix moyen
  de CoinGecko entre les deux relevés.
- Resupply : chaque semaine, rythme de versement (rewardRate) du contrat de staking en reUSD, lu dans
  rewardData(reUSD), multiplié par 7 jours ; offre créée, RSUP pas encore débloqués, RSUP stakés, et aux deux
  bouts RSUP stakés sans retrait possible par Convex et Yearn.
- autres_lectures : soldes lus une seule fois et cités dans les fiches d'Orca, Bankr et Hookit.

Usage : python recherche/lectures_lot6.py
"""
import json
import sys
from pathlib import Path

FICHIER = Path(__file__).resolve().parent / "lectures_lot6.json"
SEMAINE = 604800
FENETRE = (1765843200, 1797379200)  # du 16/12/2025 au 15/12/2026 inclus (0 h UTC le 16/12/2026)


def achats_orca(releves):
    """(ORCA, dollars) achetés entre le premier et le dernier relevé."""
    orca = dollars = 0
    for a, b in zip(releves, releves[1:]):
        achete = (a["coffre"] / a["taux"] + b["coffre"] / b["taux"]) / 2 * (b["taux"] - a["taux"])
        orca, dollars = orca + achete, dollars + achete * a["prix_moyen_jusqu_au_suivant"]
    return orca, dollars


def versements_resupply(releves):
    if len({x["fin_de_periode"] for x in releves}) != len(releves):
        raise ValueError("une même semaine est comptée deux fois")
    return sum(x["rythme_par_seconde"] * SEMAINE for x in releves)


def versements_entre(releves, debut, fin):
    """reUSD versés entre deux instants (secondes UTC) : chaque période dure 7 jours, à rythme constant."""
    return sum(x["rythme_par_seconde"] * max(0, min(x["fin_de_periode"], fin) - max(x["fin_de_periode"] - SEMAINE, debut))
               for x in releves)


def circulation_resupply(x):
    return x["offre_totale"] - x["pas_encore_debloques"] - x["stakes_convex"] - x["stakes_yearn"]


def main():
    d = json.loads(FICHIER.read_text(encoding="utf-8"))
    orca, dollars = achats_orca(d["orca"]["releves"])
    print(f"Orca : environ {orca:,.0f} ORCA achetés pour les stakers, soit {dollars:,.0f} $")
    r = d["resupply"]
    print(f"Resupply : {versements_resupply(r['releves']):,.0f} reUSD en {len(r['releves'])} semaines, dont "
          f"{versements_entre(r['releves'], *FENETRE):,.0f} pendant la période mesurée ; circulation "
          f"{circulation_resupply(r['circulation'][0]):,.0f} → {circulation_resupply(r['circulation'][1]):,.0f} RSUP")
    return 0


if __name__ == "__main__":
    sys.exit(main())
