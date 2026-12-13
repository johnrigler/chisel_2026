#!/usr/bin/env python3
"""Stage and preserve a single verified MVC block; batch driver handles Git."""
import argparse
from pathlib import Path


class UpstreamUnavailable(RuntimeError):
    """Retryable upstream metadata failure; no archive writes are safe."""


class CaughtUp(UpstreamUnavailable):
    """No sufficiently confirmed block yet."""


def checkpoint_after_slice(previous, coverage, direction="backward"):
    """Advance only over a checked slice; combine contiguous verified slices."""
    height = coverage["height"]
    start = previous.get("nextOrdinal", 0)
    cursor = dict(previous, nextHeight=height, nextOrdinal=start,
                  lastExaminedHeight=height)
    if not coverage["enumerationComplete"] or coverage["stop"] == "final-check-unavailable":
        return cursor, None
    if coverage["startOrdinal"] != start:
        raise ValueError("Slice does not match checkpoint ordinal")
    end = coverage["nextOrdinal"]
    count = coverage["enumerated"]
    if not 0 <= start <= end <= count:
        raise ValueError("Invalid checkpoint slice bounds")
    prior = previous.get("partial")
    if start:
        if not prior or prior["blockHash"] != coverage["blockHash"] or prior["enumerated"] != count:
            raise ValueError("Partial checkpoint does not match block inventory")
    else:
        prior = {"verified": 0, "selectedTxids": [], "hasUnavailable": False}
    if end == start and end != count:
        return cursor, None
    selected = prior["selectedTxids"] + coverage["selectedTxids"]
    if len(selected) != len(set(selected)):
        raise ValueError("Repeated selection across slices")
    aggregate = {
        "blockHash": coverage["blockHash"], "enumerated": count,
        "verified": prior["verified"] + coverage["verified"],
        "selectedTxids": selected,
        "hasUnavailable": prior["hasUnavailable"] or bool(coverage["unavailable"]),
    }
    if end < count:
        cursor.update(nextOrdinal=end, partial=aggregate)
        return cursor, None
    cursor.update(nextHeight=height + (1 if direction == "forward" else -1), nextOrdinal=0)
    cursor.pop("partial", None)
    # Unavailable transactions remain documented in attempts for explicit revisit;
    # never describe such a block as completely verified.
    if aggregate["hasUnavailable"] or aggregate["verified"] != count:
        return cursor, None
    receipt = {key: coverage[key] for key in ("height", "blockHash", "blockTime", "source", "scannerRef")}
    receipt.update(enumerated=count, verified=count, selected=len(selected), selectedTxids=selected)
    cursor.update(lastCompleteHeight=height, lastBlockHash=coverage["blockHash"])
    return cursor, receipt


def scan(root, stage, scanner, *, height_override=None, start=0, seconds=120, direction="backward"):
    import datetime as dt
    import json
    import sys
    import time
    import hashlib
    import subprocess
    from selective_scan import select_slice
    from archive_layout import write_inventory, stage_native_transaction
    sys.path.insert(0, str(scanner / "tools"))
    import mvc_skulker as mvc
    cursor_name = "forward.json" if direction == "forward" else "pilot.json"
    state = root / "data/coverage/mvc" / cursor_name
    previous = json.loads(state.read_text()) if state.exists() else {}
    height = height_override if height_override is not None else previous.get("nextHeight", 202174 if direction == "forward" else 202173)
    if type(height) is not int or height < 1:
        raise ValueError("Invalid checkpoint")
    if height_override is None:
        start = previous.get("nextOrdinal", 0)
    if type(start) is not int or start < 0:
        raise ValueError("Invalid checkpoint ordinal")
    deadline = time.monotonic() + seconds
    api = mvc.API(.35)
    try:
        tip = api.get("/block/info")
        confirmed = tip.get("chain") == "main" and height <= int(tip["blocks"]) - 6
    except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise UpstreamUnavailable(f"MVC tip unavailable at height {height}: {exc}") from exc
    if tip.get("chain") == "main" and height > int(tip["blocks"]) - 6:
        raise CaughtUp(f"MVC confirmed tip {int(tip['blocks']) - 6}; next height {height}")
    if not confirmed:
        raise UpstreamUnavailable(f"Expected sufficiently confirmed MVC mainnet block: height={height}, tip={str(tip)[:500]}")
    p = stage / "data/coverage/mvc"
    p.mkdir(parents=True, exist_ok=True)
    scanner_ref = subprocess.check_output(["git", "-C", str(scanner), "rev-parse", "HEAD"], text=True).strip()
    info = {"height": height, "source": mvc.BASE, "scannerRef": scanner_ref}
    try:
        block, ids = mvc.block_ids(api, height)
    except (OSError, ValueError, KeyError) as exc:
        coverage = dict(info, complete=False, enumerationComplete=False,
                        startOrdinal=start, nextOrdinal=start, stop="enumeration-error",
                        error=str(exc)[:500], selectedTxids=[])
    else:
        if height_override is None and start:
            partial = previous.get("partial", {})
            if partial.get("blockHash") != block["blockHash"] or partial.get("enumerated") != len(ids):
                raise ValueError("Partial checkpoint no longer matches verified inventory")
        stamp = int(block["timestamp"]) // 1000
        if dt.datetime.fromtimestamp(stamp, dt.timezone.utc).year != 2026:
            raise ValueError("Archive year boundary; no writes")
        write_inventory(stage, "mvc", height, stamp, block["blockHash"],
                        block["merkleRoot"], ids, mvc.BASE)
        def fetch_verified(ordinal, txid):
            raw = bytes.fromhex(api.get("/tx/" + txid + "/raw")["hex"])
            if len(raw) > 80 * 1024 * 1024:
                raise ValueError(f"Individual raw transaction requires segmented storage: {len(raw)} bytes")
            tx = mvc.decode(raw)
            if tx["txid"] != txid:
                raise ValueError("TXID mismatch")
            tx.update(blockHeight=height, blockHash=block["blockHash"], blockTime=stamp,
                      blockOrdinal=ordinal, source=mvc.BASE, txidVerified=True)
            return tx
        coverage = select_slice(ids, fetch_verified, lambda tx: mvc.reasons(tx, 1000),
                                lambda tx: stage_native_transaction(root, stage, tx), start=start, deadline=deadline, native=True)
        coverage.update(info, blockHash=block["blockHash"], blockTime=stamp,
                        enumerationComplete=True)
        # The ordered inventory was Merkle-verified. Do not publish if a
        # known reorg invalidates that observation.
        try:
            current = api.get("/block/" + str(height)).get("blockHash")
        except (OSError, ValueError, KeyError) as exc:
            coverage.update(complete=False, stop="final-check-unavailable", error=str(exc)[:500])
        else:
            if current != block["blockHash"]:
                raise ValueError("Block changed during scan")
    receipt = None
    if height_override is None:
        cursor, receipt = checkpoint_after_slice(previous, coverage, direction)
        (p / cursor_name).write_text(json.dumps(cursor, indent=2) + "\n")
    elif coverage["complete"]:
        receipt = {key: coverage[key] for key in (
            "height", "blockHash", "blockTime", "enumerated", "verified", "selected",
            "selectedTxids", "source", "scannerRef")}
    if receipt is not None:
        existing = root / "data/coverage/mvc" / (str(height) + ".json")
        if not existing.exists():
            (p / existing.name).write_text(json.dumps(receipt, indent=2) + "\n")
    # Content-address attempts so identical failed retries do not create new Git objects.
    payload = json.dumps(coverage, indent=2) + "\n"
    attempt_id = hashlib.sha256(payload.encode()).hexdigest()
    attempt = p / "attempts" / str(height) / (attempt_id + ".json")
    attempt.parent.mkdir(parents=True, exist_ok=True)
    attempt.write_text(payload)
    print(json.dumps(coverage, indent=2), flush=True)


def preserve(root, stage):
    import json
    from pathlib import Path
    import shutil
    import sys
    for item in sorted(p for p in stage.rglob("*") if p.is_file() and p.suffix in (".json",".tx")):
        relative = item.relative_to(stage)
        target = root / relative
        if target.exists() and relative.as_posix() not in ("data/coverage/mvc/pilot.json", "data/coverage/mvc/forward.json"):
            if target.is_symlink() or (target.read_bytes() != item.read_bytes() if item.suffix == ".tx" else json.loads(target.read_text()) != json.loads(item.read_text())):
                raise ValueError("Existing record differs: " + str(relative))
            continue
        if any(p.is_symlink() for p in [target, *target.parents]):
            raise ValueError("Symlink in destination")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item, target)
    # Catalog is derived from independently preserved transaction files,
    # not from complete block receipts.
    catalog = root / "data/index/portal.index.json"
    manifest = root / "data/manifest.json"
    try:
        index = json.loads(catalog.read_text())
        doc = json.loads(manifest.read_text())
        rows = {(row["coin"], row["txid"]): row for row in index["transactions"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("Catalog unavailable; raw records preserved:", exc, file=sys.stderr)
        return
    from native_custody import read_native_metadata
    for item in sorted((stage / "data/transactions/mvc").rglob("*")):
        if not item.is_file() or item.name == "block.json" or item.name.endswith(".meta.json") or item.suffix not in (".json",".tx"):
            continue
        tx = read_native_metadata(item) if item.suffix == ".tx" else json.loads(item.read_text())
        txid = tx["txid"]
        raw = item.relative_to(stage / "data").as_posix()
        if ("mvc", txid) in rows and rows[("mvc", txid)].get("rawPath") == raw:
            continue
        old = rows.get(("mvc", txid), {})
        rows[("mvc", txid)] = {
            **old,
            "txid": txid, "coin": "mvc", "ticker": "SPACE", "sourceId": "mvc",
            "rawPath": raw, "streamLabel": "MVC archive",
            "summary": {**old.get("summary", {}), "txid": txid, "coin": "mvc", "ticker": "SPACE",
                        "blockTime": tx["blockTime"], "blockHeight": tx["blockHeight"],
                        "transactionBytes": tx.get("size"), "title": old.get("summary", {}).get("title", "MVC transaction")},
        }
    index["transactions"] = list(rows.values())
    catalog.write_text(json.dumps(index, indent=2) + "\n")
    doc["records"] = len(rows)
    manifest.write_text(json.dumps(doc, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["scan", "preserve"])
    parser.add_argument("root", type=Path)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--scanner", type=Path)
    parser.add_argument("--height", type=int)
    parser.add_argument("--start-ordinal", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--direction", choices=["forward", "backward"], default="backward")
    args = parser.parse_args()
    if args.operation == "scan":
        if args.scanner is None:
            parser.error("scan requires --scanner")
        try:
            scan(args.root.resolve(), args.stage.resolve(), args.scanner.resolve(),
                 height_override=args.height, start=args.start_ordinal, seconds=args.seconds, direction=args.direction)
        except CaughtUp as exc:
            print(exc, flush=True)
            raise SystemExit(76)
    else:
        preserve(args.root.resolve(), args.stage.resolve())


if __name__ == "__main__":
    main()
