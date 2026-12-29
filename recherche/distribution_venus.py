"""Venus : intérêts jamais payés comptés comme revenus par DefiLlama, grille E2.1, règle « manuel ».

DefiLlama compte les intérêts dus par les emprunteurs, payés ou non. Sur l'ancien marché TUSD de Venus (vTUSDOLD, BNB
Chain), ils ne l'ont pas été : le marché n'a plus de liquidités (57 TUSD), 100 % des intérêts vont aux réserves, et le
taux montait avec la dette, jusqu'à 28 % par jour. Venus l'a mis à zéro le 01/10/2026 (tickets 716 et 717 de son dépôt).
La dette dépasse alors 1,3 M TUSD pour environ 40 000 TUSD réellement prêtés : le reste est écrit dans les « réserves »
du contrat, sans argent en face. Rien n'a donc pu être versé aux stakers de XVS.

Montant retiré : les réserves du contrat, lues on-chain (1 TUSD = 1 $), des revenus ; et les 40 % que DefiLlama en
attribue aux stakers, du reversé.
Contrôle : l'écart entre DefiLlama (BNB Chain) et les revenus publiés par Venus pour septembre et octobre 2026 doit
représenter de 90 à 100 % de ces réserves, sinon le script s'arrête.
Limites : une petite partie des réserves (au plus 5 %, soit l'écart de ce contrôle) a pu s'accumuler avant la fenêtre ; la
note changerait d'environ 0,1 point. Sur 90 jours, la part des réserves est estimée : revenus de chaque jour au-dessus du
niveau habituel (médiane du 23 au 28/09/2026), du début de la période au 01/10/2026.

Usage : python recherche/distribution_venus.py   (écrit distribution_venus.json ; reporter ensuite les montants dans
        pilote_v3_retenu.json, règle « manuel » avec revenus_exclus)
"""
import json
import math
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import circulation_lot3 as chaine
import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "distribution_venus.json"
RPC = "https://bsc-rpc.publicnode.com"
MARCHE = "0x08ceb3f4a7ed3500ca0982bcd0fc7816688084c3"  # vTUSDOLD
LECTURES = {"dette": "0x47bd3718", "reserves": "0x8f840ddd", "liquidites": "0x3b1d21a2", "taux_par_bloc": "0xf8f9da28"}
PART_STAKERS = 0.4  # part des revenus d'intérêts de BNB Chain versée aux stakers de XVS
CORRECTIF = date(2026, 10, 1)  # taux mis à zéro
CALME = (date(2026, 9, 23), date(2026, 9, 28))  # jours sans intérêts fictifs notables
PUBLIES = {"2026-09": 146_000, "2026-10": 158_400}  # intérêts + liquidations, bilans mensuels du forum de Venus


def lire_marche():
    return {nom: int(chaine.appel(RPC, "eth_call", [{"to": MARCHE, "data": s}, "latest"]), 16) / 10 ** 18 for nom, s in LECTURES.items()}


def revenus_bnb():
    donnees = pilote.obtenir("https://api.llama.fi/summary/fees/venus?dataType=dailyRevenue", "venus", anomalies := [])
    if not donnees:
        raise ValueError(f"DefiLlama : {anomalies}")
    jours = {}
    for t, chaines in donnees["totalDataChartBreakdown"]:
        v = chaines.get("BSC", 0)
        jours[str(datetime.fromtimestamp(t, timezone.utc).date())] = math.fsum(v.values()) if isinstance(v, dict) else v
    return jours


def part_expliquee(jours, reserves):
    """Écart entre DefiLlama et Venus sur les mois publiés, rapporté aux réserves du marché."""
    ecart = math.fsum(v for j, v in jours.items() if j[:7] in PUBLIES) - sum(PUBLIES.values())
    if not 0.9 <= ecart / reserves <= 1:
        raise ValueError(f"écart de {ecart:,.0f} $ avec Venus, réserves de {reserves:,.0f} TUSD : à revoir")
    return ecart / reserves


def fictifs(jours, reserves, debut):
    """Intérêts fictifs comptés depuis « debut » : tout avant le correctif si la période est longue, sinon estimés par jour."""
    if debut > CORRECTIF:
        return 0
    calme = statistics.median(v for j, v in jours.items() if str(CALME[0]) <= j <= str(CALME[1]))
    if debut < date(2026, 9, 1):
        return reserves
    return min(reserves, math.fsum(max(0, v - calme) for j, v in jours.items() if str(debut) <= j <= str(CORRECTIF)))


def main():
    resultats = json.loads(pilote.RESULTATS.read_text(encoding="utf-8"))
    fin = date.fromisoformat(resultats["date_fin"])
    venus = resultats["projets"]["venus"]["defillama"]["venus"]
    marche, jours = lire_marche(), revenus_bnb()
    if marche["taux_par_bloc"] or marche["liquidites"] > 1000:
        raise ValueError(f"le marché a changé, à revoir : {marche}")
    objet = {"a_propos": "Intérêts jamais payés du marché vTUSDOLD de Venus. Méthode : en-tête de recherche/distribution_venus.py.",
             "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "date_fin": str(fin), "marche": MARCHE,
             "lecture_tusd": {k: round(v, 2) for k, v in marche.items()},
             "ecart_avec_venus_sur_reserves": round(part_expliquee(jours, marche["reserves"]), 4)}
    for n in pilote.DUREES:
        exclus = fictifs(jours, marche["reserves"], fin - timedelta(n - 1))
        objet[f"revenus_exclus_{n}j"] = round(exclus, 2)
        objet[f"exclu_{n}j"] = round(exclus * PART_STAKERS, 2)
        objet[f"retenu_{n}j"] = round(venus["HoldersRevenue"][f"{n}j"]["somme"] - exclus * PART_STAKERS, 2)
    objet["revenus_bnb_par_jour"] = {j: round(v, 2) for j, v in jours.items() if "2026-08-15" <= j <= "2026-10-15"}
    SORTIE.write_text(json.dumps(objet, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in objet.items() if k != "revenus_bnb_par_jour"}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
