import json
import tempfile
import unittest
from pathlib import Path
from utxo_ingest import preserve, checkpoint_after_slice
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
                from archive_layout import transaction_path
                relative = (transaction_path("mvc", height, receipt["blockTime"], txid)
                            if height == 10 else Path(f"data/transactions/mvc/{height}/{txid[:2]}/{txid}.json"))
                path = stage / relative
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


class CheckpointTests(unittest.TestCase):
    def slice(self, start, end, *, stop="scan-budget", unavailable=None, verified=None):
        return {"height": 10, "blockHash": "a" * 64, "blockTime": 1796709070,
                "source": "test", "scannerRef": "test", "enumerationComplete": True,
                "startOrdinal": start, "nextOrdinal": end, "enumerated": 3,
                "verified": end - start if verified is None else verified,
                "selectedTxids": [str(i) for i in range(start, end)],
                "unavailable": unavailable or [], "stop": stop}

    def test_resume_and_complete_across_batches(self):
        cursor, receipt = checkpoint_after_slice({"nextHeight": 10}, self.slice(0, 1))
        self.assertIsNone(receipt)
        self.assertEqual((cursor["nextHeight"], cursor["nextOrdinal"]), (10, 1))
        cursor = json.loads(json.dumps(cursor))
        cursor, receipt = checkpoint_after_slice(cursor, self.slice(1, 3, stop="end"))
        self.assertEqual((cursor["nextHeight"], cursor["nextOrdinal"]), (9, 0))
        self.assertNotIn("partial", cursor)
        self.assertEqual(receipt["selectedTxids"], ["0", "1", "2"])
        self.assertEqual(receipt["verified"], 3)
        self.assertEqual(cursor["lastCompleteHeight"], 10)

    def test_forward_checkpoint(self):
        cursor, receipt = checkpoint_after_slice({"nextHeight": 10}, self.slice(0, 3, stop="end"), "forward")
        self.assertEqual(cursor["nextHeight"], 11)
        self.assertEqual(receipt["height"], 10)

    def test_enumeration_and_final_check_do_not_advance(self):
        cursor, _ = checkpoint_after_slice({"nextHeight": 10}, self.slice(0, 1))
        for attempt in (dict(self.slice(1, 1), enumerationComplete=False),
                        self.slice(1, 3, stop="final-check-unavailable"),
                        self.slice(1, 1)):
            result, receipt = checkpoint_after_slice(cursor, attempt)
            self.assertIsNone(receipt)
            self.assertEqual(result, cursor)

    def test_unavailable_transaction_prevents_complete_receipt(self):
        cursor, _ = checkpoint_after_slice({"nextHeight": 10},
            self.slice(0, 1, unavailable=[{"ordinal": 0}], verified=0))
        cursor, receipt = checkpoint_after_slice(cursor, self.slice(1, 3, stop="end"))
        self.assertIsNone(receipt)
        self.assertEqual((cursor["nextHeight"], cursor["nextOrdinal"]), (9, 0))
        self.assertNotIn("lastCompleteHeight", cursor)

    def test_changed_block_rejected(self):
        cursor, _ = checkpoint_after_slice({"nextHeight": 10}, self.slice(0, 1))
        with self.assertRaises(ValueError):
            checkpoint_after_slice(cursor, dict(self.slice(1, 3), blockHash="b" * 64))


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


class NativeCustodyTests(unittest.TestCase):
    def test_preserve_native_and_metadata(self):
        from archive_layout import stage_native_transaction
        from native_custody import read_native_metadata
        with tempfile.TemporaryDirectory() as tmp:
            root, stage = Path(tmp)/"root", Path(tmp)/"stage"
            for name, value in (("data/index/portal.index.json", {"transactions":[]}),
                                ("data/manifest.json", {"records":0,"defaultIndex":"index/portal.index.json"})):
                p=root/name
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(json.dumps(value))
            tx={"coin":"mvc","txid":"a"*64,"hex":"0102","size":2,"txidVerified":True,
                "blockHeight":202173,"blockHash":"b"*64,"blockTime":1796709070,"blockOrdinal":0}
            rel=stage_native_transaction(root,stage,tx)
            self.assertEqual(rel.suffix,".tx")
            preserve(root,stage)
            self.assertEqual((root/rel).read_bytes(),b"\x01\x02")
            self.assertEqual(read_native_metadata(root/rel)["txid"],tx["txid"])
            self.assertEqual(json.loads((root/"data/index/portal.index.json").read_text())["transactions"][0]["rawPath"],rel.relative_to("data").as_posix())
            (root/rel).write_bytes(b"\x03\x04")
            with self.assertRaises(ValueError):
                read_native_metadata(root/rel)


class LayoutTests(unittest.TestCase):
    def test_iso_week_boundary(self):
        from archive_layout import week_label
        from datetime import datetime, timezone
        stamp = datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()
        self.assertEqual(week_label(stamp), "2026-W53")

    def test_mvc_partition_boundaries(self):
        from archive_layout import block_path, transaction_path
        stamp = 1796709070
        for height, partition in ((0, 0), (999, 0), (1000, 1),
                                  (202999, 202), (203000, 203)):
            expected = Path(f"data/transactions/mvc/{partition}/{height}")
            self.assertEqual(block_path("mvc", height, stamp), expected)
            self.assertEqual(transaction_path("mvc", height, stamp, "a" * 64),
                             expected / ("a" * 64 + ".json"))
        self.assertEqual(block_path("bsv", 1000, stamp),
                         Path("data/transactions/bsv/1/1000"))

    def test_bitcoin_partition_and_legacy_candidates(self):
        from archive_layout import transaction_candidates
        txid = "a" * 64
        base = Path("data/transactions/bitcoin")
        paths = transaction_candidates("bitcoin", 962050, 1796709070, txid)
        self.assertEqual(paths[0], base / "962/962050" / (txid + ".json"))
        for directory in ("962/962050", "962050", "2026-W50/962050"):
            self.assertIn(base / directory / (txid + ".json"), paths)
            self.assertIn(base / directory / "aa" / (txid + ".json"), paths)

    def test_inventory_is_independent_of_custody(self):
        from archive_layout import write_inventory, stage_transaction
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            stage = Path(tmp) / "stage"
            ids = ["a" * 64, "b" * 64]
            stamp = 1796709070
            inv = write_inventory(stage, "mvc", 10, stamp, "c" * 64, "d" * 64, ids, "test")
            self.assertEqual(inv.relative_to(stage).as_posix(),
                             "data/transactions/mvc/0/10/block.json")
            self.assertEqual(json.loads(inv.read_text())["txids"], ids)
            tx = {"coin": "mvc", "blockHeight": 10, "blockTime": stamp,
                  "blockHash": "c" * 64, "txid": ids[0], "hex": "00"}
            rel = stage_transaction(root, stage, tx)
            self.assertEqual(rel.parent, inv.relative_to(stage).parent)
            self.assertFalse((stage / rel.parent / (ids[1] + ".json")).exists())
            weekly = root / "data/transactions/mvc/2026-W50/10/aa" / (ids[0] + ".json")
            weekly.parent.mkdir(parents=True)
            weekly.write_text(json.dumps(tx))
            self.assertEqual(stage_transaction(root, stage, tx), weekly.relative_to(root))
            weekly.unlink()
            flat_weekly = weekly.parent.parent / (ids[0] + ".json")
            flat_weekly.write_text(json.dumps(tx))
            self.assertEqual(stage_transaction(root, stage, tx), flat_weekly.relative_to(root))
            flat_weekly.unlink()
            direct = root / "data/transactions/mvc/10" / (ids[0] + ".json")
            direct.parent.mkdir(parents=True)
            direct.write_text(json.dumps(tx))
            self.assertEqual(stage_transaction(root, stage, tx), direct.relative_to(root))
            direct.unlink()
            legacy = root / "data/transactions/mvc/10/aa" / (ids[0] + ".json")
            legacy.parent.mkdir(parents=True)
            legacy.write_text(json.dumps(tx))
            self.assertEqual(stage_transaction(root, stage, tx), legacy.relative_to(root))


class ScannerEntryTests(unittest.TestCase):
    def test_real_scan_entry_uses_initialized_adapter_for_both_ledgers(self):
        import hashlib
        import io
        import sys
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from unittest.mock import patch
        from utxo_ingest import scan

        raw = b"synthetic scanner startup fixture"
        txid = hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex()
        height = 10
        header = {"height": height, "blockHash": "d" * 64,
                  "merkleRoot": txid, "txCount": 1, "timestamp": 1796709070000}
        for coin, name, pace in (("bsv", "verified-forward.json", 3.0),
                                 ("mvc", "forward.json", .35)):
            with self.subTest(coin=coin), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "chisel_2026"
                stage = Path(tmp) / "stage"
                scanner = Path(tmp) / "scanner"
                cursor = root / "data/coverage" / coin / name
                cursor.parent.mkdir(parents=True)
                cursor.write_text(json.dumps({"nextHeight": height, "nextOrdinal": 0}))
                calls, initializations = [], []

                class API:
                    def __init__(self, delay, **kwargs):
                        self.delay = delay
                        self.deadline = kwargs.get("deadline", float("inf"))
                        initializations.append((delay, kwargs))
                    def get(self, path):
                        calls.append(path)
                        if path == "/block/info":
                            return {"chain": "main", "blocks": 100}
                        if path == "/block/" + str(height):
                            return dict(header)
                        if path == "/tx/" + txid + "/raw":
                            return {"hex": raw.hex()}
                        raise AssertionError("Unexpected synthetic API path")

                adapter = SimpleNamespace(API=API, BASE="https://fixture.invalid",
                    block_ids=lambda api, h: (api.get("/block/" + str(h)), [txid]),
                    decode=lambda data: {"txid": txid if data == raw else "bad", "size": len(data)},
                    reasons=lambda tx, threshold: [])
                # Invoke the production scan() entry with fake provider adapters.
                # No network request, real transaction or live archive is used.
                with patch.dict(sys.modules, {coin + "_skulker": adapter}), \
                     patch.object(sys, "path", list(sys.path)), \
                     patch("subprocess.check_output", return_value="fixture-revision"), \
                     redirect_stdout(io.StringIO()):
                    scan(root, stage, scanner, coin=coin, direction="forward", seconds=60)
                self.assertEqual(len(initializations), 1)
                self.assertEqual(initializations[0][0], pace)
                self.assertEqual("deadline" in initializations[0][1], coin == "bsv")
                self.assertEqual(calls, ["/block/info", "/block/10", "/tx/" + txid + "/raw", "/block/10"])
                result = json.loads((stage / "data/coverage" / coin / name).read_text())
                self.assertEqual((result["nextHeight"], result["nextOrdinal"]), (height + 1, 0))
                receipt = json.loads((stage / "data/coverage" / coin / "10.json").read_text())
                self.assertEqual((receipt["enumerated"], receipt["verified"], receipt["selected"]), (1, 1, 0))

    def test_bsv_pacing_caps_slice_and_reserves_final_check(self):
        import hashlib, io, sys
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from unittest.mock import patch
        from urllib.error import HTTPError
        from utxo_ingest import scan, UpstreamUnavailable
        from bsv_skulker import merkle
        raws = [("fixture %02d" % n).encode() for n in range(15)]
        ids = [hashlib.sha256(hashlib.sha256(r).digest()).digest()[::-1].hex() for r in raws]
        data = dict(zip(ids, raws))
        header = {"height": 10, "blockHash": "d"*64, "merkleRoot": merkle(ids),
                  "txCount": len(ids), "timestamp": 1796709070000}
        for limited in ("none", "transaction", "final"):
            with self.subTest(limited=limited), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)/"chisel_2026"
                stage = Path(tmp)/"stage"
                cursor = root/"data/coverage/bsv/verified-forward.json"
                cursor.parent.mkdir(parents=True)
                cursor.write_text(json.dumps({"nextHeight":10, "nextOrdinal":0}))
                calls, instances = [], []
                class API:
                    def __init__(self, delay, *, deadline):
                        self.delay, self.deadline = delay, deadline
                        instances.append(self)
                    def get(self, path):
                        calls.append((path, self.deadline))
                        if path == "/block/info":
                            return {"chain":"main","blocks":100}
                        if path == "/block/10":
                            if limited=="final" and len(calls)>2:
                                raise HTTPError("https://example.invalid",429,"limited",{"Retry-After":"60"},None)
                            return dict(header)
                        if path.startswith("/tx/"):
                            if limited=="transaction":
                                raise HTTPError("https://example.invalid",429,"limited",{"Retry-After":"60"},None)
                            return {"hex":data[path.split("/")[2]].hex()}
                        raise AssertionError(path)
                adapter=SimpleNamespace(API=API, BASE="https://fixture.invalid",
                    block_ids=lambda api,h:(api.get("/block/10"),ids),
                    decode=lambda raw:{"txid":hashlib.sha256(hashlib.sha256(raw).digest()).digest()[::-1].hex(),"size":len(raw)},
                    reasons=lambda tx, threshold:[])
                with patch.dict(sys.modules,{"bsv_skulker":adapter}), patch.object(sys,"path",list(sys.path)), \
                     patch("subprocess.check_output",return_value="fixture-revision"), \
                     patch("bsv_bulk.read_batch",side_effect=AssertionError("bulk not allowed")), redirect_stdout(io.StringIO()):
                    if limited=="none":
                        scan(root,stage,Path(tmp)/"scanner",coin="bsv",direction="forward",seconds=90)
                    else:
                        with self.assertRaisesRegex(UpstreamUnavailable,"Retry-After=60"):
                            scan(root,stage,Path(tmp)/"scanner",coin="bsv",direction="forward",seconds=90)
                self.assertEqual(instances[0].delay,3.0)
                tx_calls=[p for p,_ in calls if p.startswith("/tx/")]
                if limited=="transaction":
                    self.assertEqual(len(tx_calls),1)
                    self.assertEqual(len(calls),3)
                else:
                    self.assertEqual(len(tx_calls),12)
                    self.assertAlmostEqual(calls[-1][1]-calls[0][1],20)
                staged=stage/"data/coverage/bsv/verified-forward.json"
                if limited=="none":
                    result=json.loads(staged.read_text())
                    self.assertEqual((result["nextHeight"],result["nextOrdinal"]),(10,12))
                    self.assertEqual(result["partial"]["verified"],12)
                else:
                    self.assertFalse(staged.exists())



if __name__ == "__main__":
    unittest.main()
