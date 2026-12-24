import tempfile
from pathlib import Path
import unittest
from thunderword_ingest import *

def tx_bytes(witness=False):
    vin=b"\x01"+b"\x22"*32+b"\0"*4+b"\0"+b"\xff"*4
    outs=b"\x02"+(600).to_bytes(8,"little")+b"\x19"+bytes.fromhex(SCRIPT)+b"\0"*8+b"\x04\x6a\x02hi"
    body=vin+outs
    legacy=b"\x02\0\0\0"+body+b"\0"*4
    raw=b"\x02\0\0\0\0\x01"+body+b"\x01\x01\x99"+b"\0"*4 if witness else legacy
    return raw,legacy

class Tests(unittest.TestCase):
    def test_witness_and_legacy(self):
        for witness in (False,True):
            raw,legacy=tx_bytes(witness)
            tx=decode(raw)
            self.assertEqual(tx["txid"],dsha(legacy)[::-1].hex())
            self.assertEqual(tx["wtxid"],dsha(raw)[::-1].hex())
            self.assertEqual(text_summary(tx),"hi")
            self.assertEqual(tx["vout"][0]["scriptPubKey"]["hex"],SCRIPT)
            with self.assertRaises(ValueError):decode(raw+b"\0")
    def test_cursor_and_idempotence(self):
        raw,_=tx_bytes(True)
        txid=decode(raw)["txid"]
        row={"txid":txid,"status":{"confirmed":True,"block_time":1797000000,"block_height":979000,"block_hash":"ab"*32}}
        class Fake:
            def page(self,cursor):return [row] if cursor is None else []
            def get(self,path,binary=False):return raw
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"chisel_2026"
            for path,doc in ((CATALOG,{"version":1,"transactions":[]}),(MANIFEST,{"records":0})):
                atomic_write(root/path,json_bytes(doc))
            state,records,examined=plan_page(root,Fake(),"backfill")
            self.assertEqual(examined,1)
            self.assertEqual(preserve(root,state,records),1)
            self.assertEqual(preserve(root,state,records),0)
            self.assertTrue(state["backfillComplete"])
            self.assertEqual(state["headAnchor"],txid)
            self.assertEqual(plan_page(root,Fake(),"head")[2],0)
            rows=json.loads((root/CATALOG).read_text())["transactions"]
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["rawPath"],f"transactions/bitcoin/979/979000/{txid}.json")
            self.assertTrue((root/"data"/rows[0]["rawPath"]).is_file())
    def test_wrong_txid(self):
        raw,_=tx_bytes()
        class Fake:
            def get(self,path,binary=False):return raw
        with self.assertRaises(ValueError):
            get_record(Fake(),{"txid":"ab"*32,"status":{}})

if __name__=="__main__":
    unittest.main()

class ContentGuardIngestTest(unittest.TestCase):
    def test_restricted_locator_never_requests_raw(self):
        import hashlib
        from unittest.mock import patch, Mock
        import content_guard
        sample = "ab" * 32
        fp = hashlib.sha256(hashlib.sha256(("chisel-restriction-v1:" + sample).encode("ascii")).digest()).hexdigest()
        api = Mock()
        with patch.object(content_guard, "_LOOKUP", content_guard._prefix_index({fp})):
            with self.assertRaises(content_guard.ContentUnavailable):
                get_record(api, {"txid": sample})
        api.get.assert_not_called()
