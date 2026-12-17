
import json,tempfile,unittest
from pathlib import Path
from archive_layout import V2, stage_transaction, active_path_base, transaction_path, block_path
from audit_mvc import audit
from utxo_ingest import preserve
import thunderword_ingest as tw
from test_thunderword_ingest import tx_bytes

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value))

def init(root):
    write(root/"archive-layout.json",V2)
    write(root/"data/index/portal.index.json",{"transactions":[]})
    write(root/"data/manifest.json",{"defaultIndex":"index/portal.index.json","records":0})

class V2Writers(unittest.TestCase):
    def test_mvc_public_canonical_custody(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);root=p/"chisel_2026";stage=p/"stage"
            init(root)
            txid="a"*64;block="b"*64;stamp=1796709070;height=202198
            tx={"coin":"mvc","txid":txid,"txidVerified":True,"blockHeight":height,"blockHash":block,"blockTime":stamp,"blockOrdinal":0}
            raw=stage_transaction(root,stage,tx)
            self.assertEqual(raw,Path(f"mvc/202/202198/{txid}.json"))
            write(stage/f"data/coverage/mvc/{height}.json",dict(height=height,blockHash=block,blockTime=stamp,
                verified=1,enumerated=1,selected=1,selectedTxids=[txid]))
            write(stage/"data/coverage/mvc/pilot.json",dict(nextHeight=height+1,lastCompleteHeight=height,lastBlockHash=block))
            preserve(root,stage);audit(root)
            row=json.loads((root/"data/index/portal.index.json").read_text())["transactions"][0]
            self.assertEqual(row["archivePathBase"],"root");self.assertEqual(row["rawPath"],str(raw))
            self.assertFalse((root/"data/transactions").exists())

    def test_bsv_native_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);root=p/"chisel_2026";stage=p/"stage";init(root)
            from archive_layout import stage_native_transaction
            txid="a"*64;block="b"*64;stamp=1796709070;height=976666
            tx={"coin":"bsv","txid":txid,"txidVerified":True,"blockHeight":height,"blockHash":block,"blockTime":stamp,
                "blockOrdinal":0,"size":1,"hex":"00"}
            raw=stage_native_transaction(root,stage,tx)
            self.assertEqual(raw,Path(f"bsv/976/976666/{txid}.tx"))
            preserve(root,stage,"bsv")
            self.assertEqual((root/raw).read_bytes(),b"\x00")
            row=json.loads((root/"data/index/portal.index.json").read_text())["transactions"][0]
            self.assertEqual(row["rawPath"],str(raw));self.assertEqual(row["archivePathBase"],"root")
            write(stage/"mvc/unrelated.json",{})
            with self.assertRaises(ValueError):
                preserve(root,stage,"bsv")
            self.assertFalse((root/"mvc/unrelated.json").exists())

    def test_bitcoin_root_and_rescan(self):
        raw,_=tx_bytes(True);tx=tw.decode(raw)
        txid=tx["txid"]
        row={"txid":txid,"status":{"confirmed":True,"block_time":1797000000,"block_height":979000,"block_hash":"ab"*32}}
        class Fake:
            def page(self,cursor):return [row] if cursor is None else []
            def get(self,path,binary=False):return raw
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"chisel_2026";init(root)
            state,records,examined=tw.plan_page(root,Fake(),"backfill")
            self.assertEqual(examined,1)
            self.assertEqual(tw.preserve(root,state,records),1);self.assertEqual(tw.preserve(root,state,records),0)
            saved=json.loads((root/tw.CATALOG).read_text())["transactions"][0]
            self.assertEqual(saved["rawPath"],f"bitcoin/979/979000/{txid}.json")
            self.assertEqual(saved["archivePathBase"],"root")
            self.assertFalse((root/"data/transactions").exists())
            self.assertEqual(str(block_path("evm",979000,0,"137",path_base=active_path_base(root))),"evm/137/979/979000")
