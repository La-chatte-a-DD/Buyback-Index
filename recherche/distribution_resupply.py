"""Montants réellement versés aux stakers de RSUP (Resupply), lus on-chain (grille E2.1, règle « manuel »).

DefiLlama compte 70 % des frais (la règle annoncée), sans mesurer les versements : 801 883 $ sur la période.
Le contrat de staking, lui, verse des reUSD à un rythme fixé chaque semaine, relevé dans lectures_lot6.json.
Même traitement que pour THORSwap : on compte ce qui est versé, pas la règle annoncée.

Calcul, jour par jour : reUSD versés dans la journée (UTC) × prix du reUSD ce jour-là chez CoinGecko (0 h UTC).
Le reUSD n'a pas toujours valu 1 $ : 0,96 $ en moyenne sur la période. Du 16 au 29/12/2025, que l'API de
CoinGecko ne donne plus, le prix est celui du dernier jour connu (PRIX_AVANT, relevé le 29/12/2026).

Usage : python recherche/distribution_resupply.py   (écrit distribution_resupply.json ; reporter ensuite les
        montants dans pilote_v3_retenu.json, règle « manuel »)
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import lectures_lot6 as lectures
import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_resupply.json"
REUSD = "resupply-usd"  # identifiant CoinGecko
PRIX_AVANT = {"2025-12-16": 0.9898121454894871, "2025-12-20": 0.9892029644590646,
              "2025-12-25": 0.989241456869095, "2025-12-29": 0.9897395981033984}


def prix_du_jour(prix, jour):
    """Prix du jour, ou du dernier jour connu avant lui (4 jours avant au plus)."""
    for recul in range(5):
        if (cle := str(jour - timedelta(recul))) in prix:
            return prix[cle]
    raise ValueError(f"aucun prix du reUSD pour le {jour}")


def jours(releves, prix, fin):
    """[{date, reusd, prix}] pour les 365 jours qui finissent à `fin`."""
    lignes = []
    for n in range(364, -1, -1):
        jour = fin - timedelta(n)
        debut = int(datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc).timestamp())
        lignes.append({"date": str(jour), "reusd": round(lectures.versements_entre(releves, debut, debut + 86400), 2),
                       "prix": round(prix_du_jour(prix, jour), 6)})
    return lignes


def total(lignes, n):
    return sum(x["reusd"] * x["prix"] for x in lignes[-n:])


def main():
    fin = date.fromisoformat(pilote.lire(pilote.RESULTATS)["date_fin"])
    donnees = pilote.obtenir(pilote.url_coingecko(REUSD), f"CoinGecko {REUSD}", anomalies := [], gecko=True)
    if not donnees:
        raise ValueError(f"prix CoinGecko introuvables : {anomalies}")
    prix = PRIX_AVANT | {str(datetime.fromtimestamp(t / 1000, timezone.utc).date()): p for t, p in donnees["prices"]
                         if t % 86_400_000 == 0 and p}
    resupply = json.loads(lectures.FICHIER.read_text(encoding="utf-8"))["resupply"]
    lignes = jours(resupply["releves"], prix, fin)
    objet = {"a_propos": "Versements lus on-chain. Méthode : en-tête de recherche/distribution_resupply.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin),
             **{f"retenu_{n}j": round(total(lignes, n), 2) for n in pilote.DUREES},
             "reusd_365j": round(sum(x["reusd"] for x in lignes), 2), "contrat": resupply["contrat"],
             "releves": "lectures_lot6.json", "jours": lignes}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print({k: v for k, v in objet.items() if k != "jours"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
