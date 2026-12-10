#!/usr/bin/env python3
"""Stage and preserve a single verified MVC block; batch driver handles Git."""
import argparse
from pathlib import Path


def scan(root, stage, scanner):
    import datetime as dt
    import json
    from pathlib import Path
    import sys
    sys.path.insert(0, str(scanner / "tools"))
    import mvc_skulker as mvc
    state = root / "data/coverage/mvc/pilot.json"
    previous = json.loads(state.read_text()) if state.exists() else None
    height = previous["nextHeight"] if previous else 202173
    if type(height) is not int or height < 1:
        raise ValueError("Invalid checkpoint")
    api = mvc.API(.35)
    if previous and api.get("/block/" + str(previous["lastCompleteHeight"])).get("blockHash") != previous["lastBlockHash"]:
        raise ValueError("Previously completed block changed; checkpoint unchanged")
    tip = api.get("/block/info")
    if tip.get("chain") != "main" or height > int(tip["blocks"]) - 6:
        raise ValueError("Expected sufficiently confirmed MVC mainnet block")
    block, ids = mvc.block_ids(api, height)
    if len(ids) > 500:
        raise ValueError("Pilot limit: more than 500 transactions; checkpoint unchanged")
    stamp = int(block["timestamp"]) // 1000
    if dt.datetime.fromtimestamp(stamp, dt.timezone.utc).year != 2026:
        raise ValueError("Archive year boundary; no writes")
    selected = []
    size = 0
    for ordinal, txid in enumerate(ids):
        raw = bytes.fromhex(api.get("/tx/" + txid + "/raw")["hex"])
        if len(raw) > 2_000_000:
            raise ValueError("Pilot transaction byte limit exceeded")
        tx = mvc.decode(raw)
        if tx["txid"] != txid:
            raise ValueError("TXID mismatch")
        why = mvc.reasons(tx, 1000)
        if why:
            tx.update(blockHeight=height, blockHash=block["blockHash"],
                      blockTime=stamp, blockOrdinal=ordinal, source=mvc.BASE,
                      txidVerified=True, selectionReasons=why)
            size += len(json.dumps(tx).encode())
            if size > 32_000_000:
                raise ValueError("Pilot selected data byte limit exceeded")
            mvc.save(stage, tx)
            selected.append(txid)
    if api.get("/block/" + str(height)).get("blockHash") != block["blockHash"]:
        raise ValueError("Block changed during scan")
    coverage = {"height": height, "blockHash": block["blockHash"],
                "blockTime": stamp, "enumerated": len(ids), "verified": len(ids),
                "selected": len(selected), "selectedTxids": selected,
                "source": mvc.BASE, "scannerRef": "08b8d8e0dc8042114db5e23a9cc68ffcc2937086"}
    p = stage / "data/coverage/mvc"
    p.mkdir(parents=True, exist_ok=True)
    (p / (str(height) + ".json")).write_text(json.dumps(coverage, indent=2) + "\n")
    (p / "pilot.json").write_text(json.dumps({"nextHeight": height - 1,
        "lastCompleteHeight": height, "lastBlockHash": block["blockHash"]}, indent=2) + "\n")
    print(json.dumps(coverage, indent=2))


def preserve(root, stage):
    import json
    from pathlib import Path
    import shutil
    import sys
    for item in sorted(stage.rglob("*.json")):
        relative = item.relative_to(stage)
        target = root / relative
        if target.exists() and relative.as_posix() != "data/coverage/mvc/pilot.json":
            if target.is_symlink() or json.loads(target.read_text()) != json.loads(item.read_text()):
                raise ValueError("Existing record differs: " + str(relative))
            continue
        if any(p.is_symlink() for p in [target, *target.parents]):
            raise ValueError("Symlink in destination")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item, target)
    # Index the same selected records that were just preserved.
    catalog = root / "data/index/portal.index.json"
    index = json.loads(catalog.read_text())
    rows = {(row["coin"], row["txid"]): row for row in index["transactions"]}
    for item in sorted((stage / "data/coverage/mvc").glob("[0-9]*.json")):
        block = json.loads(item.read_text())
        for txid in block["selectedTxids"]:
            raw = f'transactions/mvc/{block["height"]}/{txid[:2]}/{txid}.json'
            rows[("mvc", txid)] = {
                "txid": txid, "coin": "mvc", "ticker": "SPACE", "sourceId": "mvc",
                "rawPath": raw, "streamLabel": "MVC archive",
                "summary": {"txid": txid, "coin": "mvc", "ticker": "SPACE",
                            "blockTime": block["blockTime"], "blockHeight": block["height"],
                            "title": "MVC transaction"},
            }
    index["transactions"] = list(rows.values())
    catalog.write_text(json.dumps(index, indent=2) + "\n")
    manifest = root / "data/manifest.json"
    doc = json.loads(manifest.read_text())
    doc["records"] = len(rows)
    manifest.write_text(json.dumps(doc, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["scan", "preserve"])
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--scanner", type=Path)
    args = parser.parse_args()
    if args.operation == "scan":
        if args.scanner is None:
            parser.error("scan requires --scanner")
        scan(args.root.resolve(), args.stage.resolve(), args.scanner.resolve())
    else:
        preserve(args.root.resolve(), args.stage.resolve())


if __name__ == "__main__":
    main()
