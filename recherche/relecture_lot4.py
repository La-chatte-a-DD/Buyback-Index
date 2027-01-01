"""Preuves on-chain de la relecture des fiches, lot 4 (01/01/2027) : 10 projets.

Chaque chiffre lu on-chain et cité dans fiches.json vient de ce fichier :
- Spark : rachats déposés en trésorerie, les burns du 10, du 25 et du 31/12/2026, la part versée à ceux qui stakent, soldes de la trésorerie et du multisig qui reçoit les rachats ;
- Usual : ce que devient le USUAL collecté les 31/12/2026 et 01/01/2027 ;
- Hydrex : offre, HYDX bloqués et USDC de la réserve à plusieurs dates, sortie anticipée du 31/12/2026, HYDX achetés puis brûlés ;
- Maple : SYRUP sortis du compte des rachats et de la DAO depuis le 16/12/2026, soldes des trois comptes de Maple ;
- Nexus Mutual : NXM rendus au fonds contre de l'ETH les 30 et 31/12/2026, NXM détenus par le fonds ;
- Blackhole : BLACK créés et détruits du 28/12/2026 au 01/01/2027, droits de vote des positions de départ de la fondation, du fonds et de l'écosystème ;
- VVS Finance : rachat du 31/12/2026, soldes, contrat de l'équipe ;
- ApeX, Ekubo, Metaplex : tokens rachetés gardés, et signatures requises pour les déplacer (ApeX).

Les transactions et les soldes datés sont relus à un bloc fixe ; les autres soldes sont ceux du moment où le script est lancé.
Contrôle : recherche/test_relecture_lot4.py. Outils de lecture : recherche/relecture_lot1.py, relecture_lot2.py et relecture_lot3.py.

Usage : python recherche/relecture_lot4.py   (écrit recherche/relecture_lot4.json ; environ cinq minutes)
"""
import json
import time
from datetime import datetime, timezone

import relecture_lot1 as lot1
from relecture_lot1 import BASE, MORT, TRANSFER, USUAL, USUALX, ZERO, heure, lire, rpc, solde, somme
from relecture_lot2 import ARBITRUM, ETHEREUM, solde_solana
from relecture_lot3 import ARCHIVES_ETH, soldes_dates

FICHIER = lot1.FICHIER.parent / "relecture_lot4.json"
AVALANCHE, CRONOS = "https://avalanche-c-chain-rpc.publicnode.com", "https://cronos-evm-rpc.publicnode.com"
STARKNET = "https://starknet-rpc.publicnode.com"
SPK, TRESORERIE_SPK = "0xc20059e0317de91738d13af027dfc4a50781b066", "0x3300f198988e4c9c63f75df86de36421f06af8c4"
DEPOTS_SPK = ("0x896fae84536b62a4da3782220b9bb37953c81f6876a35d5e459aa98b6222a48e", "0xee911d0502d86d90ef57290a358381e75f5d22c09721a6d9489636acbb244d52",
              "0xd44ed834371edfd85a00d0984ac16569973fb820a29fee9aee61776f2d3079e4", "0xd81b34ed55643d71b5599af65783415c31ba96e776776eeca0fee9cc1b33459b",
              "0x2daf9ba87fb90b32c4cd1a985d0cb14e1a4b1dc6c457f61b99c21c39d001baab", "0x576420ad73e6f8a9e84ce702c763ca220797d36e53e9ce74ad8592533a071d98")
ALLOCATION_SPK = ("0x88a06d14503443756f5d1e6cd6ff08002c7a8e9780eeb759d3b8b859b14cb4ed", "0x11d82272ffc43c0cf2e5668fd805b50649bac7e9a87fc52bfaffe386f2cb84b6")
DISTRIBUTION_SPK = "0x6fe588fdcc6a34207485cc6e47673f59ccedf92b"  # a versé à la trésorerie les SPK prévus au lancement
MULTISIG_SPK, MERKL = "0x2e1b01adabb8d4981863394bea23a1263cbaedfc", "0x3ef3d8ba38ebe18db133cec108f4d14ce00dd9ae"
FRAIS_MERKL = "0xeac6a75e19beb1283352d24c0311de865a867dab"  # reçoit 3 % de chaque versement aux stakers
ADRESSE_DEFILLAMA = "0x797b010e0babb493b8dedd6f6ce5cc72778c2bf3"  # adresse de rachat suivie par le code de DefiLlama
BURN_STOCK_SPK = "0xe174e68143958af858c587ab69a22132a7066def95ccbec0685e95d41e7d745b"
PARTAGES_SPK = ("0xe37c795724337fbce24bf69de7fd5846835cfa32048bcebe09fd94f3f593504f",
                "0xc7be58b29acff26f0914478cb545b5d0a10653877f4fc011599bb6086ccd2c6b")
COLLECTES_USUAL = ("0x2b5be922812d4e2fbe2b877fd12b1dfbb2f89671fc08d7ef96714d86147d918a",
                   "0x8fe5207871bb358d22d20212f54f7b1ea988ca5b5b6a9d69852fdec8cd3e9d6a")
HYDX, VEHYDX = "0x00000e7efa313f4e11bfff432471ed9423ac6b30", "0x25b2ed7149fb8a05f6ef9407d9c8f878f59cd1e1"
RESERVE_HYDX, USDC_BASE = "0xfd1b334ca2b68b4ead59d5a309bab28f830b216e", "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
SORTIE_HYDX = "0xf571eb0d014be54f30a96204af433e3cc73a5dd97ade225c13c10f4b964c05a5"
ACHAT_ET_BURN_HYDX = "0xce9ec122d3b07528d742ecbfc3ee26e7bb9b5970"  # achète des HYDX puis les brûle ; propriétaire pas identifié
BURNS_HYDX = ("0x6b04939dc424af3553533c6f568b1d055f01ccaa7288ca64aed03f88899d012a", "0x6a409e3d9d50382c127039ac05180d68057187c8de4cfe7ac3f154e4d36078e9")
POOL_HYDX = "0x51f0b93285"  # début de l'adresse du pool HYDX/USDC
BLOCS_HYDX = (70512124, 75696124)  # Base, 15/12 et 27/12/2026 à 0 h UTC
SYRUP, RACHAT_SYRUP = "0x643c4e15d7d62ad0abec4a9bd4b001aa3ef52d66", "0x99f03ca02b232dc124b62b8cf40b2bfd21eae9ca"
FONDS_SYRUP, DAO_SYRUP = "0x58be00490d6a5d298d61f24226d2397983ee39a1", "0xd6d4bcde6c816f17889f1dd3000af0261b03a196"
SORTIES_SYRUP = ("0x187decd63cdcc53e98df0849d3f6e8dba6e014145d955b7e3f0d7972b2cd619c",
                 "0x2aea91ff554a2d8685b223834e871a700ffe87a64217c6a1eec5a1d4b70b015d")
SORTIE_DAO_SYRUP = "0xbe3b148d6005125450886f8561caca9f53daeca8fb2c86bff7a10a876827965b"
ENTREE_SYRUP = "0xdcc5cccc6d9a786d1da1c0641f892e111de237b37aef0be058d8e89db2d25ddd"
NXM, WNXM, FONDS_NXM = "0xd7c49cee7e9188cca6ad8ff264c1da2e69d4cf3b", "0x0d438f3b5175bebc262bf23753c1e53d03432bde", "0xcafea91714e55756c125b509274ede9bc91697cb"
RAMM, NXM_CONTRE_ETH = "0xcafea54f03e1cc036653444e581a10a43b2487cd", "0x4dc7f7059e30"  # événement NxmSwappedForEth, début du sujet
RETOURS_NXM = ("0x0949d4f7c21dbb73335501e80f1f8764321d073e99cedd51ddc292a4fd28a02e",
               "0x8a84d57bea2579a605f79c86d35b003ed9f4a935b5d1e3096ae7430876dcf18e")
BLACK, VEBLACK = "0xcd94a87696fac69edae3a70fe5725307ae1c43f6", "0xeac562811cc6abdbb2c9ee88719eca4ee79ad763"
BLOCS_BLACK = (104310000, 104594999)  # Avalanche, du 28/12/2026 au 01/01/2027
VOTES_BLACK = {22: "fonds d'accélération", 23: "fondation", 7227: "écosystème", 7228: "écosystème"}  # positions retrouvées le 30/12/2026
VVS, XVVS = "0x2d03bece6747adc00e1a131bba1469c15fd11e03", "0x7fe4db9063b7dd7ba55313b9c258070bed2c143a"
RACHAT_VVS, TRESORERIE_VVS = "0x3bc41521a7bf38b279fc5c3bd6c0dc290767b115", "0xe09f3b486c6d45cf7017d5d45dfb3ab35f8a51b8"
EQUIPE_VVS, RECOMPENSES_VVS = "0x025322f210e6a7546c3f080325edbe692b25c1ea", "0xdccd6455ae04b03d785f12196b492b18129564bc"
PASSAGE_VVS = "0x4c15197e8403feeee65f2accae6e02624c472e635004e4e00016a8cb564d8f76"
APEX_ARBITRUM, RACHAT_APEX, SIGNATAIRE_APEX = ("0x61a1ff55c5216b636a294a07d77c6f4df10d3b56", "0x18a45c46840cf830e43049c8fe205ca05b43527b",
                                              "0xd6709cc6bdfb43e31e5d959ee1b0775923672694")
EKUBO, PROXY_EKUBO = "0x04c46e830bb56ce22735d5d8fc9cb90309317d0f", "0x1e0ef4162e42c9bf820c307218c4e41ccca6e9cc"
EKUBO_STARKNET, DAO_EKUBO = "0x75afe6402ad5a5c20dd25e10ec3b3986acaa647b77e4ae24b0cbc9a54a27a87", "0x53499f7aa2706395060fe72d00388803fb2dcc111429891ad7b2d9dcea29acd"
BALANCE_OF_STARKNET = "0x2e4263afad30923c891518314c3c95dbe830a16874e8abc5777a9a20b54c76e"
MPLX, RACHAT_MPLX, DEPART_MPLX = ("METAewgxyPbgwsseH8T16a39CQ5VyVxZi9zXiDPY18m", "E7Hzc1cQwx5BgJa8hJGVuDF2G2f2penLrhiKU6nU53gK",
                                  "BHkk3RTd4Ue6JnqXpa9QHTXbn575ycR8hxVmYx4E254k")


def patient(lecture, *parametres, essais=60, **options):
    """Plusieurs nœuds gratuits refusent par moments (trop de demandes, ou machine sans l'historique) : on redemande."""
    for essai in range(essais):
        try:
            return lecture(*parametres, **options)
        except (OSError, ValueError, KeyError, TypeError):
            if essai == essais - 1:
                raise
            time.sleep(1 + essai / 4)


def transferts(url, tx, token):
    return patient(lot1.transferts, url, tx, token)


def seuil(url, multisig):
    """(signatures requises, nombre de signataires) d'un Safe."""
    return [int(lire(url, multisig, "0xe75235b8"), 16), (len(lire(url, multisig, "0xa0e67e2b")) - 2) // 64 - 2]


def spark():
    date, lignes = transferts(ARCHIVES_ETH, BURN_STOCK_SPK, SPK)
    partages = []
    for tx in PARTAGES_SPK:
        jour, envois = transferts(ARCHIVES_ETH, tx, SPK)
        partages.append({"date": jour, "tx": tx, "brules": somme(envois, MULTISIG_SPK, ZERO), "vers_merkl": somme(envois, MULTISIG_SPK, MERKL),
                         "frais_de_3_pour_cent": somme(envois, MULTISIG_SPK, FRAIS_MERKL)})
    def recu(tx, source):
        jour, envois = transferts(ARCHIVES_ETH, tx, SPK)
        return {"date": jour, "tx": tx, "spk": somme(envois, source, TRESORERIE_SPK)}
    return {"rachats_deposes_en_tresorerie": [recu(tx, MULTISIG_SPK) for tx in DEPOTS_SPK],
            "allocation_recue_par_la_tresorerie": [recu(tx, DISTRIBUTION_SPK) for tx in ALLOCATION_SPK],
            "burn_du_stock": {"date": date, "tx": BURN_STOCK_SPK, "spk": somme(lignes, TRESORERIE_SPK, ZERO)}, "partages_du_mois": partages,
            "offre_totale": lot1.offre(ETHEREUM, SPK), "tresorerie": solde(ETHEREUM, SPK, TRESORERIE_SPK),
            "multisig_des_rachats": soldes_dates(SPK, MULTISIG_SPK, (26540000, 26560000, 26602700, 26638800, 26751900)), "signatures_du_multisig": seuil(ETHEREUM, MULTISIG_SPK),
            "pas_encore_reclames": solde(ETHEREUM, SPK, MERKL), "adresse_suivie_par_defillama": solde(ETHEREUM, SPK, ADRESSE_DEFILLAMA)}


def usual():
    sorties = []
    for tx in COLLECTES_USUAL:
        date, lignes = transferts(ARCHIVES_ETH, tx, USUAL)
        sorties.append({"date": date, "tx": tx, "penalites_de_deblocage": somme(lignes, lot1.SOURCE_PENALITES, lot1.COLLECTE_USUAL),
                        "frais_de_sortie_usualx": somme(lignes, USUALX, lot1.COLLECTE_USUAL), "brules": somme(lignes, lot1.COLLECTE_USUAL, ZERO)})
    return {"offre_totale": lot1.offre(ETHEREUM, USUAL), "collectes": sorties}


def hydrex():
    def etat(bloc):
        return {"date": patient(heure, BASE, bloc), "offre_totale": int(patient(lire, BASE, HYDX, "0x18160ddd", bloc), 16) / 1e18,
                "bloques": patient(solde, BASE, HYDX, VEHYDX, bloc=bloc), "usdc_de_la_reserve": patient(solde, BASE, USDC_BASE, RESERVE_HYDX, 10**6, bloc)}
    date, lignes = transferts(BASE, SORTIE_HYDX, HYDX)
    achats = []
    for tx in BURNS_HYDX:
        jour, envois = transferts(BASE, tx, HYDX)
        _, dollars = patient(lot1.transferts, BASE, tx, USDC_BASE, 10**6)
        achats.append({"date": jour, "tx": tx, "achetes": somme(envois, POOL_HYDX, ACHAT_ET_BURN_HYDX), "brules": somme(envois, ACHAT_ET_BURN_HYDX, ZERO),
                       "usdc": somme(dollars, ACHAT_ET_BURN_HYDX, POOL_HYDX)})
    return {"achats_puis_burns": achats, "etats": [etat(hex(b)) for b in BLOCS_HYDX] + [etat("latest")],
            "sortie_anticipee": {"date": date, "tx": SORTIE_HYDX, "brules": somme(lignes, VEHYDX, ZERO),
                                 "rendus": somme(lignes, VEHYDX) - somme(lignes, VEHYDX, ZERO)}}


def maple():
    sorties = []
    for tx, source in [(t, RACHAT_SYRUP) for t in SORTIES_SYRUP] + [(SORTIE_DAO_SYRUP, DAO_SYRUP)]:
        date, lignes = transferts(ARCHIVES_ETH, tx, SYRUP)
        (_, vers, montant), = [l for l in lignes if l[0] == source]
        sorties.append({"date": date, "tx": tx, "de": source, "vers": vers, "syrup": montant, "solde_du_destinataire": solde(ETHEREUM, SYRUP, vers)})
    date, lignes = transferts(ARCHIVES_ETH, ENTREE_SYRUP, SYRUP)
    return {"sorties": sorties, "entree": {"date": date, "tx": ENTREE_SYRUP, "syrup": somme(lignes, FONDS_SYRUP, RACHAT_SYRUP)},
            "compte_des_rachats": solde(ETHEREUM, SYRUP, RACHAT_SYRUP), "fonds": soldes_dates(SYRUP, FONDS_SYRUP, (26630000,)),
            "dao": solde(ETHEREUM, SYRUP, DAO_SYRUP), "offre_totale": lot1.offre(ETHEREUM, SYRUP)}


def nexus_mutual():
    retours = []
    for tx in RETOURS_NXM:
        date, lignes = transferts(ARCHIVES_ETH, tx, NXM)
        evenement, = [l for l in lot1.recu_de(ARCHIVES_ETH, tx)["logs"] if l["address"].lower() == RAMM and l["topics"][0].startswith(NXM_CONTRE_ETH)]
        retours.append({"date": date, "tx": tx, "nxm_brules": somme(lignes, vers=ZERO), "eth_recus": int(evenement["data"][66:130], 16) / 1e18})
    return {"retours": retours, "offre_totale": lot1.offre(ETHEREUM, NXM), "nxm_du_fonds": solde(ETHEREUM, NXM, FONDS_NXM),
            "deposes_contre_wnxm": solde(ETHEREUM, NXM, WNXM)}


def blackhole():
    zero = "0x" + "0" * 64
    def total(sujets):
        montants = []
        for bas in range(BLOCS_BLACK[0], BLOCS_BLACK[1] + 1, 15000):
            filtre = {"address": BLACK, "topics": sujets, "fromBlock": hex(bas), "toBlock": hex(min(bas + 14999, BLOCS_BLACK[1]))}
            montants += [int(e["data"], 16) / 1e18 for e in patient(rpc, AVALANCHE, "eth_getLogs", [filtre])]
        return {"black": sum(montants), "nombre": len(montants)}
    def nombre(fonction, *numeros):
        return int(lire(AVALANCHE, VEBLACK, fonction + "".join(hex(n)[2:].zfill(64) for n in numeros)), 16)
    def depart(numero):  # user_point_history(numéro, 1), 6e valeur : BLACK détruits à la création de la position
        return int(lire(AVALANCHE, VEBLACK, "0x1376f3da" + hex(numero)[2:].zfill(64) + "1".zfill(64))[2 + 5 * 64:2 + 6 * 64], 16) / 1e18
    votes = {str(n): {"part_publiee": nom, "proprietaire": "0x" + hex(nombre("0x6352211e", n))[2:].zfill(40), "black_detruits_au_depart": depart(n), "votes": nombre("0xe7e242d4", n) / 1e18}
             for n, nom in VOTES_BLACK.items()}
    return {"du": patient(heure, AVALANCHE, hex(BLOCS_BLACK[0])), "au": patient(heure, AVALANCHE, hex(BLOCS_BLACK[1])),
            "crees": total([TRANSFER, zero]), "detruits": total([TRANSFER, None, zero]), "offre_totale": lot1.offre(AVALANCHE, BLACK),
            "bloques": solde(AVALANCHE, BLACK, VEBLACK), "votes_du_projet": votes, "votes_total": nombre("0x18160ddd") / 1e18}


def vvs():
    date, lignes = transferts(CRONOS, PASSAGE_VVS, VVS)
    offre, detruits = lot1.offre(CRONOS, VVS), solde(CRONOS, VVS, MORT)
    bloques = solde(CRONOS, VVS, XVVS)
    return {"passage": {"date": date, "tx": PASSAGE_VVS, "vers_xvvs": somme(lignes, RACHAT_VVS, XVVS), "vers_tresorerie": somme(lignes, RACHAT_VVS, TRESORERIE_VVS)},
            "offre_hors_adresse_de_burn": offre - detruits, "equipe": solde(CRONOS, VVS, EQUIPE_VVS), "recompenses": solde(CRONOS, VVS, RECOMPENSES_VVS),
            "xvvs": bloques, "vvs_par_xvvs": bloques / lot1.offre(CRONOS, XVVS)}


def ekubo():
    demande = {"contract_address": EKUBO_STARKNET, "entry_point_selector": BALANCE_OF_STARKNET, "calldata": [DAO_EKUBO]}
    return {"dao_starknet": int(rpc(STARKNET, "starknet_call", [demande, "latest"])[0], 16) / 1e18, "proxy_ethereum": solde(ETHEREUM, EKUBO, PROXY_EKUBO)}


def lectures():
    return {
        "spark": spark(), "usual": usual(), "hydrex": hydrex(), "maple": maple(), "nexus-mutual": nexus_mutual(), "blackhole": blackhole(),
        "vvs-finance": vvs(),
        "apex": {"adresse_des_rachats": solde(ARBITRUM, APEX_ARBITRUM, RACHAT_APEX), "signatures": seuil(ARBITRUM, RACHAT_APEX),
                 "signatures_du_signataire": seuil(ARBITRUM, SIGNATAIRE_APEX)},
        "ekubo": ekubo(),
        "metaplex": {"adresse_des_rachats": solde_solana(RACHAT_MPLX, MPLX), "allocation_de_depart": solde_solana(DEPART_MPLX, MPLX)},
    }


if __name__ == "__main__":
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": lectures()}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
