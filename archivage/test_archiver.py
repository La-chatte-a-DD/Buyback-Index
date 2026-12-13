import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import archiver


class TestArchive(unittest.TestCase):
    def setUp(self):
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
            if methode == "eth_call":
                raise OSError("RPC indisponible")
            if methode == "getTokenSupply":
                return {"value": {"amount": "9999999999999999999", "decimals": 9}}
            if methode == "getTokenLargestAccounts":
                return {"value": [{"address": str(i), "amount": "123", "decimals": 9}
                                  for i in range(20)]}
            return {"value": [{"data": {"parsed": {"info": {"owner": a}}}} for a in params[0]]}

        rpc.side_effect = reponse
        ouvrir.side_effect = [
            io.BytesIO(b'[{"id":"lighter","circulating_supply":123456789.123456789,'
                       b'"total_supply":9999999999999999999,"max_supply":null,"last_updated":"utc"}]'),
            io.BytesIO(b'{"totalSupply":"123.456","genesis":{},"name":"HYPE"}')
        ]
        archiver.archiver(self.sortie)
        fiches = {f["id"]: f for f in json.loads(self.chemin.read_text())["fiches"]}
        self.assertEqual(len(fiches), 38)
        self.assertEqual(ouvrir.call_count, 2)
        self.assertIn("RPC indisponible", fiches["lighter"]["totalSupply"]["erreur"])
        self.assertEqual(fiches["lighter"]["coingecko"]["circulating"], "123456789.123456789")
        self.assertEqual(fiches["hyperliquid"]["tokenDetails"]["valeur"],
                         {"totalSupply": "123.456", "name": "HYPE"})
        self.assertEqual(fiches["ore"]["getTokenSupply"]["amount"], "9999999999999999999")
        self.assertEqual(fiches["ore"]["getTokenLargestAccounts"]["comptes"][19]["owner"], "19")

    @patch("archiver.rpc", side_effect=[hex(2**256 - 1), "0x12"])
    def test_montant_evm_exact(self, rpc):
        fiche = {"chaine": "ethereum", "contrat": "test"}
        archiver.evm(fiche, {})
        self.assertEqual(fiche["totalSupply"]["valeur"], str(2**256 - 1))
        self.assertEqual(fiche["decimals"]["valeur"], 18)
