import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from bsv_skulker import decode, block_ids, merkle, reasons
from utxo_ingest import preserve
from archive_layout import stage_native_transaction


class BSVTests(unittest.TestCase):
    def test_wire_version_ten_is_not_mvc(self):
        raw = bytes.fromhex("0a00000001" + "11"*32 + "0000000000ffffffff"
                            + "010000000000000000036a014100000000")
        tx = decode(raw)
        self.assertEqual(tx["txid"], hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex())
        self.assertEqual(tx["coin"], "bsv")
        self.assertIn("data-output", reasons(tx, 1000))

    def test_inventory_pages(self):
        ids = ["a"*64, "b"*64, "c"*64]
        class Fake:
            def get(self, path):
                return {"height":1,"txCount":3,"merkleRoot":merkle(ids),"blockHash":"d"*64,
                        "tx":ids[:1],"pages":{"size":2}}
            def request(self,path):
                return json.dumps(ids[1:]).encode()
        self.assertEqual(block_ids(Fake(),1)[1],ids)

    def test_bsv_catalog_and_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, stage = Path(tmp)/"root", Path(tmp)/"stage"
            for name, doc in (("data/index/portal.index.json",{"transactions":[]}),
                              ("data/manifest.json",{"records":0})):
                p=root/name
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(json.dumps(doc))
            tx={"coin":"bsv","txid":"a"*64,"hex":"0102","size":2,"txidVerified":True,
                "blockHeight":1000,"blockHash":"b"*64,"blockTime":1796709070}
            rel=stage_native_transaction(root,stage,tx)
            preserve(root,stage,coin="bsv")
            row=json.loads((root/"data/index/portal.index.json").read_text())["transactions"][0]
            self.assertEqual(row["coin"],"bsv")
            self.assertEqual(row["ticker"],"BSV")
            self.assertEqual((root/rel).read_bytes(),b"\x01\x02")


if __name__=="__main__":
    unittest.main()
