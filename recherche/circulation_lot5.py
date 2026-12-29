"""Circulation de TREE (Tree News), UP (up) et SDL (stake.link, lot 7) pour le facteur de dilution de la grille E2.1, lue on-chain
au début et à la fin de la fenêtre.

Règle : celle que CoinGecko applique aujourd'hui, la même au début et à la fin.
- TREE : 200 M créés − TREE envoyés à l'adresse de burn sur Ethereum − trésorerie (Safe treesury.eth) −
  tokens d'airdrop jamais réclamés (contrat TreeClaim). CoinGecko suit cette règle depuis le 13/08/2026 ;
  avant, il retirait tantôt rien, tantôt 62,1 M, tantôt 14,1 M TREE, sans mouvement on-chain
  correspondant : sa série ne peut pas mesurer l'évolution de l'offre. Les TREE brûlés sur Base et Solana
  ne sont pas retirés par CoinGecko, donc pas ici non plus (la baisse réelle est un peu plus forte).
- UP : offre totale − UP bloqués dans le contrat veUP − multisig du projet − contrat Voter (émissions pas
  encore versées) − adresse de burn. CoinGecko suit cette règle depuis le 03/08/2026 ; du 13/07 au
  02/08/2026, il publiait toute l'offre créée (500 M). UP a été créé le 10/07/2026 : le début est le premier
  jour de CoinGecko (13/07), comme pour tout token lancé pendant la fenêtre.
- SDL : 100 M créés − trésorerie de la DAO (multisig) − SDL stakés dans le SDL Pool (reSDL) − 10 M SDL d'un contrat
  de déblocage sur 4 ans (début le 21/09/2023, propriétaire : la trésorerie), dont rien n'a été retiré. CoinGecko suit
  cette règle depuis le 12/08/2026 ; avant, il comptait les SDL stakés en circulation (54,3 M le 30/12/2025),
  d'où une baisse de 61,8 M en un jour qui n'est pas un mouvement de tokens.

Contrôle : la règle doit redonner le chiffre de CoinGecko (écart d'au plus 0,1 %) aux jours de RELEVES, à
0 h UTC ou, si CoinGecko a relevé son chiffre plus tôt, 30 minutes à 12 heures avant (circulation_lot3.py).
Le script s'arrête sinon.

Usage : python recherche/circulation_lot5.py [identifiants]   (après pilote_v3.py, qui fixe la fenêtre ; sans
        identifiant : les trois tokens ; écrit circulation_<identifiant>.json, puis relancer
        pilote_v3.py --recalculer)
"""
import json
import sys
from datetime import date, datetime, timezone

import circulation_lot3 as lot3
import pilote_v3 as pilote

ICI = lot3.ICI
BURN = "0x000000000000000000000000000000000000dEaD"
TOKENS = {
    "tree-news": {"rpc": lot3.ETHEREUM, "contrat": "0xba25b2281214300e4e649fead9a6d6acd25f1c0a",
                  "exclus": {"adresse_de_burn": BURN,
                             "tresorerie": "0xa0fCF4249fa6b8ea2be8285FF429EBD276adD2dB",
                             "airdrop_non_reclame": "0x01f3bCc12155908Af91D53a782A0211edba9179b"},
                  "source": "https://www.coingecko.com/en/coins/tree-capital"},
    "up": {"rpc": "https://robinhood.drpc.org", "contrat": "0x57c0e45cb534413d1c20a4240955d6bb250bb4f1",
           "exclus": {"contrat_veUP": "0x5d321de36f0bf98d92b291280514f3878582b7b6",
                      "multisig_du_projet": "0x0eea30aba3f07abfa20e4b544f55e0f917d9dfd8",
                      "contrat_Voter": "0x7f749fdd351c1ceed82d76d7699cb631eb8332a7",
                      "adresse_de_burn": BURN},
           "source": "https://up33.xyz/docs/tokenomics"},
    "stake-link": {"rpc": lot3.ETHEREUM, "contrat": "0xa95c5ebb86e0de73b4fb8c47a45b792cfea28c23",
                   "exclus": {"tresorerie_de_la_DAO": "0xB351EC0FEaF4B99FdFD36b484d9EC90D0422493D",
                              "SDL_stakes": "0x0B2eF910ad0b34bf575Eb09d37fd7DA6c148CA4d",
                              "contrat_de_deblocage": "0x2861382ef967e5b539b5bdf9ffcc52fa4056eae6"},
                   "source": "https://docs.stake.link/resources/contracts-and-integrations/"},
}
RELEVES = {  # circulation CoinGecko (market cap ÷ prix, 0 h UTC), relevée le 29/12/2026
    "tree-news": {"2026-08-14": 91034407, "2026-10-15": 90599924, "2026-11-15": 90292119, "2026-12-15": 89959544},
    "up": {"2026-08-03": 15649055, "2026-08-07": 15456950, "2026-10-01": 22028481, "2026-11-01": 25824115,
           "2026-12-15": 27142178},
    "stake-link": {"2026-08-12": 38222456, "2026-09-04": 38205761, "2026-10-07": 38005013, "2026-10-30": 37830829,
                   "2026-12-11": 37992600, "2026-12-15": 37946318},
}


def construire(ident, debut, fin, controles):
    """debut, fin : lectures ; controles : [(lecture, circulation CoinGecko)]."""
    token = TOKENS[ident]
    if any(set(x["exclus"]) != set(token["exclus"]) for x in (debut, fin)):
        raise ValueError(f"{ident} : lecture incomplète des soldes exclus")
    if not controles:
        raise ValueError(f"{ident} : règle non vérifiée contre CoinGecko")
    for lecture, publiee in controles:
        if lot3.ecart(lecture, publiee) > lot3.ECART_MAX:
            raise ValueError(f"{ident}, {lecture['date']} : lu {lot3.circulation(lecture):,.0f}, CoinGecko {publiee:,.0f} ; "
                             "écart de plus de 0,1 %, règle à revoir")
    c_debut, c_fin = lot3.circulation(debut), lot3.circulation(fin)
    facteur = pilote.dilution(c_debut, c_fin)
    return {"a_propos": f"Circulation de {ident} lue on-chain. Méthode : en-tête de recherche/circulation_lot5.py.",
            "calcule_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regle": "coingecko",
            "date_debut": debut["date"], "date_fin": fin["date"], "debut": c_debut, "fin": c_fin,
            "facteur_dilution": facteur, "facteur_dilution_prudent": facteur, "lectures": [debut, fin],
            "controles_coingecko": [{"date": l["date"], "bloc": l["bloc"], "recul_secondes": l["recul_secondes"],
                                     "lue": lot3.circulation(l), "coingecko": v, "ecart_pct": lot3.ecart(l, v) * 100}
                                    for l, v in controles], **token}


def main():
    resultats = pilote.lire(pilote.RESULTATS)
    reglages = pilote.lire(ICI / "pilote_v3_projets.json")["projets"]
    jour_fin = resultats["date_fin"]
    demandes = sys.argv[1:] or list(TOKENS)
    if set(demandes) - set(TOKENS):
        raise ValueError(f"identifiants inconnus : {sorted(set(demandes) - set(TOKENS))}")
    for ident in demandes:
        token = TOKENS[ident]
        lancement = reglages[ident].get("lancement")
        jour_debut = pilote.debut_attendu(resultats["projets"][ident]["coingecko"], jour_fin,
                                          date.fromisoformat(lancement["date"]) if lancement else None)
        dernier = int(lot3.appel(token["rpc"], "eth_blockNumber", []), 16)
        controles = [(lot3.lire_controle(token, j, dernier, v), v) for j, v in sorted(RELEVES[ident].items())]
        objet = construire(ident, lot3.lire(token, jour_debut, dernier), lot3.lire(token, jour_fin, dernier), controles)
        (ICI / f"circulation_{ident}.json").write_text(json.dumps(objet, indent=2, ensure_ascii=False) + "\n",
                                                       encoding="utf-8", newline="\n")
        print(f"{ident} : {objet['debut']:,.0f} ({objet['date_debut']}) → {objet['fin']:,.0f} ; facteur "
              f"{objet['facteur_dilution']:.4f} ; {len(controles)} jours contrôlés, écart maximal "
              f"{max(x['ecart_pct'] for x in objet['controles_coingecko']):.3f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
