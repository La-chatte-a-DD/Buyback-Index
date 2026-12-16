"""Reconstitue la circulation officielle de HYPE au début et à la fin de la fenêtre du pilote E2.1.

Règle de l'API officielle d'Hyperliquid (info, tokenDetails), vérifiée sur la valeur du jour :
circulation = offre totale − soldes des adresses hors circulation − émissions futures.
Adresses hors circulation : équipe (0x43e9…a251), Assistance Fund (0xfefe…fefe), 0x0 et 0xdead.
L'API ne donne que la valeur du jour ; chaque morceau est reconstitué avec ses autres données :
- équipe : exact, à partir de ses opérations (userNonFundingLedgerUpdates), de ses achats et
  ventes de HYPE au comptant (userFillsByTime) et de ses récompenses de staking
  (delegatorRewards). Contrôle : le solde reconstitué doit égaler celui de l'API aujourd'hui ;
- Assistance Fund : valeur du compte en dollars (portfolio) ÷ prix du HYPE au même moment
  (candleSnapshot, paire @107, bougie la plus fine disponible), interpolée entre deux points ;
  bornes : même calcul avec le plus haut et le plus bas de la bougie ;
- émissions futures : 428 062 211,29 HYPE à la genèse (adresse 0xdddd…dddd, exact) et valeur du
  jour exacte. Ce qui a été distribué entre deux dates est réparti jour par jour. Documentation
  officielle du staking : le taux de récompense est inversement proportionnel à la racine du
  total staké, donc l'émission du jour est proportionnelle à 1 ÷ taux. Le taux est mesuré sur
  l'équipe : récompenses de délégation ÷ HYPE réellement délégués ce jour-là (delegatorHistory),
  ramené au taux avant commission avec la commission de chaque validateur (validatorSummaries).
  La commission ne change pas ce que verse la réserve : la réserve verse le même taux sur tous
  les HYPE stakés et chaque validateur prend sa commission sur la part de ses délégateurs. Elle
  sert seulement à retrouver ce que la réserve a versé à partir de ce que l'équipe a reçu
  (exemple : 97 HYPE reçus chez un validateur à 3 % = 100 HYPE versés par la réserve).
  Contrôles : le stake délégué reconstitué doit égaler celui de l'API aujourd'hui, et le modèle,
  calé sur le total staké d'aujourd'hui, doit retrouver le total réellement émis (à 3 % près).
  Bornes : l'API ne donne que les commissions d'aujourd'hui, on ne sait donc pas exactement
  comment lire les récompenses passées. On refait le calcul avec les deux lectures extrêmes :
  commissions nulles dans la fenêtre et au plus haut (la plus haute commission des validateurs
  de l'équipe aujourd'hui) en dehors, ce qui donne l'estimation la plus haute des émissions de
  la fenêtre, puis l'inverse ;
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
from datetime import datetime, timezone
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
UNITE_STAKE = 100_000_000  # validatorSummaries donne le stake en cent-millionièmes de HYPE
TOLERANCE_HYPE = 0.001  # écart admis entre une valeur reconstituée et celle de l'API
TOLERANCE_MODELE = 0.03  # écart relatif admis entre le total émis prédit et le total réel
MIN_LIMITE_API = 500  # plus petite limite d'éléments par appel indiquée par la documentation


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


def historique(corps, depuis_ms):
    """Tous les éléments d'une requête à plage de temps (opérations, exécutions d'ordres). L'API
    en renvoie un nombre limité par appel (500 ou 2000 selon la requête) : on repart de l'instant
    du dernier élément reçu et on s'arrête seulement quand un appel n'apporte plus rien de
    nouveau, quelle que soit la limite.
    Cas impossible à paginer : un lot plein (au moins 500 éléments, autant que le plus gros lot
    reçu) dont tous les éléments sont du même instant et déjà vus. La limite tombe alors au
    milieu d'un même instant et startTime ne permet pas de demander la suite : arrêt."""
    tout, vus, debut, plus_gros = [], set(), depuis_ms, 0
    while True:
        lot = appel({**corps, "startTime": debut})
        plus_gros = max(plus_gros, len(lot))
        nouveaux = []
        for o in lot:
            cle = json.dumps(o, sort_keys=True)
            if cle not in vus:
                vus.add(cle)
                nouveaux.append(o)
        if not nouveaux:
            if len(lot) >= MIN_LIMITE_API and len(lot) == plus_gros and all(o["time"] == debut for o in lot):
                raise ValueError(f"{corps.get('type')} : plus de {len(lot)} éléments au même instant ({debut}), "
                                 "suite impossible à demander : à traiter à la main")
            return sorted(tout, key=lambda o: o["time"])
        tout += nouveaux
        debut = max(o["time"] for o in lot)


def recompenses_de_delegation(recompenses):
    """Récompenses de staking de l'équipe, triées, une par jour sans trou. L'API distingue les
    récompenses de délégation et de commission (réservées aux validateurs) : une autre source
    que la délégation n'est pas prévue pour l'équipe, d'où un arrêt pour la traiter à la main.
    Une liste vide est aussi un arrêt. Des jours manquants au début ou à la fin ne laissent pas
    de trou : ils sont détectés par construire(), car le solde et le stake délégué reconstitués
    ne seraient plus égaux à ceux de l'API (les récompenses y sont comptées)."""
    if not recompenses:
        raise ValueError("aucune récompense de staking reçue de l'API pour l'équipe")
    autres = sorted({str(r.get("source")) for r in recompenses} - {"delegation"})
    if autres:
        raise ValueError(f"récompenses de source inattendue ({', '.join(autres)}) : à traiter à la main")
    liste = sorted(recompenses, key=lambda r: r["time"])
    for a, b in zip(liste, liste[1:]):
        if abs(b["time"] - a["time"] - JOUR_MS) > JOUR_MS // 24:
            raise ValueError(f"récompenses : trou ou doublon entre {a['time']} et {b['time']}")
    return liste


def mouvements_equipe(ops, executions, recompenses, paires, adresse=EQUIPE):
    """Liste (instant, variation du solde total en HYPE) : genèse, envois, réceptions, achats et
    ventes au comptant, récompenses. Les passages entre compte spot et staking ne changent pas
    le solde total. paires : {nom de la paire au comptant : (jeton de base, jeton de cotation)} ;
    les exécutions hors de ces paires (contrats perpétuels, réglés en USDC) sont ignorées."""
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
    for f in executions:
        base, cotation = paires.get(f["coin"], (None, None))
        taille, prix, achat = float(f["sz"]), float(f["px"]), f["side"] == "B"
        if base == "HYPE":
            liste.append((f["time"], taille if achat else -taille))
        elif cotation == "HYPE":
            liste.append((f["time"], -taille * prix if achat else taille * prix))
        if (base == "HYPE" or cotation == "HYPE") and f.get("feeToken") == "HYPE":
            liste.append((f["time"], -float(f["fee"])))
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


def stake_par_jour(historique_delegation, recompenses, commissions):
    """Pour chaque récompense (versée à l'instant t pour le jour qui précède) :
    (t, montant, HYPE délégués en moyenne sur ce jour, commission moyenne de leurs validateurs,
    pondérée par les HYPE délégués). Les récompenses sont redéléguées automatiquement
    (documentation) : on les ajoute à chaque délégation au prorata de ce qu'elle rapporte.
    Renvoie aussi le total délégué après la dernière opération, à comparer avec l'API."""
    evenements = []
    for h in historique_delegation:
        d = h["delta"].get("delegate")
        if d:
            montant = float(d["amount"])
            evenements.append((h["time"], 0, d["validator"].lower(), -montant if d["isUndelegate"] else montant))
    inconnus = sorted({e[2] for e in evenements} - set(commissions))
    if inconnus:
        raise ValueError(f"commission inconnue pour les validateurs {inconnus}")
    evenements += [(r["time"], 1, None, float(r["totalAmount"])) for r in recompenses]
    evenements.sort(key=lambda e: (e[0], e[1]))
    delegue, jours = {}, []
    precedent, surface, surface_commission = None, 0.0, 0.0
    for t, genre, validateur, montant in evenements:
        if precedent is not None:
            surface += sum(delegue.values()) * (t - precedent)
            surface_commission += sum(v * commissions[k] for k, v in delegue.items()) * (t - precedent)
        precedent = t
        if genre == 0:
            delegue[validateur] = delegue.get(validateur, 0.0) + montant
            continue
        jours.append((t, montant, surface / JOUR_MS, surface_commission / surface if surface else 0.0))
        surface = surface_commission = 0.0
        poids = {k: v * (1 - commissions[k]) for k, v in delegue.items() if v > 0}
        if poids:
            somme = sum(poids.values())
            for k, p in poids.items():
                delegue[k] += montant * p / somme
    return jours, sum(delegue.values())


def emissions_par_jour(jours, total_emis, commission=None):
    """Émission de chaque jour, proportionnelle à 1 ÷ taux avant commission de l'équipe
    (récompense ÷ (HYPE délégués × (1 − commission))), calée pour que la somme égale le total
    réellement émis depuis la genèse. commission : fonction (instant, commission d'aujourd'hui)
    qui donne la commission supposée ; par défaut, les commissions d'aujourd'hui."""
    poids = []
    for t, montant, stake, c in jours:
        if stake > 0 and montant > 0:
            c = c if commission is None else commission(t, c)
            poids.append((t, stake * (1 - c) / montant))
    echelle = total_emis / sum(p for _, p in poids)
    return [(t, p * echelle) for t, p in poids]


def emis_entre(jours, debut, fin):
    """Émissions entre deux instants. Une émission datée de t couvre le jour qui précède ; on en
    garde la part qui tombe entre debut et fin."""
    return sum(v * max(0, min(fin, t) - max(debut, t - JOUR_MS)) / JOUR_MS for t, v in jours)


def emissions_fenetre(jours, total_emis, debut, fin, commission_max):
    """(modèle, minimum, maximum) des émissions entre debut et fin. Les commissions passées des
    validateurs sont inconnues : les bornes prennent les deux lectures extrêmes des récompenses
    de l'équipe, commissions nulles dans la fenêtre et à commission_max en dehors (estimation la
    plus haute des émissions de la fenêtre), puis l'inverse."""
    def cas(dedans, dehors):
        return lambda t, c: dedans if debut <= t - JOUR_MS / 2 <= fin else dehors

    valeurs = [emis_entre(emissions_par_jour(jours, total_emis, f), debut, fin)
               for f in (None, cas(0.0, commission_max), cas(commission_max, 0.0))]
    return valeurs[0], min(valeurs), max(valeurs)


def controle_modele(jours, total_emis, stake_total):
    """Le modèle, calé sur le total staké d'aujourd'hui, retrouve-t-il le total réellement émis ?
    Taux avant commission du dernier jour et total staké donnent la constante de la formule
    (taux × racine du total staké) ; l'émission de chaque jour en découle.
    Renvoie (total prédit, écart relatif avec le total réel)."""
    taux = [montant / (stake * (1 - c)) * 365 for _, montant, stake, c in jours if stake > 0 and montant > 0]
    constante_carree = stake_total * taux[-1] ** 2
    predit = sum(constante_carree / (x * 365) for x in taux)
    return predit, predit / total_emis - 1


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
    recompenses = recompenses_de_delegation(details["recompenses_equipe"])
    paires = {nom: tuple(jetons) for nom, jetons in details["paires"].items()}
    mouvements = mouvements_equipe(details["operations_equipe"], details["executions_equipe"], recompenses, paires)
    t0, t1 = ms(debut), ms(fin)
    td = details["tokenDetails"]
    hors = {a.lower(): float(v) for a, v in td["nonCirculatingUserBalances"]}
    equipe_api, equipe_reconstituee = hors.get(EQUIPE), solde(mouvements, 10 ** 15)
    if equipe_api is None or abs(equipe_api - equipe_reconstituee) > TOLERANCE_HYPE:
        raise ValueError(f"solde de l'équipe : {equipe_reconstituee} reconstitué, {equipe_api} selon l'API")
    commissions = {v["validator"].lower(): float(v["commission"]) for v in details["validateurs"]}
    jours, delegue = stake_par_jour(details["delegations_equipe"], recompenses, commissions)
    delegue_api = float(details["resume_staking_equipe"]["delegated"])
    if abs(delegue - delegue_api) > TOLERANCE_HYPE:
        raise ValueError(f"stake délégué de l'équipe : {delegue} reconstitué, {delegue_api} selon l'API")
    genese = [float(o["delta"]["amount"]) for o in details["operations_emissions"]
              if o["delta"]["type"] == "spotGenesis" and o["delta"].get("token") == "HYPE"]
    if len(genese) != 1:
        raise ValueError("émissions futures : montant de genèse introuvable")
    total_emis = genese[0] - float(td["futureEmissions"])
    stake_total = sum(float(v["stake"]) for v in details["validateurs"]) / UNITE_STAKE
    predit, ecart_modele = controle_modele(jours, total_emis, stake_total)
    if abs(ecart_modele) > TOLERANCE_MODELE:
        raise ValueError(f"modèle des émissions : {predit} HYPE prédits pour {total_emis} émis ({ecart_modele:+.2%})")
    utilises = {h["delta"]["delegate"]["validator"].lower() for h in details["delegations_equipe"]
                if "delegate" in h["delta"]}
    commission_max = max(commissions[v] for v in utilises)
    emis = emissions_fenetre(jours, total_emis, t0, t1, commission_max)
    # Fin de la fenêtre : relevés officiels exacts, ramenés à la date de fin.
    fin_circulation, _ = a_la_date(releves, "circulation", t1)
    fonds_fin, ecart_fonds = a_la_date(releves, "fonds", t1)
    # Début : Assistance Fund estimé par sa valeur en dollars ; équipe exacte ; émissions modélisées.
    fonds_debut = hype_du_fonds(details["valeur_fonds"], details["bougies"], t0)
    equipe = solde(mouvements, t1) - solde(mouvements, t0)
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
                              "ordre": "estimation, puis cas le moins favorable ; émissions : "
                                       "modèle, minimum, maximum"},
        "assistance_fund_debut": list(fonds_debut),
        "releves_officiels": [r["source"] for r in releves],
        "controles": {
            "regle_api": {"circulation_api": float(td["circulatingSupply"]),
                          "offre_moins_exclus_moins_emissions": float(td["totalSupply"]) - sum(hors.values())
                          - float(td["futureEmissions"])},
            "equipe_aujourdhui": {"api": equipe_api, "reconstitue": equipe_reconstituee},
            "stake_delegue_equipe_aujourdhui": {"api": delegue_api, "reconstitue": delegue},
            "emissions_futures": {"genese": genese[0], "aujourdhui": float(td["futureEmissions"])},
            "modele_emissions": {"total_emis_depuis_genese": total_emis, "total_predit": predit,
                                 "ecart": ecart_modele, "stake_total_aujourdhui": stake_total,
                                 "commission_max_validateurs_equipe": commission_max},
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
    depuis = ms("2024-11-01")
    details = {"heure": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    details["tokenDetails"] = appel({"type": "tokenDetails", "tokenId": JETON})
    details["tokenDetails"].pop("genesis", None)
    details["operations_equipe"] = historique({"type": "userNonFundingLedgerUpdates", "user": EQUIPE}, depuis)
    details["executions_equipe"] = historique({"type": "userFillsByTime", "user": EQUIPE,
                                               "aggregateByTime": False}, depuis)
    meta = appel({"type": "spotMeta"})
    jetons = {j["index"]: j["name"] for j in meta["tokens"]}
    details["paires"] = {p["name"]: [jetons[i] for i in p["tokens"]] for p in meta["universe"]}
    details["recompenses_equipe"] = appel({"type": "delegatorRewards", "user": EQUIPE})
    details["delegations_equipe"] = appel({"type": "delegatorHistory", "user": EQUIPE})
    details["resume_staking_equipe"] = appel({"type": "delegatorSummary", "user": EQUIPE})
    details["validateurs"] = appel({"type": "validatorSummaries"})
    details["operations_emissions"] = historique({"type": "userNonFundingLedgerUpdates", "user": EMISSIONS}, depuis)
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
    m = objet["controles"]["modele_emissions"]
    print(f"circulation officielle : {objet['debut']:,.0f} HYPE le {debut} → {objet['fin']:,.0f} le {fin}")
    print(f"variation sans les burns : {v['estimation']:,.0f} (au plus {v['maximum']:,.0f})")
    print(f"émissions de la fenêtre : {v['emissions'][0]:,.0f} (de {v['emissions'][1]:,.0f} à {v['emissions'][2]:,.0f})")
    print(f"contrôle du modèle : {m['total_predit']:,.0f} HYPE prédits pour {m['total_emis_depuis_genese']:,.0f} émis "
          f"({m['ecart']:+.2%})")
    print(f"facteur de dilution : {objet['facteur_dilution']} (prudent : {objet['facteur_dilution_prudent']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
