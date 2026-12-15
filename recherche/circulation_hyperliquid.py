"""Reconstitue la circulation officielle de HYPE au début et à la fin de la fenêtre du pilote E2.1.

Règle de l'API officielle d'Hyperliquid (info, tokenDetails), vérifiée sur la valeur du jour :
circulation = offre totale − soldes des adresses hors circulation − émissions futures.
Adresses hors circulation : équipe (0x43e9…a251), Assistance Fund (0xfefe…fefe), 0x0 et 0xdead.
L'API ne donne que la valeur du jour ; chaque morceau est reconstitué avec ses autres données :
- équipe : exact, à partir de ses opérations (userNonFundingLedgerUpdates) et de ses
  récompenses de staking (delegatorRewards) ;
- Assistance Fund : valeur du compte en dollars (portfolio) ÷ prix du HYPE au même moment
  (candleSnapshot, paire @107, bougie la plus fine disponible), interpolée entre deux points ;
  bornes : même calcul avec le plus haut et le plus bas de la bougie ;
- émissions futures : 428 062 211,29 HYPE à la genèse (adresse 0xdddd…dddd, exact) et valeur du
  jour exacte ; ce qui a été distribué entre deux dates est réparti jour par jour selon le taux
  de récompense observé sur l'adresse de l'équipe (documentation officielle : taux inversement
  proportionnel à la racine du total staké, donc émission du jour proportionnelle à 1 ÷ taux) ;
  bornes : écart avec une répartition égale par jour ;
- offre totale : les burns ne sont pas publiés jour par jour. Ils ne font que baisser la
  circulation ; on compte donc la variation de circulation SANS les burns de la période, ce qui
  est le cas le moins favorable au projet.
Fin de la fenêtre : valeurs officielles exactes archivées chaque jour par notre robot
(archivage/jours, premier relevé le 13/12/2026), ramenées à la date de fin au rythme observé
entre le premier et le dernier relevé.
Le facteur « prudent » prend les bornes les moins favorables (prix au plus haut ou au plus bas
de la bougie, émissions au plus haut, rythme de l'Assistance Fund à 100 % près).

Sortie : recherche/circulation_hyperliquid.json (format décrit dans construire()).
Usage : python recherche/circulation_hyperliquid.py
Réseau : api.hyperliquid.xyz seulement. Lit aussi archivage/jours (valeurs officielles archivées).
"""
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
SORTIE = ICI / "circulation_hyperliquid.json"
API = "https://api.hyperliquid.xyz/info"
JETON = "0x0d01dc56dcaaca66ad901c959b4011ec"
EQUIPE = "0x43e9abea1910387c4292bca4b94de81462f8a251"
FONDS = "0xfefefefefefefefefefefefefefefefefefefefe"
EMISSIONS = "0xdddddddddddddddddddddddddddddddddddddddd"
PAIRE = "@107"
INTERVALLES = (("1m", 60), ("5m", 300), ("15m", 900), ("1h", 3600), ("2h", 7200), ("4h", 14400))
MAX_BOUGIES = 5000
JOUR_MS = 86_400_000


def ms(jour):
    """Minuit UTC du jour AAAA-MM-JJ, en millisecondes."""
    return int(datetime.fromisoformat(jour).replace(tzinfo=timezone.utc).timestamp() * 1000)


def appel(corps, essais=4):
    for essai in range(essais):
        try:
            requete = Request(API, data=json.dumps(corps).encode(), headers={"Content-Type": "application/json"})
            with urlopen(requete, timeout=120) as reponse:
                return json.load(reponse)
        except HTTPError as erreur:
            if erreur.code != 429 or essai == essais - 1:
                raise
            time.sleep(5 * (essai + 1))


def operations(adresse, depuis_ms):
    """Toutes les opérations hors funding d'une adresse (l'API en renvoie 2000 au plus par appel)."""
    tout, debut = [], depuis_ms
    while True:
        lot = appel({"type": "userNonFundingLedgerUpdates", "user": adresse, "startTime": debut})
        tout += [o for o in lot if o not in tout]
        if len(lot) < 2000:
            return sorted(tout, key=lambda o: o["time"])
        debut = lot[-1]["time"]


def mouvements_equipe(ops, recompenses, adresse=EQUIPE):
    """Liste (instant, variation du solde total en HYPE) : genèse, envois, réceptions, récompenses.
    Les passages entre compte spot et staking ne changent pas le solde total."""
    adresse = adresse.lower()
    liste = []
    for o in ops:
        d, t = o["delta"], o["time"]
        if d.get("token") != "HYPE":
            continue
        if d["type"] == "spotGenesis":
            liste.append((t, float(d["amount"])))
        elif d["type"] in ("spotTransfer", "send"):
            source, cible = d["user"].lower(), d["destination"].lower()
            frais = float(d.get("fee", 0)) if d.get("feeToken") == "HYPE" else 0.0
            if source == adresse and cible != adresse:
                liste.append((t, -float(d["amount"]) - frais))
            elif cible == adresse and source != adresse:
                liste.append((t, float(d["amount"])))
    liste += [(r["time"], float(r["totalAmount"])) for r in recompenses]
    return sorted(liste)


def solde(mouvements, instant):
    return sum(v for t, v in mouvements if t < instant)


def prix_bougie(bougies, instant):
    """Prix au moment voulu (interpolé entre ouverture et clôture) et bornes basse et haute."""
    for b in bougies:
        if b["t"] <= instant <= b["T"]:
            part = (instant - b["t"]) / (b["T"] - b["t"])
            o, c = float(b["o"]), float(b["c"])
            return o + (c - o) * part, float(b["l"]), float(b["h"])
    return None


def hype_du_fonds(points, bougies_par_intervalle, instant):
    """HYPE de l'Assistance Fund à un instant : interpolation entre les deux points de valeur
    qui l'encadrent. Renvoie (estimation, minimum, maximum)."""
    avant = max((p for p in points if p[0] <= instant), default=None, key=lambda p: p[0])
    apres = min((p for p in points if p[0] >= instant), default=None, key=lambda p: p[0])
    if avant is None or apres is None:
        raise ValueError("instant hors de l'historique de valeur de l'Assistance Fund")

    def au_point(p):
        for bougies in bougies_par_intervalle:
            prix = prix_bougie(bougies, p[0])
            if prix:
                valeur = float(p[1])
                return valeur / prix[0], valeur / prix[2], valeur / prix[1]
        raise ValueError("pas de prix pour un point de valeur")

    a, b = au_point(avant), au_point(apres)
    part = 0 if apres[0] == avant[0] else (instant - avant[0]) / (apres[0] - avant[0])
    return tuple(x + (y - x) * part for x, y in zip(a, b))


def emissions_par_jour(recompenses, mouvements, total_emis):
    """Émission de chaque jour de récompenses, proportionnelle à 1 ÷ taux observé de l'équipe,
    calée pour que la somme égale le total réellement émis depuis la genèse."""
    jours = []
    for r in sorted(recompenses, key=lambda r: r["time"]):
        stake = solde(mouvements, r["time"] - 1)
        montant = float(r["totalAmount"])
        if stake > 0 and montant > 0:
            jours.append((r["time"], stake / montant))
    echelle = total_emis / sum(inverse for _, inverse in jours)
    return [(t, inverse * echelle) for t, inverse in jours]


def emis_entre(jours, debut, fin):
    """Émissions entre deux instants : (modèle, minimum, maximum). Une récompense versée à
    l'instant t couvre le jour qui précède ; on en garde la part qui tombe entre debut et fin.
    Bornes : écart avec une répartition égale entre tous les jours."""
    def part(t):
        return max(0, min(fin, t) - max(debut, t - JOUR_MS)) / JOUR_MS

    modele = sum(v * part(t) for t, v in jours)
    egal = sum(v for _, v in jours) / len(jours) * sum(part(t) for t, _ in jours)
    ecart = abs(modele - egal)
    return modele, modele - ecart, modele + ecart


def a_la_date(releves, cle, instant):
    """Valeur officielle ramenée à un instant un peu antérieur aux relevés archivés, au rythme
    observé entre le premier et le dernier relevé (quelques dizaines d'heures)."""
    premier, dernier = releves[0], releves[-1]
    rythme = (dernier[cle] - premier[cle]) / (dernier["instant"] - premier["instant"])
    return premier[cle] - rythme * (premier["instant"] - instant), abs(rythme * (premier["instant"] - instant))


def construire(debut, fin, details, releves):
    """details : réponses de l'API (voir telecharger) ; releves : valeurs officielles archivées
    après la fin de la fenêtre (archivage/jours), au moins deux."""
    if len(releves) < 2:
        raise ValueError("il faut au moins deux relevés officiels archivés après la fin de la fenêtre")
    mouvements = mouvements_equipe(details["operations_equipe"], details["recompenses_equipe"])
    t0, t1 = ms(debut), ms(fin)
    td = details["tokenDetails"]
    hors = {a.lower(): float(v) for a, v in td["nonCirculatingUserBalances"]}
    genese = [float(o["delta"]["amount"]) for o in details["operations_emissions"]
              if o["delta"]["type"] == "spotGenesis" and o["delta"].get("token") == "HYPE"]
    if len(genese) != 1:
        raise ValueError("émissions futures : montant de genèse introuvable")
    jours = emissions_par_jour(details["recompenses_equipe"], mouvements,
                               genese[0] - float(td["futureEmissions"]))
    # Fin de la fenêtre : relevés officiels exacts, ramenés à la date de fin.
    fin_circulation, _ = a_la_date(releves, "circulation", t1)
    fonds_fin, ecart_fonds = a_la_date(releves, "fonds", t1)
    # Début : Assistance Fund estimé par sa valeur en dollars ; équipe exacte ; émissions modélisées.
    fonds_debut = hype_du_fonds(details["valeur_fonds"], details["bougies"], t0)
    equipe = solde(mouvements, t1) - solde(mouvements, t0)
    emis = emis_entre(jours, t0, t1)
    # Variation de la circulation SANS les burns (qui ne font que la baisser) :
    # − variation de l'équipe − variation de l'Assistance Fund + émissions versées.
    estimation = -equipe - (fonds_fin - fonds_debut[0]) + emis[0]
    maximum = -equipe - (fonds_fin - ecart_fonds - fonds_debut[2]) + emis[2]
    debut_estime, debut_prudent = fin_circulation - estimation, fin_circulation - maximum
    return {
        "a_propos": "Circulation officielle de HYPE reconstituée avec l'API d'Hyperliquid, sans les "
                    "burns de la période (cas le moins favorable). Méthode : en-tête de "
                    "recherche/circulation_hyperliquid.py.",
        "calcule_le": details["heure"],
        "date_debut": debut,
        "date_fin": fin,
        "debut": debut_estime,
        "fin": fin_circulation,
        "facteur_dilution": min(1, debut_estime / fin_circulation),
        "facteur_dilution_prudent": min(1, debut_prudent / fin_circulation),
        "variation_fenetre": {"equipe": equipe, "assistance_fund": [fonds_fin - fonds_debut[0],
                              fonds_fin - ecart_fonds - fonds_debut[2]], "emissions": list(emis),
                              "estimation": estimation, "maximum": maximum,
                              "ordre": "estimation, puis cas le moins favorable"},
        "assistance_fund_debut": list(fonds_debut),
        "releves_officiels": [r["source"] for r in releves],
        "controles": {
            "regle_api": {"circulation_api": float(td["circulatingSupply"]),
                          "offre_moins_exclus_moins_emissions": float(td["totalSupply"]) - sum(hors.values())
                          - float(td["futureEmissions"])},
            "equipe_aujourdhui": {"api": hors.get(EQUIPE), "reconstitue": solde(mouvements, 10 ** 15)},
            "emissions_futures": {"genese": genese[0], "aujourdhui": float(td["futureEmissions"])},
        },
    }


def releves_apres(fin):
    """Valeurs officielles archivées (archivage/jours) après la fin de la fenêtre."""
    releves = []
    for chemin in sorted((RACINE / "archivage" / "jours").glob("*.json")):
        if chemin.stem <= fin:
            continue
        for f in json.loads(chemin.read_text(encoding="utf-8"))["fiches"]:
            v = f.get("tokenDetails") if f["id"] == "hyperliquid" else None
            if v and v.get("valeur"):
                hors = {a.lower(): float(s) for a, s in v["valeur"]["nonCirculatingUserBalances"]}
                releves.append({"instant": int(datetime.fromisoformat(v["heure"]).timestamp() * 1000),
                                "circulation": float(v["valeur"]["circulatingSupply"]),
                                "fonds": hors[FONDS],
                                "source": f"archivage/jours/{chemin.name} ({v['heure'][:16]} UTC)"})
    return releves


def telecharger(debut):
    maintenant = int(time.time() * 1000)
    details = {"heure": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    details["tokenDetails"] = appel({"type": "tokenDetails", "tokenId": JETON})
    details["tokenDetails"].pop("genesis", None)
    details["operations_equipe"] = operations(EQUIPE, ms("2024-11-01"))
    details["recompenses_equipe"] = appel({"type": "delegatorRewards", "user": EQUIPE})
    details["operations_emissions"] = operations(EMISSIONS, ms("2024-11-01"))
    portefeuille = dict(appel({"type": "portfolio", "user": FONDS}))
    points = {}
    for periode in ("allTime", "month", "week", "day"):
        for t, v in portefeuille[periode]["accountValueHistory"]:
            points[t] = v
    details["valeur_fonds"] = sorted(points.items())
    details["bougies"] = []
    for nom, secondes in INTERVALLES:
        depart = max(ms(debut) - 30 * JOUR_MS, maintenant - MAX_BOUGIES * secondes * 1000)
        details["bougies"].append(appel({"type": "candleSnapshot", "req": {
            "coin": PAIRE, "interval": nom, "startTime": depart, "endTime": maintenant}}))
    return details


def main(arguments):
    resultats = json.loads((ICI / "pilote_v3_resultats.json").read_text(encoding="utf-8"))
    hl = resultats["projets"]["hyperliquid"]["coingecko"]
    debut, fin = hl["date_debut_utilisee"], resultats["date_fin"]
    objet = construire(debut, fin, telecharger(debut), releves_apres(fin))
    SORTIE.write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    v = objet["variation_fenetre"]
    print(f"circulation officielle : {objet['debut']:,.0f} HYPE le {debut} → {objet['fin']:,.0f} le {fin}")
    print(f"variation sans les burns : {v['estimation']:,.0f} (au plus {v['maximum']:,.0f})")
    print(f"facteur de dilution : {objet['facteur_dilution']} (prudent : {objet['facteur_dilution_prudent']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
