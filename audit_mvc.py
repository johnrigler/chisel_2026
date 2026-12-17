#!/usr/bin/env python3
"""Check MVC coverage receipts against the published index and raw files."""
import json
import re
import sys
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def audit(root):
    from archive_layout import active_path_base, raw_path, transaction_candidates
    path_base = active_path_base(root)
    data = root / "data"
    coverage = data / "coverage" / "mvc"
    if not coverage.exists():
        return
    manifest = read(data / "manifest.json")
    rows = read(data / manifest["defaultIndex"])["transactions"]
    index = {}
    for row in rows:
        key = (row["coin"], row["txid"])
        require(key not in index, f"Duplicate catalog record: {key}")
        index[key] = row
    require(manifest["records"] == len(rows), "Manifest record count differs from index")
    receipts = {}
    selected = set()
    for path in sorted(coverage.glob("[0-9]*.json")):
        receipt = read(path)
        height = receipt["height"]
        ids = receipt["selectedTxids"]
        require(type(height) is int and path.stem == str(height),
                f"Invalid receipt height: {path}")
        require(re.fullmatch(r"[0-9a-f]{64}", receipt["blockHash"]),
                f"Invalid block hash: {height}")
        require(type(receipt["enumerated"]) is int and
                receipt["verified"] == receipt["enumerated"] >= len(ids) and
                receipt["selected"] == len(ids) == len(set(ids)),
                f"Inconsistent receipt counts: {height}")
        receipts[height] = receipt
        ordinals = set()
        for txid in ids:
            require(re.fullmatch(r"[0-9a-f]{64}", txid) and txid not in selected,
                    f"Invalid or repeated selected TXID: {txid}")
            selected.add(txid)
            row = index.get(("mvc", txid))
            paths = {raw_path(p,path_base) for p in
                     transaction_candidates("mvc", height, receipt["blockTime"], txid,path_base=path_base)}
            paths |= {p.removesuffix(".json") + ".tx" for p in paths}
            require(row is not None and row["rawPath"] in paths and row.get("archivePathBase","data")==path_base,
                    f"Missing or incorrect catalog path: {txid}")
            summary = row["summary"]
            require(summary["blockHeight"] == height and
                    summary["blockTime"] == receipt["blockTime"],
                    f"Catalog metadata differs from receipt: {txid}")
            path = (root if path_base=="root" else data) / row["rawPath"]
            require(path.resolve()==path,"Symlinked MVC archive custody")
            if path.suffix == ".tx":
                from native_custody import read_native_metadata
                raw = read_native_metadata(path)
            else:
                raw = read(path)
            require(raw["coin"] == "mvc" and raw["txid"] == txid and
                    raw["txidVerified"] is True and
                    raw["blockHeight"] == height and
                    raw["blockHash"] == receipt["blockHash"] and
                    raw["blockTime"] == receipt["blockTime"],
                    f"Raw metadata differs from receipt: {txid}")
            ordinal = raw["blockOrdinal"]
            require(type(ordinal) is int and 0 <= ordinal < receipt["enumerated"] and
                    ordinal not in ordinals, f"Invalid block ordinal: {txid}")
            ordinals.add(ordinal)
    pilot = coverage / "pilot.json"
    if pilot.exists():
        checkpoint = read(pilot)
        height = checkpoint.get("lastCompleteHeight")
        if height is not None:
            require(height in receipts and checkpoint["lastBlockHash"] == receipts[height]["blockHash"],
                    "Pilot checkpoint does not match its completed receipt")
        require(type(checkpoint["nextHeight"]) is int, "Invalid scan cursor")
    require(not receipts or pilot.exists(), "Coverage exists without pilot checkpoint")
    print(f"MVC archive audit: {len(receipts)} receipts, {len(selected)} selected records")


if __name__ == "__main__":
    audit(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent)
