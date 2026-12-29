"""Circulation d'AQUA (Aquarius, Stellar) pour le facteur de dilution de la grille E2.1, lue on-chain au
début et à la fin de la fenêtre.

Règle : celle que CoinGecko applique depuis le 21/07/2026, la même aux deux dates : AQUA existants (100
milliards créés − ceux renvoyés au compte émetteur, donc détruits) − soldes des onze comptes d'allocation
publiés par Aquarius (récompenses, votes, airdrops, DAO, investisseurs, équipe, conseillers, urgence). Avant,
CoinGecko gardait un chiffre figé (35,91 milliards) : sa hausse de 8 milliards du 21/07/2026 est une mise à
jour, pas une création de tokens.

Stellar ne donne pas les soldes passés. Le script part donc des soldes d'aujourd'hui et remonte les mouvements
d'AQUA de chaque compte. Exception : le distributeur SDEX fait des centaines de paiements par heure ; ses
sorties sont mesurées sur une heure par semaine, puis reliées entre ces relevés (il pèse moins de 0,3 % du
total). Les serveurs publics de Stellar gardent environ un an d'historique : après novembre 2026, la date de
début n'est plus vérifiable, d'où le détail gardé dans le fichier.

Contrôle : la règle doit redonner le chiffre de CoinGecko (écart d'au plus 0,1 %) aux jours de RELEVES. Le
script s'arrête sinon.

À savoir : le 24/04/2026, le compte des investisseurs a envoyé 4 105 360 000 AQUA à un compte neuf qui partage
trois de ses signataires et n'a rien dépensé depuis. CoinGecko les compte en circulation : la note aussi
(choix prudent). facteur_sans_ce_compte donne l'autre lecture.

Usage : python recherche/circulation_aquarius.py   (une dizaine de minutes ; écrit circulation_aquarius.json,
        puis relancer pilote_v3.py --recalculer)
"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pilote_v3 as pilote

ICI = Path(__file__).resolve().parent
HORIZON = "https://horizon.stellar.org"
EMETTEUR = "GBNZILSTVQZ4R7IKQDGHYGY2QXL5QOFJYQMXPKWRRM5PAV7Y4M67AQUA"
COMPTES = {  # https://docs.aqua.network/aqua-and-ice/aquanomics
    "recompenses": "GBU44GPNHLW5GSGE4HDOEFLSSF5A6TF4BAPQ7ZWPB7YTZ2F4I4L22DOM",
    "distributeur_sdex": "GC5VEAWX7C3GSTW7RUKJKMQWXYZFW5TH4NGI4ZQSF6LNLUYSDGBVANBA",
    "distributeur_amm": "GC6ZWKVYRAUSCLMQYKDQZNTUNVDH2J5J6IELIWHMF7THRUQJQTQFQANA",
    "votes": "GDLPCKVNQZ3337RDURRV6MCKZATJGPLVCKZQXXGQW6JTITW6IEBZBTLT",
    "airdrop_1": "GDWDKSV247DCZKSLTR3CSC5V6MJT7GFD6TBAN46BKWDNKI7OFUTBM3NC",
    "airdrop_2": "GDFCYDQOVJ2OEWPLEGIRQVAM3VTOQ6JDNLJTDZP5S5OGTEHM5CIWMYBH",
    "dao": "GDB3GJCDWLAMVV7ZL6Q7BH3PGVMFWHA5KSRIY2NML3RXX35ESL3MBOXU",
    "investisseurs": "GDRGJEPIHDKNRHYS4W7JEHPHW4VX4U3V6QDG573VFN47GURDRNMMAMAO",
    "equipe": "GC25K7RGEWCPKBBBLOV4JSUDQ3AQWB6R4A24R7TDRAOGM77KICJZHW5G",
    "conseillers": "GAOBW72CGZ3VTZJAC63L5NCFURWOYUI4YX6LRVVFNLZR3I7WD46M65KS",
    "urgence": "GB3BDPP5HOK5U7DGVKBPKKDZ6EWUIUEKFIZAE2ZMCCBJVG6TCBINIZFA",
}
DISTRIBUTEUR = "distributeur_sdex"
NOUVEAU_COMPTE = "GCIOELMGLNV7I5YPSU3XTH5ACLSJ5KSVMCSXKZMZVZEG2VRMOFTVQKRE"  # reçoit 4 105 360 000 AQUA le 24/04/2026
RELEVES = {  # circulation CoinGecko (market cap ÷ prix, 0 h UTC), relevée le 29/12/2026
    "2026-07-22": 43869280609, "2026-08-15": 43935821105, "2026-09-15": 43978631633, "2026-10-15": 44617840690,
    "2026-11-15": 44632438603, "2026-12-15": 44686395753,
}
ECART_MAX = 0.001  # 0,1 %
SEUIL_DETAIL = 1000  # AQUA : les micro-paiements reçus sont additionnés mais pas listés
PAUSE = 0.25


def lire(chemin, essais=6):
    for i in range(essais):
        time.sleep(PAUSE)
        try:
            with urlopen(Request(chemin if chemin.startswith("http") else HORIZON + chemin,
                                 headers={"User-Agent": "BuybackIndex"}), timeout=60) as reponse:
                return json.load(reponse)
        except HTTPError as erreur:
            if erreur.code == 404 or i == essais - 1:
                raise
        except OSError:
            if i == essais - 1:
                raise
        time.sleep(5 * (i + 1))


def instant(texte):
    return datetime.fromisoformat(texte.replace("Z", "+00:00"))


def minuit(jour):
    return datetime.fromisoformat(jour).replace(tzinfo=timezone.utc)


def solde(adresse):
    return sum(float(b["balance"]) for b in lire(f"/accounts/{adresse}")["balances"]
               if b.get("asset_code") == "AQUA" and b.get("asset_issuer") == EMETTEUR)


def signataires(adresse):
    return {s["key"] for s in lire(f"/accounts/{adresse}")["signers"] if s["weight"]}


def existants():
    """AQUA détenus partout aujourd'hui : comptes, soldes à réclamer, pools et contrats."""
    a = lire(f"/assets?asset_code=AQUA&asset_issuer={EMETTEUR}")["_embedded"]["records"][0]
    return sum(map(float, [*a["balances"].values(), a["claimable_balances_amount"], a["liquidity_pools_amount"],
                           a["contracts_amount"]]))


def mouvements(adresse, depuis, jusqu_a=None):
    """[(heure, AQUA)] depuis `depuis` : reçus en positif, sortis en négatif. Sans historique : liste vide."""
    lus, chemin = [], f"/accounts/{adresse}/effects?order=desc&limit=200"
    while True:
        try:
            page = lire(chemin)
        except HTTPError as erreur:
            if erreur.code == 404:  # aucun mouvement dans l'historique gardé par le serveur
                return lus
            raise
        effets = page["_embedded"]["records"]
        for e in effets:
            quand = instant(e["created_at"])
            if quand < depuis:
                return lus
            if e.get("asset_code") == "AQUA" and e.get("asset_issuer") == EMETTEUR and \
                    e["type"] in ("account_credited", "account_debited"):
                lus.append((quand, float(e["amount"]) * (1 if e["type"] == "account_credited" else -1)))
        if len(effets) < 200:
            return lus
        chemin = page["_links"]["next"]["href"]


def registre_a(voulu, bornes):
    """Numéro d'un registre (bloc) Stellar fermé à moins de 10 secondes de l'heure voulue."""
    (bas, t_bas), (haut, t_haut) = bornes
    while haut - bas > 1:
        milieu = min(max(bas + int((haut - bas) * ((voulu - t_bas) / (t_haut - t_bas))), bas + 1), haut - 1)
        heure = instant(lire(f"/ledgers/{milieu}")["closed_at"])
        if abs((heure - voulu).total_seconds()) <= 10:
            return milieu
        if heure < voulu:
            bas, t_bas = milieu, heure
        else:
            haut, t_haut = milieu, heure
    return haut


def sorties_par_heure(adresse, debut, registre):
    """AQUA envoyés pendant l'heure qui suit `debut`."""
    total, chemin = 0, f"/accounts/{adresse}/effects?cursor={registre << 32}-0&order=asc&limit=200"
    while True:
        page = lire(chemin)
        for e in page["_embedded"]["records"]:
            if instant(e["created_at"]) >= debut + timedelta(hours=1):
                return total
            if e.get("asset_code") == "AQUA" and e["type"] == "account_debited":
                total += float(e["amount"])
        if len(page["_embedded"]["records"]) < 200:
            return total
        chemin = page["_links"]["next"]["href"]


def sorties(rythme, debut, fin):
    """AQUA envoyés entre deux dates, d'après rythme = [(heure, AQUA par heure)] : droite entre deux relevés,
    valeur du relevé le plus proche avant le premier et après le dernier."""
    points = sorted(rythme)

    def valeur(t):
        if t <= points[0][0]:
            return points[0][1]
        for (a, x), (b, y) in zip(points, points[1:]):
            if t <= b:
                return x + (y - x) * ((t - a) / (b - a))
        return points[-1][1]

    bornes = [debut, *(t for t, _ in points if debut < t < fin), fin]
    return sum((valeur(a) + valeur(b)) / 2 * (b - a).total_seconds() / 3600 for a, b in zip(bornes, bornes[1:]))


def lecture(jour, etat):
    """Circulation à 0 h UTC le `jour`, à partir des soldes lus à l'heure etat["lu"] et des mouvements depuis."""
    debut = minuit(jour)
    apres = lambda nom: sum(x for t, x in etat["mouvements"][nom] if t >= debut)
    soldes = {nom: etat["soldes"][nom] - apres(nom) for nom in COMPTES}
    soldes[DISTRIBUTEUR] += sorties(etat["rythme"], debut, etat["lu"])
    total = etat["existants"] + sum(x for t, x in etat["detruits"] if t >= debut)
    return {"date": jour, "aqua_existants": round(total), "soldes": {n: round(s) for n, s in soldes.items()},
            "circulation": round(total - sum(soldes.values()))}


def construire(debut, fin, controles, garde):
    """debut, fin : lectures ; controles : [(lecture, circulation CoinGecko)] ; garde : AQUA du nouveau compte."""
    if not controles:
        raise ValueError("règle non vérifiée contre CoinGecko")
    ecarts = [abs(l["circulation"] / v - 1) for l, v in controles]
    for (l, v), e in zip(controles, ecarts):
        if e > ECART_MAX:
            raise ValueError(f"{l['date']} : lu {l['circulation']:,.0f}, CoinGecko {v:,.0f} ; règle à revoir")
    facteur = pilote.dilution(debut["circulation"], fin["circulation"])
    return {"a_propos": "Circulation d'AQUA lue on-chain. Méthode : en-tête de recherche/circulation_aquarius.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": debut["circulation"], "fin": fin["circulation"],
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur,
            "facteur_sans_ce_compte": pilote.dilution(debut["circulation"], fin["circulation"] - garde),
            "lectures": [debut, fin],
            "controles_coingecko": [{"date": l["date"], "lue": l["circulation"], "coingecko": v, "ecart_pct": e * 100}
                                    for (l, v), e in zip(controles, ecarts)]}


def main():
    resultats = pilote.lire(pilote.RESULTATS)
    jour_fin = resultats["date_fin"]
    jour_debut = pilote.debut_attendu(resultats["projets"]["aquarius"]["coingecko"], jour_fin, None)
    debut = minuit(jour_debut)
    lu = datetime.now(timezone.utc)
    etat = {"lu": lu, "soldes": {n: solde(a) for n, a in COMPTES.items()}, "existants": existants()}
    etat["mouvements"] = {n: mouvements(a, debut) for n, a in COMPTES.items() if n != DISTRIBUTEUR}
    # Ce que le distributeur reçoit : les envois du compte des récompenses de type paiement (les autres vont à un contrat)
    recus = [(instant(p["created_at"]), float(p["amount"])) for p in
             lire(f"/accounts/{COMPTES['recompenses']}/payments?order=desc&limit=200")["_embedded"]["records"]
             if p.get("to") == COMPTES[DISTRIBUTEUR] and p.get("asset_code") == "AQUA" and instant(p["created_at"]) >= debut]
    etat["mouvements"][DISTRIBUTEUR] = recus
    etat["detruits"] = mouvements(EMETTEUR, debut)
    racine = lire("/")
    ancien = racine["history_elder_ledger"] + 10
    bornes = ((ancien, instant(lire(f"/ledgers/{ancien}")["closed_at"])),
              (racine["history_latest_ledger"], instant(racine["history_latest_ledger_closed_at"])))
    etat["rythme"], t = [], debut
    while t < lu - timedelta(hours=2):
        etat["rythme"].append((t, sorties_par_heure(COMPTES[DISTRIBUTEUR], t, registre_a(t, bornes))))
        print(etat["rythme"][-1][0].date(), round(etat["rythme"][-1][1]), flush=True)
        t += timedelta(days=7, hours=5)
    garde = solde(NOUVEAU_COMPTE)
    objet = construire(lecture(jour_debut, etat), lecture(jour_fin, etat),
                       [(lecture(j, etat), v) for j, v in sorted(RELEVES.items())], garde)
    communs = signataires(COMPTES["investisseurs"]) & signataires(NOUVEAU_COMPTE)
    objet |= {
        "source": HORIZON, "emetteur": EMETTEUR, "comptes": COMPTES,
        "soldes_lus": {"le": lu.isoformat(timespec="seconds"), "aqua_existants": round(etat["existants"]),
                       "soldes": {n: round(s) for n, s in etat["soldes"].items()}},
        "detruits_depuis_le_debut": round(sum(x for _, x in etat["detruits"])),
        "mouvements": {n: [{"le": t.isoformat(), "aqua": x} for t, x in sorted(m) if abs(x) >= SEUIL_DETAIL]
                       for n, m in etat["mouvements"].items()},
        "distributeur_par_heure": [{"le": t.isoformat(), "aqua": round(x)} for t, x in etat["rythme"]],
        "nouveau_compte": {"adresse": NOUVEAU_COMPTE, "solde": round(garde), "signataires_communs": sorted(communs)}}
    (ICI / "circulation_aquarius.json").write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8", newline="\n")
    print({k: objet[k] for k in ("debut", "fin", "facteur_dilution", "facteur_sans_ce_compte", "controles_coingecko")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
