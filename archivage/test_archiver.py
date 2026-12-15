import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

import archiver


def compte(owner, mint="test"):
    info = {"owner": owner, "mint": mint, "tokenAmount": {"amount": "456", "decimals": 9}}
    return {"data": {"parsed": {"info": info}}}


class TestArchive(unittest.TestCase):
    def setUp(self):
        pause = patch("archiver.time.sleep")
        self.pause = pause.start()
        self.addCleanup(pause.stop)
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.sortie = Path(dossier.name)
        self.chemin = self.sortie / "2026-12-13.json"
        horloge = patch.object(archiver, "maintenant", return_value=datetime(2026, 12, 13, tzinfo=timezone.utc))
        horloge.start()
        self.addCleanup(horloge.stop)

    @patch("archiver.rpc")
    @patch("archiver.requete")
    def test_deja_present(self, requete, rpc):
        self.chemin.write_text("inchangé")
        avant = self.chemin.stat().st_mtime_ns
        archiver.archiver(self.sortie)
        self.assertEqual(self.chemin.read_text(), "inchangé")
        self.assertEqual(self.chemin.stat().st_mtime_ns, avant)
        requete.assert_not_called()
        rpc.assert_not_called()

    @patch("archiver.urlopen")
    @patch("archiver.rpc")
    def test_erreur_evm_et_autres_lectures(self, rpc, ouvrir):
        def reponse(url, methode, params):
            if methode == "eth_chainId":
                return "0x1"
            if methode == "eth_call":
                raise OSError("RPC indisponible")
            if methode == "getTokenSupply":
                reponse.mint = params[0]
                return {"value": {"amount": "9999999999999999999", "decimals": 9}}
            if methode == "getTokenLargestAccounts":
                return {"value": [{"address": str(i), "amount": "123", "decimals": 9}
                                  for i in range(20)]}
            return {"value": [compte(a, reponse.mint) for a in params[0]]}

        rpc.side_effect = reponse
        corps = {
            "coingecko": b'[{"id":"lighter","circulating_supply":123456789.123456789,'
                         b'"total_supply":9999999999999999999,"max_supply":null,"last_updated":"utc"}]',
            "hyperliquid": b'{"totalSupply":"123.456","genesis":{},"name":"HYPE"}',
            "supply/by_denom": b'{"amount":{"denom":"rune","amount":"42512345678901234"}}',
            "module/reserve": b'{"address":"thor1r","coins":[{"denom":"rune","amount":"68123"}]}',
            "thorchain/network": b'{"total_reserve":"68123"}',
            "near.drpc": b'{"jsonrpc":"2.0","id":1,"result":{"header":{"height":1,"hash":"h",'
                         b'"total_supply":"1234567890123456789012345678901234"}}}',
            "triggerconstantcontract": b'{"result":{"result":true},"constant_result":['
                                       b'"0000000000000000000000000000000000000000000000000000000000000012"]}',
        }
        ouvrir.side_effect = lambda req, timeout: io.BytesIO(
            next(v for k, v in corps.items() if k in req.full_url))
        archiver.archiver(self.sortie)
        fiches = {f["id"]: f for f in json.loads(self.chemin.read_text())["fiches"]}
        self.assertEqual(len(fiches), 38)
        self.assertEqual(ouvrir.call_count, 8)
        self.assertEqual(fiches["near"]["block"]["total_supply"], "1234567890123456789012345678901234")
        self.assertEqual(fiches["sun"]["totalSupply"]["valeur"], "18")
        self.assertEqual(fiches["thorchain"]["offre_bank"]["amount"], "42512345678901234")
        self.assertEqual(fiches["thorchain"]["reserve"]["amount"], "68123")
        self.assertIn("RPC indisponible", fiches["lighter"]["totalSupply"]["erreur"])
        self.assertEqual(fiches["lighter"]["eth_chainId"]["valeur"], "0x1")
        self.assertEqual(fiches["lighter"]["coingecko"]["circulating"], "123456789.123456789")
        self.assertEqual(fiches["hyperliquid"]["tokenDetails"]["valeur"],
                         {"totalSupply": "123.456", "name": "HYPE"})
        self.assertEqual(fiches["ore"]["getTokenSupply"]["amount"], "9999999999999999999")
        self.assertEqual(fiches["ore"]["getTokenLargestAccounts"]["comptes"][19]["owner"], "19")

    def archiver_geodnet(self):
        def limiter(fiches):
            fiches[:] = [f for f in fiches if f["id"] == "geodnet"]

        with patch("archiver.marche", side_effect=limiter):
            archiver.archiver(self.sortie)
        return json.loads(self.chemin.read_text())["fiches"][0]

    @patch("archiver.rpc")
    def test_autre_chaine_separee(self, rpc):
        mint = "7JA5eZdCzztSfQbJvS8aVVxMFfd81Rs9VvwnocV1mKHu"
        rpc.side_effect = ["0x89", "0x2a", "0x12", {"value": {"amount": "123", "decimals": 9}},
                           {"value": [{"address": "a", "amount": "456"}]},
                           {"value": [compte("proprietaire", mint)]}]
        fiche = self.archiver_geodnet()
        # Adresse lue dans verifs.json, plus écrite en dur dans archiver.py.
        self.assertEqual(rpc.call_args_list[0], call("https://polygon-bor-rpc.publicnode.com", "eth_chainId", []))
        self.assertEqual(fiche["eth_chainId"]["valeur"], "0x89")
        self.assertEqual(fiche["totalSupply"]["valeur"], "42")
        self.assertNotIn("getTokenSupply", fiche)
        autre, = fiche["autres_chaines"]
        self.assertEqual((autre["chaine"], autre["contrat"]), ("solana", mint))
        self.assertEqual(autre["getTokenSupply"]["amount"], "123")
        self.assertEqual(autre["getTokenLargestAccounts"]["comptes"][0]["owner"], "proprietaire")
        self.assertNotIn(call(60), self.pause.call_args_list)

    def reprise_geodnet(self, rpc, suite):
        rpc.side_effect = ["0x89", "0x2a", "0x12", {"value": {"amount": "123", "decimals": 9}},
                           *[ValueError('{"code":429}')] * 3, *suite]
        autre = self.archiver_geodnet()["autres_chaines"][0]
        self.assertEqual(self.pause.call_args_list.count(call(60)), 1)
        methodes = [appel.args[1] for appel in rpc.call_args_list]
        self.assertEqual(methodes.count("getTokenSupply"), 1)
        self.assertEqual(methodes.count("getTokenLargestAccounts"), 4)
        return autre["getTokenLargestAccounts"]

    @patch("archiver.rpc")
    def test_second_tour_reussi(self, rpc):
        liste = self.reprise_geodnet(rpc, [
            {"value": [{"address": "a", "amount": "456"}]},
            {"value": [compte("proprietaire", "7JA5eZdCzztSfQbJvS8aVVxMFfd81Rs9VvwnocV1mKHu")]}])
        self.assertNotIn("erreur", liste)
        self.assertIs(liste["second_tour"], True)
        self.assertNotIn("second_tour_rate", liste)
        self.assertEqual(liste["comptes"][0]["owner"], "proprietaire")

    @patch("archiver.rpc")
    def test_second_tour_rate(self, rpc):
        liste = self.reprise_geodnet(rpc, [OSError("indisponible")])
        self.assertIn('{"code":429}', liste["erreur"])
        self.assertNotIn("second_tour", liste)
        rate = liste["second_tour_rate"]
        self.assertEqual(rate["url"], archiver.UNIBLOCK)
        self.assertEqual(rate["erreur"], "OSError : indisponible")
        self.assertIn("heure", rate)

    @patch("archiver.requete")
    def test_thornode(self, requete):
        reserve = {"name": "reserve", "address": "thor1reserve",
                   "coins": [{"denom": "tcy", "amount": "5"}, {"denom": "rune", "amount": "6812345678901234"}]}
        requete.side_effect = [{"amount": {"denom": "rune", "amount": "42512345678901234"}},
                               reserve, {"total_reserve": "6812345678901234"}]
        fiche = {"contrat": "rune"}
        archiver.thornode(fiche)
        self.assertEqual(fiche["offre_bank"]["amount"], "42512345678901234")
        self.assertEqual(fiche["offre_bank"]["url"], archiver.THORNODE[0]
                         + "/cosmos/bank/v1beta1/supply/by_denom?denom=rune")
        self.assertEqual(fiche["reserve"], {"heure": fiche["reserve"]["heure"], "url": archiver.THORNODE[0]
                         + "/thorchain/balance/module/reserve", "address": "thor1reserve",
                         "amount": "6812345678901234"})
        self.assertEqual(fiche["network"]["valeur"]["total_reserve"], "6812345678901234")
        self.assertEqual(requete.call_args.kwargs["entetes"], {"x-client-id": "buyback-index"})

    @patch("archiver.requete")
    def test_thornode_secours(self, requete):
        requete.side_effect = [OSError("un"), OSError("deux"), OSError("trois"),
                               {"amount": {"denom": "rune", "amount": "7"}},
                               {"address": "a", "coins": [{"denom": "rune", "amount": "1"}]}, {}]
        fiche = {"contrat": "rune"}
        archiver.thornode(fiche)
        self.assertEqual(fiche["offre_bank"]["amount"], "7")
        self.assertTrue(fiche["offre_bank"]["url"].startswith(archiver.THORNODE[1]))
        self.assertNotIn("erreur", fiche["offre_bank"])
        self.assertTrue(fiche["reserve"]["url"].startswith(archiver.THORNODE[0]))

    @patch("archiver.requete")
    def test_thornode_rune_absente(self, requete):
        sans_rune = {"address": "a", "coins": [{"denom": "tcy", "amount": "5"}]}
        requete.side_effect = [{"amount": {"denom": "rune", "amount": "7"}}, *[sans_rune] * 6, {}]
        fiche = {"contrat": "rune"}
        archiver.thornode(fiche)
        self.assertNotIn("amount", fiche["reserve"])
        self.assertIn("Pièce rune absente", fiche["reserve"]["erreur"])
        self.assertTrue(fiche["reserve"]["erreur"].endswith("(6 essais au total)"))

    @patch("archiver.rpc", side_effect=["0x1", hex(2**256 - 1), "0x12"])
    def test_montant_evm_exact(self, rpc):
        fiche = {"chaine": "ethereum", "contrat": "test"}
        archiver.evm(fiche, {})
        self.assertEqual(fiche["totalSupply"]["valeur"], str(2**256 - 1))
        self.assertEqual(fiche["decimals"]["valeur"], 18)

    @patch("archiver.rpc")
    def test_429_puis_succes(self, rpc):
        rpc.side_effect = ["0x1", HTTPError("url", 429, "Too Many Requests", {}, None), "0x2a", "0x12"]
        fiche = {"chaine": "ethereum", "contrat": "test"}
        archiver.evm(fiche, {})
        self.assertEqual(fiche["totalSupply"]["valeur"], "42")
        self.assertNotIn("erreur", fiche["totalSupply"])
        self.pause.assert_called_once_with(30)

    @patch("archiver.requete")
    def test_trois_echecs(self, requete):
        requete.side_effect = [OSError("un"), OSError("deux"), OSError("trois")]
        fiche = {"contrat": "test"}
        archiver.hyperliquid(fiche)
        self.assertEqual(requete.call_count, 3)
        self.assertEqual(self.pause.call_args_list, [call(5), call(15)])
        self.assertEqual(fiche["tokenDetails"]["erreur"], "3 essais - OSError : trois")

    @patch("archiver.rpc")
    def test_top20_solana(self, rpc):
        adresses = [str(i) for i in range(20)]
        rpc.side_effect = [{"value": {"amount": "10000", "decimals": 9}},
                           {"value": [{"address": a, "amount": "123"} for a in adresses]},
                           {"value": [compte(a) for a in adresses]}]
        fiche = {"contrat": "test"}
        archiver.solana(fiche)
        lecture = fiche["getTokenLargestAccounts"]
        self.assertEqual(lecture["url"], archiver.UNIBLOCK)
        self.assertEqual(rpc.call_args_list, [
            call(archiver.SOL, "getTokenSupply", ["test"]),
            call(archiver.UNIBLOCK, "getTokenLargestAccounts", ["test"]),
            call(archiver.SOL, "getMultipleAccounts", [adresses, {"encoding": "jsonParsed"}])])
        self.assertEqual(lecture["comptes"], [
            {"address": a, "owner": a, "mint": "test", "amount": "456",
             "amount_liste": "123", "decimals": 9} for a in adresses])

    @patch("archiver.sys.stderr", new_callable=io.StringIO)
    @patch("archiver.rpc")
    def test_secours_et_mint_different(self, rpc, journal):
        rpc.side_effect = [{"value": {"amount": "10", "decimals": 9}},
                           {"value": [{"address": a, "amount": "1"} for a in "ab"]},
                           OSError(), OSError(), OSError(),
                           {"value": [compte("a", "autre"), compte("b")]}]
        fiche = {"contrat": "test"}
        archiver.solana(fiche)
        self.assertEqual(fiche["getMultipleAccounts"]["url"], archiver.SOL_SECOURS)
        premier, second = fiche["getTokenLargestAccounts"]["comptes"]
        self.assertIn("Mint différent", premier["erreur"])
        self.assertNotIn("erreur", second)
        self.assertEqual(second["amount"], "456")

    @patch("archiver.sys.stderr", new_callable=io.StringIO)
    @patch("archiver.rpc")
    def test_echec_uniblock(self, rpc, journal):
        rpc.side_effect = [{"value": {"amount": "10", "decimals": 9}},
                           HTTPError("url", 429, "Too Many Requests", {}, None),
                           OSError(), OSError("indisponible")]
        fiche = {"contrat": "test"}
        archiver.solana(fiche)
        self.assertEqual(fiche["getTokenSupply"]["amount"], "10")
        self.assertEqual(fiche["getTokenLargestAccounts"]["erreur"],
                         "3 essais - OSError : indisponible")
        self.assertEqual(rpc.call_args_list[1:],
                         [call(archiver.UNIBLOCK, "getTokenLargestAccounts", ["test"])] * 3)
        self.assertEqual(self.pause.call_args_list,
                         [call(1), call(6), call(30), call(6), call(15), call(6)])

    @patch("archiver.sys.stderr", new_callable=io.StringIO)
    @patch("archiver.rpc")
    def test_deux_noeuds_limites(self, rpc, journal):
        rpc.side_effect = [{"value": {"amount": "10", "decimals": 9}},
                           {"value": [{"address": "a", "amount": "1"}]}] + [
            HTTPError("url", 429, "Too Many Requests", {}, io.BytesIO(str(i).encode()))
            for i in range(1, 7)
        ]
        fiche = {"contrat": "test"}
        archiver.solana(fiche)
        lecture = fiche["getMultipleAccounts"]
        self.assertEqual(lecture["url"], archiver.SOL_SECOURS)
        self.assertIn("Too Many Requests 6 (6 essais au total)", lecture["erreur"])
        self.assertNotIn("Too Many Requests 3", lecture["erreur"])
        self.assertIn("Too Many Requests 3", journal.getvalue())
        self.assertEqual(self.pause.call_args_list.count(call(30)), 4)

    @patch("archiver.requete")
    def test_near(self, requete):
        requete.return_value = {"result": {"header": {
            "height": "180000000", "hash": "abc", "total_supply": "1300000000000000000000000000000000"}}}
        fiche = {"contrat": None}
        archiver.near(fiche)
        self.assertEqual(fiche["block"], {
            "heure": fiche["block"]["heure"], "url": archiver.NEAR[0],
            "total_supply": "1300000000000000000000000000000000", "decimals": 24,
            "hauteur": "180000000", "hash": "abc"})
        self.assertEqual(requete.call_args.args[1]["params"], {"finality": "final"})

    @patch("archiver.sys.stderr", new_callable=io.StringIO)
    @patch("archiver.requete")
    def test_near_secours_puis_echec(self, requete, journal):
        requete.side_effect = [{"error": {"code": -32000}}] * 3 + [OSError("panne")] * 3
        fiche = {"contrat": None}
        archiver.near(fiche)
        self.assertEqual(fiche["block"]["url"], archiver.NEAR[1])
        self.assertNotIn("total_supply", fiche["block"])
        self.assertEqual(fiche["block"]["erreur"], "3 essais - OSError : panne (6 essais au total)")
        self.assertIn("-32000", journal.getvalue())

    @patch("archiver.requete")
    def test_tron(self, requete):
        def reponse(url, corps):
            valeur = hex(10**30)[2:] if corps["function_selector"] == "totalSupply()" else "12"
            return {"result": {"result": True}, "constant_result": [valeur.zfill(64)]}

        requete.side_effect = reponse
        fiche = {"contrat": "TSSMHYeV2uE9qYH95DqyoCuNCzEL1NvU3S"}
        archiver.tron(fiche)
        self.assertEqual(fiche["totalSupply"]["valeur"], str(10**30))
        self.assertEqual(fiche["decimals"]["valeur"], 18)
        self.assertEqual(fiche["totalSupply"]["url"], "https://api.trongrid.io/wallet/triggerconstantcontract")
        corps = requete.call_args_list[0].args[1]
        self.assertEqual((corps["contract_address"], corps["visible"]), (fiche["contrat"], True))

    @patch("archiver.requete")
    def test_tron_refus(self, requete):
        requete.return_value = {"result": {"result": False, "message": "refus"}}
        fiche = {"contrat": "T"}
        archiver.tron(fiche)
        self.assertNotIn("valeur", fiche["totalSupply"])
        self.assertIn("refus", fiche["totalSupply"]["erreur"])
