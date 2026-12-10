import json
import tempfile
import unittest
from pathlib import Path
from mvc_ingest import preserve
from audit_mvc import audit


class PreserveTests(unittest.TestCase):
    def test_two_blocks_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "archive"
            stage = Path(tmp) / "stage"
            def write(path, value):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(value))
            write(root / "data/index/portal.index.json", {"transactions": []})
            write(root / "data/manifest.json", {"defaultIndex": "index/portal.index.json", "records": 0})
            for height in (10, 9):
                import shutil
                if stage.exists():
                    shutil.rmtree(stage)
                txid = f"{height:064x}"
                blockhash = f"{height + 100:064x}"
                receipt = {"height": height, "blockHash": blockhash, "blockTime": 1796709070,
                           "enumerated": 1, "verified": 1, "selected": 1, "selectedTxids": [txid]}
                raw = {"coin": "mvc", "txid": txid, "txidVerified": True, "blockHeight": height,
                       "blockHash": blockhash, "blockTime": receipt["blockTime"], "blockOrdinal": 0}
                path = stage / f"data/transactions/mvc/{height}/{txid[:2]}/{txid}.json"
                write(path, raw)
                write(stage / f"data/coverage/mvc/{height}.json", receipt)
                write(stage / "data/coverage/mvc/pilot.json", {"nextHeight": height - 1,
                      "lastCompleteHeight": height, "lastBlockHash": blockhash})
                preserve(root, stage)
                audit(root)
            manifest = json.loads((root / "data/manifest.json").read_text())
            self.assertEqual(manifest["records"], 2)
            self.assertEqual(json.loads((root / "data/coverage/mvc/pilot.json").read_text())["nextHeight"], 8)
            raw["blockHash"] = "f" * 64
            write(path, raw)
            with self.assertRaises(ValueError):
                preserve(root, stage)


class SelectionTests(unittest.TestCase):
    def test_sparse_block_no_selection(self):
        from selective_scan import select_slice
        r = select_slice(["a"], lambda i, t: {"txid": t}, lambda tx: [], self.fail)
        self.assertTrue(r["complete"])
        self.assertEqual(r["selected"], 0)

    def test_budget_and_independent_revisit(self):
        from selective_scan import select_slice
        saved = []
        def fetch(i, t):
            return {"txid": t, "payload": "a" * 150}
        ids = ["a", "b", "c"]
        r = select_slice(ids, fetch, lambda tx: ["size"], saved.append, max_bytes=300)
        self.assertEqual(r["nextOrdinal"], 1)
        self.assertFalse(r["complete"])
        self.assertEqual([x["txid"] for x in saved], ["a"])
        r = select_slice(ids, fetch, lambda tx: ["size"], saved.append, start=1)
        self.assertEqual(r["nextOrdinal"], 3)
        self.assertEqual([x["txid"] for x in saved], ids)

    def test_failed_transaction_does_not_block_next(self):
        from selective_scan import select_slice
        saved = []
        def fetch(i, t):
            if i == 0:
                raise ValueError("missing")
            return {"txid": t}
        r = select_slice(["a", "b"], fetch, lambda tx: ["size"], saved.append)
        self.assertFalse(r["complete"])
        self.assertEqual(r["unavailable"][0]["ordinal"], 0)
        self.assertEqual(r["selectedTxids"], ["b"])


if __name__ == "__main__":
    unittest.main()
