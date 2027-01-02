"""Burns de Lighter : d'où viennent les LIT brûlés, et où vont les LIT rachetés ? (lecture du 02/01/2027)

À chaque burn trimestriel, quatre mouvements du même montant se suivent sur Ethereum :
1. un portefeuille de tokens non distribués (250 M LIT reçus le 07/01/2026, soit 25 % de l'offre) envoie des LIT au portefeuille des burns ;
2. le portefeuille des burns les envoie à l'adresse 0x…dEaD ;
3. les LIT rachetés sortent du contrat de Lighter et arrivent sur le portefeuille des burns ;
4. il les envoie à un quatrième portefeuille, qui les envoie ensuite à d'autres adresses, pas identifiées.
Après le burn du 02/01/2027, le quatrième mouvement n'avait pas encore eu lieu au moment de la lecture.

Ce que le quatrième portefeuille a dépensé = ce qu'il a reçu dans ces transactions, moins son solde. Le 02/01/2027, tous ses mouvements
depuis juillet 2026 ont aussi été listés un par un (4 entrées, 107 sorties vers 27 adresses) : il n'a rien reçu d'autre.
Deux de ces adresses ont été suivies une étape plus loin : la première a tout envoyé à une même adresse, la seconde a renvoyé une partie
de ses LIT au contrat de Lighter. Les 25 autres n'ont pas été suivies.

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
RECEPTION = "0xd65394993d931814852c0831cbb20b91f83d8cdafdff7e49414a2f4e2049203c"  # les 250 M LIT du portefeuille de tokens non distribués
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

SUIVIES = (  # (de, vers, transactions) : où vont les LIT, une étape après le quatrième portefeuille
    ("0xab00e8f5f76e0522d9599b8735d4f6cfdc6e5f48", "0xcd531ae9efcce479654c4926dec5f6209531ca7b", (
        "0xa76714b0c21706aee38336c9ccf19f90659be68e2eecce668246441a5fe230dc",
        "0xd90526ae34fbc41f3d44c7a8630ce7f600dcc1326f876bebf020a4097efeb7d7",
        "0xcd3c3c468fb08d306d18de2da95eea8c229d5f7301bcdbf155e55646d84ee170",
        "0x318bea14af7ec1c0fc2c05522a1101d1c673ae0f4ac253bfa4174d84f5dbaed5",
        "0x4c25fbbad929f10585c3bb352b365b35f783c0ed5619255e3a841991192f8c14",
        "0x1e0875f5ee1a7d4c9202c320a70616ebee9fe0262077b623c5c796ef074205a6")),
    ("0xadbe1265c0df1b623a56d324de494bcb8e8914ff", CONTRAT, (
        "0xe5b39d2a84f39050d8ecb0bdca35451973dd5b5415191be304729477f53c674c",
        "0x59f3916d4e91dd46cbfeda833c9e42171ed4a96fe113eff21ebc11aaf447a1c4",
        "0x6508db19663e92f028b1165af0866a3ea37f600496754084cc56ed7d97033ed7",
        "0xdb111fbdb741f636a18a084bec3c16b9df23159cb5cf64a664736aaf9bb86d38",
        "0x3cb68e64767235a661d572c25c117b48724131f9c38705a24e9b3b7ddeec5008",
        "0xaeecacdcc4067c5d934e6ff35261895dd54a63b1fac08c88a66858be4fde47fb",
        "0x0ac31cef9c89f81466c3c8ac089e105079fb0e255b1261e45662fd85c00f3d18",
        "0xebf4266884bcd63acf661ec33cb22bd2b12bde536707b559f8f5197ecb3b1ebc",
        "0x354db80c51a6e693a264c08323658610d593a7abc4a80c6d500eeefd9fe24a93",
        "0xbcaf39ecab493bb41e975b071e6b393b26d2015b7792275f6e51132332bef236",
        "0xe865a30c1fb9c28af9f6a62beecf6bba0c57bcfa038944164c0a857f535ff5a2",
        "0x5992962391d626eea5f34b504547a57e7fe5e7af7ccd22c3bdd81d97239db93e",
        "0xc0d6acc7aa645a6a6b1226004784e05864dc045dbd4fa8f4479c53355a3f0fd2",
        "0x2d63c1e766a91b23b6575acb8d865209adaed4832311c86aa6ad07797d85a46b",
        "0xdca31d39abc6688d6f3a9fc979e105e00fedf56fb61e13453b3de64196fc411a",
        "0xfed5a827964f1d89f842f35ea6f18b6956039d7c0c8f6a1f00344f4a12e6ef51",
        "0x236858f332e3c74856f663af3ab1f2738f7269892f0187c0bdee9c94d25803c9",
        "0x7439d0577a0ac95f45ce662d0daac96a2c6151e5bd084aae06b7002574fe035c",
        "0x07996ae2efcea093461538e0c0be193d80343adeda7da9cbeea87ccfcae8dfad",
        "0x9f5e3e981b40323605e2864086875b7828aeaf9300c7d4aef6c725ef237a9571")),
)


def lighter():
    lignes = []
    for trimestre, de, vers, tx in MOUVEMENTS:
        date, envois = patient(transferts, ETHEREUM, tx, LIT)
        lignes.append({"trimestre": trimestre, "date": date, "de": de, "vers": vers, "tx": tx,
                       "lit": sum(m for a, b, m in envois if (a, b) == (de, vers))})
    essai = sum(m for a, b, m in patient(transferts, ETHEREUM, ESSAI, LIT)[1] if (a, b) == (BURNS, RACHETES))
    bloc = hex(int(patient(rpc, ETHEREUM, "eth_blockNumber", []), 16) - 5)
    lire = lambda adresse: patient(solde, ETHEREUM, LIT, adresse, 10**18, bloc)
    recus = essai + sum(l["lit"] for l in lignes if l["vers"] == RACHETES)
    suivies = [{"de": de, "vers": vers, "envois": len(liste), "lit": sum(m for tx in liste for a, b, m in patient(transferts, ETHEREUM, tx, LIT)[1]
                                                                         if (a, b) == (de, vers))} for de, vers, liste in SUIVIES]
    date, envois = patient(transferts, ETHEREUM, RECEPTION, LIT)
    signatures = [int(patient(lot1.lire, ETHEREUM, BURNS, appel)[debut:debut + 64], 16) for appel, debut in (("0xe75235b8", 2), ("0xa0e67e2b", 66))]
    return {"lu_au": patient(lot1.heure, ETHEREUM, bloc), "mouvements": lignes, "adresse_de_burn": lire(MORT),
            "non_distribues": {"recus": sum(m for _, b, m in envois if b == NON_DISTRIBUES), "recus_le": date, "solde": lire(NON_DISTRIBUES)},
            "portefeuille_des_burns": lire(BURNS), "signatures_du_portefeuille_des_burns": signatures, "rachetes": {"recus": recus, "solde": lire(RACHETES), "envoyes": recus - lire(RACHETES),
                         "contrat": patient(rpc, ETHEREUM, "eth_getCode", [RACHETES, "latest"]) != "0x", "suivies": suivies}}


if __name__ == "__main__":
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": {"lighter": lighter()}}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
