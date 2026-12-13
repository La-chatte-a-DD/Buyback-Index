"""Relevé des jours de Holders Revenue non nul de Meteora, en USD."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen

ICI = Path(__file__).resolve().parent
BASE = "https://api.llama.fi/summary/fees/meteora?dataType="
SOURCES = {"HoldersRevenue": BASE + "dailyHoldersRevenue", "Revenue": BASE + "dailyRevenue"}


def serie(points):
    return {datetime.fromtimestamp(ts, timezone.utc).date(): valeur
            for ts, valeur in points or []}


def releve(fin):
    debut = fin - timedelta(days=364)
    montants, details = {}, {}
    for nom, url in SOURCES.items():
        with urlopen(url, timeout=30) as reponse:
            data = json.load(reponse)
        montants[nom] = serie(data["totalDataChart"])
        details[nom] = serie(data.get("totalDataChartBreakdown"))

    jours, mois = [], {}
    for date, hr in sorted(montants["HoldersRevenue"].items()):
        if not debut <= date <= fin or hr in (None, 0):
            continue
        revenu = montants["Revenue"].get(date)
        jours.append({"date": str(date), "HoldersRevenue": hr, "Revenue": revenu,
                      "detail": {nom: valeurs.get(date) for nom, valeurs in details.items()}})
        total = mois.setdefault(date.strftime("%Y-%m"), {"HoldersRevenue": 0, "Revenue": 0})
        total["HoldersRevenue"] += hr
        if revenu is None:
            total["Revenue"] = None
        elif total["Revenue"] is not None:
            total["Revenue"] += revenu
    return {"debut": str(debut), "fin": str(fin), "sources": SOURCES,
            "jours": jours, "totaux_mensuels": mois}


def detail(donnees):
    return "<br>".join(f"{chaine} / {nom} {valeur}"
                       for chaine, protocoles in sorted((donnees or {}).items())
                       for nom, valeur in sorted(protocoles.items())) or "—"


def markdown(rapport):
    lignes = ["# Meteora", "",
              f"Du {rapport['debut']} au {rapport['fin']} inclus (UTC). Montants en USD.",
              "Les totaux portent sur les seuls jours où Holders Revenue est non nul. "
              "Un tiret indique une donnée absente.", "",
              " · ".join(f"[{nom}]({url})" for nom, url in SOURCES.items()), "",
              "## Totaux mensuels", "", "| Mois | Holders Revenue | Revenue |",
              "|---|---:|---:|"]
    for mois, total in rapport["totaux_mensuels"].items():
        revenu = total["Revenue"]
        lignes.append(f"| {mois} | {total['HoldersRevenue']} | {revenu if revenu is not None else '—'} |")
    lignes.extend(["", "## Jours", "",
                   "| Date | Holders Revenue | Revenue | Détail Holders Revenue | Détail Revenue |",
                   "|---|---:|---:|---|---|"])
    for jour in rapport["jours"]:
        revenu = jour["Revenue"]
        lignes.append(f"| {jour['date']} | {jour['HoldersRevenue']} | "
                      f"{revenu if revenu is not None else '—'} | "
                      f"{detail(jour['detail']['HoldersRevenue'])} | "
                      f"{detail(jour['detail']['Revenue'])} |")
    return "\n".join(lignes) + "\n"


if __name__ == "__main__":
    rapport = releve(datetime.now(timezone.utc).date() - timedelta(days=1))
    ICI.joinpath("meteora_holders_revenue.json").write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    ICI.joinpath("meteora_holders_revenue.md").write_text(markdown(rapport), encoding="utf-8")
