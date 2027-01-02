"""À quelle fréquence Overtime et Lighter brûlent-ils les tokens rachetés ? (lecture du 02/01/2027)

La règle du champ « devenir » (AGENTS.md) : « attente » si le burn a lieu moins d'une fois par mois environ, sinon « non ».
Chaque burn est un envoi de tokens à l'adresse 0x…dEaD sur Ethereum. Chaque transaction des listes est relue, puis le total est comparé
à la hausse du solde de l'adresse de burn entre le premier bloc de 2026 et la lecture : s'il manquait un burn, les deux chiffres seraient différents.
SUN (Tron) est lu par recherche/relecture_lot3.py. D'où viennent les LIT brûlés : recherche/lecture_lighter.py.

Contrôle : recherche/test_burns_reguliers.py. Outils de lecture : recherche/relecture_lot1.py et relecture_lot4.py.

Usage : python recherche/burns_reguliers.py   (écrit recherche/burns_reguliers.json ; environ une minute). Après un nouveau burn,
le script s'arrête avec le montant manquant : ajouter la transaction à la liste.
"""
import json
from datetime import date, datetime, timezone

import relecture_lot1 as lot1
from relecture_lot1 import ETHEREUM, LIT, MORT, heure, offre, rpc, solde, transferts
from relecture_lot4 import patient

FICHIER = lot1.FICHIER.parent / "burns_reguliers.json"
OVER = "0x90ce5720c17587d28e4af120ae2d313b3bad1722"
DEBUT = 24136053  # premier bloc d'Ethereum du 01/01/2026
BURNS_OVER = (
    "0x4fe83b4f4e69cbded7a82a9e9f110183d1a43d2512bdfbcb4bac20acc03d0679",
    "0xc58e3209079f764e569f629a48b4aef439c444d3fdbba8aa3a8c10c198d1d683",
    "0x472000d65c1e1fccc1df01746555510fdb1412f2768b9dca32ab622ce541b098",
    "0x609918026df33a69f6ad82c293955b98a3d7c804943ae801b5a23706a2c37c15",
    "0x7c181d26644b238bc693d5d0337565641cb1e4d753465ae8cc6a5837de683146",
    "0x1e6c6bff560ca95a64c49d6ebc50018e8e141cc338f60ec0773792af94d1d061",
    "0x894492d859472b14b1ddf5715c2b3100e5f1ae679ffd9bacbc59e9a233ce50af",
    "0xae76148b6d2e772001a8d1d49e89de932a6a02fd5d3f28e9000cbc33517c8706",
    "0x0506c8721080fa08f0ddd0f283bcd606eff24282c6afdf3a62960df034dd9167",
    "0x8ead6b632842d950f81525023d74172489c47e1afca2cf42d6819627f0247614",
    "0x35190581de0045c0edf8c89231a30513bfa28028457963ab93bfda731c895b26",
    "0x77dd1a6ece458b51e316773dbd95ac42a00225e8c90137a97bfabcba9030a39b",
    "0x611ea8cb1e48173c20ebee370e6b31704fc395e55f00d465bef4674c5b9d1abb",
    "0xec43567b85df5855ca401321479a9dddbf90f594dea886f99e3b1519fbd0d7c0",
    "0x3f9a55d7f5fb7f1201fc2ef255e44664fc07f3b6a88849618b8e2c9df47ceb40",
    "0xafd966614f4d1d2079e8a22033691e2064b52917512aa3a1735a04a7dc6003cf",
    "0xd56ba18d01bc1fae184528f63cd05b97c5254aa43f13cc58620b89b58bb73218",
    "0x967d8942a147f2b871201a47d5c8410978c065391e6d2cc266a076596314d1ed",
    "0x8faaa8b312c297927c968580edf402c715506bfc74bd5c79ae78e0d05ee436f4",
    "0xbc84b9a5a024919c4917c04a1ee836d6e5fc32f661c65e08959435270fe71b84",
    "0xfd917c5a74b8cd55cdf7a1c943b1daa4c694a91c08fbc19d08af2e3d19d64ba9",
    "0xfcc7c1d0068831d435039100b5ebb4e2ce464ee724534d27c21556b4fe9bdd6f",
    "0x01e649464b774779cbd8a026f0bc6b8b2faf2551ef205ee17f0b089e79cd92f0",
    "0x23d0793eebd5035246871e121a91b1584eca7fe24d1aa730e1f328535cf8f528",
    "0xd42f350a9e306ddc7a289ba7b8227f34059e4a9a7da01c628406d6a33faece06",
    "0x9cfa4acf4a62a8ddbeafee9012077bab82e000936e1d8cf04022c20c6ab0c9db",
    "0x7e266f5ec2f59a19bc069db9c568f1c272ab59378a39a11a56169baba667e8aa",
)
BURNS_LIT = (
    "0x4de56325eb263031ac5ff3169b0810e19c53f5f24c299d9be7d6da10d3aabb2e",  # essai de 1 LIT
    "0x4b82f8a7ec5bd5d45f7669a4c5e6bb686d86ce8229e1aa54d8a5ae13b3908c5f",
    "0x208df37eb2d09474fc01347b7f5dc153b5dbae93effd516249685f5515dedb4a",
    "0x0c865a693808254fa3d9823160fd7236a7566c878a3713db13121a1216e66a90",
)


def lecture(token, liste, fin):
    burns = []
    for tx in liste:
        jour, lignes = patient(transferts, ETHEREUM, tx, token)
        envois = [(de, montant) for de, vers, montant in lignes if vers == MORT]
        burns.append({"date": jour, "tx": tx, "de": sorted({de for de, _ in envois}), "tokens": sum(m for _, m in envois)})
    avant, apres = (patient(solde, ETHEREUM, token, MORT, 10**18, hex(bloc)) for bloc in (DEBUT, fin))
    total = sum(b["tokens"] for b in burns)
    if abs(apres - avant - total) > 0.01:
        raise SystemExit(f"{token} : {apres - avant - total:,.2f} tokens brûlés depuis le 01/01/2026 ne sont pas dans la liste")
    jours = [date.fromisoformat(b["date"][:10]) for b in burns]
    return {"du": patient(heure, ETHEREUM, hex(DEBUT)), "au": patient(heure, ETHEREUM, hex(fin)), "burns": burns, "total_brule": total,
            "mois_avec_un_burn": len({b["date"][:7] for b in burns}), "plus_long_ecart_en_jours": max((b - a).days for a, b in zip(jours, jours[1:])),
            "adresse_de_burn_avant": avant, "adresse_de_burn": apres, "offre_creee": patient(offre, ETHEREUM, token)}


if __name__ == "__main__":
    dernier = int(patient(rpc, ETHEREUM, "eth_blockNumber", []), 16) - 5
    projets = {"overtime": lecture(OVER, BURNS_OVER, dernier), "lighter": lecture(LIT, BURNS_LIT, dernier)}
    resultat = {"a_propos": __doc__.split("\n")[0], "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projets": projets}
    FICHIER.write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FICHIER.name, resultat["lu_le"])
