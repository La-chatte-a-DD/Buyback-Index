"""Burns de Lighter : d'où viennent les LIT brûlés, et où vont les LIT rachetés ? (lecture du 02/01/2027)

À chaque burn trimestriel, quatre mouvements du même montant se suivent sur Ethereum :
1. un portefeuille de tokens non distribués (249,9 M LIT avant le premier burn) envoie des LIT au portefeuille des burns ;
2. le portefeuille des burns les envoie à l'adresse 0x…dEaD ;
3. les LIT rachetés sortent du contrat de Lighter et arrivent sur le portefeuille des burns ;
4. il les envoie à un quatrième portefeuille, qui les envoie ensuite à d'autres adresses, pas identifiées.
Après le burn du 02/01/2027, le quatrième mouvement n'avait pas encore eu lieu au moment de la lecture.

Ce que le quatrième portefeuille a dépensé = ce qu'il a reçu dans ces transactions, moins son solde. Le 02/01/2027, tous ses mouvements
depuis juillet 2026 ont aussi été listés un par un (4 entrées, 107 sorties) : il n'a rien reçu d'autre.

Contrôle : recherche/test_lecture_lighter.py. Outils de lecture : recherche/relecture_lot1.py et relecture_lot4.py.

Usage : python recherche/lecture_lighter.py   (écrit recherche/lecture_lighter.json ; moins d'une minute)
"""
import json
from datetime import datetime, timezone

import relecture_lot1 as lot1
from relecture_lot1 import ETHEREUM, LIT, MORT, rpc, solde, transferts
from relecture_lot4 import patient

FICHIER = lot1.FICHIER.parent / "lecture_lighter.json"
NON_DISTRIBUES = "0xe554dcb002e4f3546d67e6deed84323eed989d62"
BURNS = "0x3dd7c834eaa70c98e1c224808a3c62163b344dae"
CONTRAT = "0x3b4d794a66304f130a4db8f2551b0070dfcf5ca7"  # contrat de Lighter sur Ethereum
RACHETES = "0x1a51016fad47de690d1f48adf2f6407f3cdc160d"
AVANT_LE_PREMIER_BURN = 25498047  # Ethereum, 09/07/2026
MOUVEMENTS = (  # (trimestre, de, vers, transaction)
    ("2026-T2", NON_DISTRIBUES, BURNS, "0x9b047303fa30289b24621349fd4512ea8092bc5ec6a398a9a144f430664254a5"),
    ("2026-T2", BURNS, MORT, "0x4b82f8a7ec5bd5d45f7669a4c5e6bb686d86ce8229e1aa54d8a5ae13b3908c5f"),
    ("2026-T2", CONTRAT, BURNS, "0x87a243a28cb394841b11a3ce1ad13cc96dd2cb572d84a4e9cb19d1fb40946b50"),
    ("2026-T2", BURNS, RACHETES, "0xd9bec715ee046ad1d99915631d8d1a063c3650a0055bfbc813bbce55543f3e1e"),
    ("2026-T3", NON_DISTRIBUES, BURNS, "0xd02bdd3fe61f0b15ff357be66e399c16bf898bb1f9a72ca08dc4850322c03516"),
    ("2026-T3", BURNS, MORT, "0x208df37eb2d09474fc01347b7f5dc153b5dbae93effd516249685f5515dedb4a"),
    ("2026-T3", CONTRAT, BURNS, "0x09b411d5da90cd42498de14cb335966857c3de91ef304d56c9c789ccc5775071"),
    ("2026-T3", BURNS, RACHETES, "0x90125082697582033d1e1eb2e3ff68c22aa866b158fd61f3bd3aaffce9ddcff5"),  # essai de 1 LIT
    ("2026-T3", BURNS, RACHETES, "0xaacbe0a243c26a56c413c1d43b862df7956030768a7db111881c8a208e931a0f"),
    ("2026-T4", NON_DISTRIBUES, BURNS, "0x1c1538e21536550ba0ffc8998c840f521c9418ee80c082ddb8cfb3e06f7c04c3"),
    ("2026-T4", BURNS, MORT, "0x0c865a693808254fa3d9823160fd7236a7566c878a3713db13121a1216e66a90"),
    ("2026-T4", CONTRAT, BURNS, "0xf029a30730b2df2254a9d9bc5db12e93ddd86e4ba71fe475a34cffbc8300daf4"),
)
ESSAI = "0x706cc0d3ed677beeaffddda61d455a8d86a9006e7cd87986c96c6509bf77d20f"  # 1 LIT envoyé au quatrième portefeuille le 10/07/2026


def lighter():
    lignes = []
    for trimestre, de, vers, tx in MOUVEMENTS:
        date, envois = patient(transferts, ETHEREUM, tx, LIT)
        lignes.append({"trimestre": trimestre, "date": date, "de": de, "vers": vers, "tx": tx,
                       "lit": sum(m for a, b, m in envois if (a, b) == (de, vers))})
    essai = sum(m for a, b, m in patient(transferts, ETHEREUM, ESSAI, LIT)[1] if (a, b) == (BURNS, RACHETES))
    bloc = hex(int(patient(rpc, ETHEREUM, "eth_blockNumber", []), 16) - 5)
    lire = lambda adresse, quand=bloc: patient(solde, ETHEREUM, LIT, adresse, 10**18, quand)
    recus = essai + sum(l["lit"] for l in lignes if l["vers"] == RACHETES)
    return {"lu_au": patient(lot1.heure, ETHEREUM, bloc), "mouvements": lignes, "adresse_de_burn": lire(MORT),
            "non_distribues": {"avant_le_premier_burn": lire(NON_DISTRIBUES, hex(AVANT_LE_PREMIER_BURN)), "solde": lire(NON_DISTRIBUES)},
            "portefeuille_des_burns": lire(BURNS), "rachetes": {"recus": recus, "solde": lire(RACHETES), "envoyes": recus - lire(RACHETES)}}


if __name__ == "__main__":
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": {"lighter": lighter()}}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
