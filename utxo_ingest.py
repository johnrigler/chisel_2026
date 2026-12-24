#!/usr/bin/env python3
"""Stage and preserve a single verified UTXO block; batch driver handles Git."""
import argparse
from pathlib import Path
from content_guard import restricted


BSV_REQUEST_DELAY = 3.0
BSV_SLICE_TRANSACTIONS = 12
BSV_FINAL_RESERVE_SECONDS = 20


def bsv_rate_limit(exc, phase):
    from selective_scan import retry_after
    retry = retry_after(exc)
    return UpstreamUnavailable(f"bsv HTTP 429 during {phase}; Retry-After={retry if retry is not None else 'unknown'}; will resume from last saved cursor")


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


def scan(root, stage, scanner, *, height_override=None, start=0, seconds=120, direction="backward", coin="mvc"):
    import json
    import sys
    import time
    import hashlib
    import subprocess
    from selective_scan import select_slice
    from archive_layout import (
        active_path_base, archive_year_for_root, checked_block_stamp,
        PinnedBlockAPI, write_inventory, stage_native_transaction,
    )
    bucket = archive_year_for_root(root)
    if bucket != "2026":
        # A history launcher must share quota/backoff and verified year anchors
        # with the active scanner before it can admit a historical slice.
        raise ValueError("Historical acquisition is not enabled for this launcher")
    sys.path.insert(0, str(scanner / "tools"))
    if coin not in ("mvc", "bsv"):
        raise ValueError("Unsupported scanner ledger")
    import importlib
    adapter = importlib.import_module(coin + "_skulker")
    cursor_name = ("verified-forward.json" if direction == "forward" else "verified-backward.json") if coin == "bsv" else ("forward.json" if direction == "forward" else "pilot.json")
    state = root / "data/coverage" / coin / cursor_name
    previous = json.loads(state.read_text()) if state.exists() else {}
    deadline = time.monotonic() + seconds
    # Conservative initial pacing for the throttled BSV endpoint. Reserve
    # final-header time before admitting any transaction requests. MVC is unchanged.
    slice_deadline = deadline - min(BSV_FINAL_RESERVE_SECONDS, seconds / 2) if coin == "bsv" else deadline
    api = adapter.API(BSV_REQUEST_DELAY, deadline=slice_deadline) if coin == "bsv" else adapter.API(.35)
    try:
        tip = api.get("/block/info")
        if tip.get("chain") != "main":
            raise ValueError("Expected mainnet")
        safe = int(tip["blocks"]) - 6
    except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
        if coin == "bsv" and getattr(exc, "code", None) == 429:
            raise bsv_rate_limit(exc, "tip read") from exc
        raise UpstreamUnavailable(f"{coin} tip unavailable: {exc}") from exc
    if coin == "bsv":
        sibling = state.with_name("verified-backward.json" if direction == "forward" else "verified-forward.json")
        sibling_state = json.loads(sibling.read_text()) if sibling.exists() else {}
        anchor = previous.get("anchorHeight", sibling_state.get("anchorHeight", min(safe, 976666)))
        previous.setdefault("anchorHeight", anchor)
        default_height = anchor if direction == "forward" else anchor - 1
    else:
        default_height = 202174 if direction == "forward" else 202173
    height = height_override if height_override is not None else previous.get("nextHeight", default_height)
    if type(height) is not int or height < 1:
        raise ValueError("Invalid checkpoint")
    if height_override is None:
        start = previous.get("nextOrdinal", 0)
    if type(start) is not int or start < 0:
        raise ValueError("Invalid checkpoint ordinal")
    if height > safe:
        raise CaughtUp(f"{coin} confirmed tip {safe}; next height {height}")
    p = stage / "data/coverage" / coin
    p.mkdir(parents=True, exist_ok=True)
    scanner_ref = subprocess.check_output(["git", "-C", str(scanner), "rev-parse", "HEAD"], text=True).strip()
    info = {"height": height, "source": adapter.BASE, "scannerRef": scanner_ref}
    try:
        header = api.get("/block/" + str(height))
        stamp = checked_block_stamp(header, height, bucket)
        block, ids = adapter.block_ids(PinnedBlockAPI(api, height, header), height)
        if any(block.get(key) != header.get(key) for key in
               ("height", "blockHash", "merkleRoot", "txCount", "timestamp")):
            raise ValueError("Block header changed during enumeration")
    except (OSError, ValueError, KeyError) as exc:
        if coin == "bsv" and getattr(exc, "code", None) == 429:
            raise bsv_rate_limit(exc, "block enumeration") from exc
        coverage = dict(info, complete=False, enumerationComplete=False,
                        startOrdinal=start, nextOrdinal=start, stop="enumeration-error",
                        error=str(exc)[:500], selectedTxids=[])
    else:
        if height_override is None and start:
            partial = previous.get("partial", {})
            if partial.get("blockHash") != block["blockHash"] or partial.get("enumerated") != len(ids):
                raise ValueError("Partial checkpoint no longer matches verified inventory")
        write_inventory(stage, coin, height, stamp, block["blockHash"],
                        block["merkleRoot"], ids, adapter.BASE, path_base=active_path_base(root))
        raw_source = None
        if coin == "bsv":
            from bsv_bulk import RawSource
            raw_source = RawSource(api, ids, batch_size=1)  # one transaction per paced request
        def fetch_verified(ordinal, txid):
            raw = (raw_source.raw(ordinal, txid) if raw_source is not None
                   else bytes.fromhex(api.get("/tx/" + txid + "/raw")["hex"]))
            if len(raw) > 80 * 1024 * 1024:
                raise ValueError(f"Individual raw transaction requires segmented storage: {len(raw)} bytes")
            tx = adapter.decode(raw)
            if tx["txid"] != txid:
                raise ValueError("TXID mismatch")
            tx.update(blockHeight=height, blockHash=block["blockHash"], blockTime=stamp,
                      blockOrdinal=ordinal, source=adapter.BASE, txidVerified=True)
            return tx
        coverage = select_slice(ids, fetch_verified, lambda tx: adapter.reasons(tx, 1000),
                                lambda tx: stage_native_transaction(root, stage, tx), start=start, deadline=slice_deadline, native=True,
                                max_transactions=BSV_SLICE_TRANSACTIONS if coin == "bsv" else 500,
                                stop_on_rate_limit=coin == "bsv")
        if coverage["stop"] == "provider-rate-limit":
            # Do not hit the provider again or publish a slice without a final header check.
            retry = coverage.get("providerRetryAfter")
            raise UpstreamUnavailable(f"{coin} HTTP 429 during transaction fetch; Retry-After={retry if retry is not None else 'unknown'}; will resume from last saved cursor")
        if raw_source is not None:
            coverage["rawTransport"] = {
                "batchAttempts": raw_source.attempts,
                "batchHits": raw_source.hits,
                "singleAttempts": raw_source.single,
                "requestDelaySeconds": BSV_REQUEST_DELAY,
                "maxTransactionsPerSlice": BSV_SLICE_TRANSACTIONS,
                "finalReserveSeconds": min(BSV_FINAL_RESERVE_SECONDS, seconds / 2),
            }
        coverage.update(info, blockHash=block["blockHash"], blockTime=stamp,
                        enumerationComplete=True)
        # The ordered inventory was Merkle-verified. Do not publish if a
        # known reorg invalidates that observation.
        if coin == "bsv":
            api.deadline = deadline
        try:
            current = api.get("/block/" + str(height)).get("blockHash")
        except (OSError, ValueError, KeyError) as exc:
            if coin == "bsv" and getattr(exc, "code", None) == 429:
                raise bsv_rate_limit(exc, "final header check") from exc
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
        existing = root / "data/coverage" / coin / (str(height) + ".json")
        if not existing.exists():
            (p / existing.name).write_text(json.dumps(receipt, indent=2) + "\n")
    # Content-address attempts so identical failed retries do not create new Git objects.
    payload = json.dumps(coverage, indent=2) + "\n"
    attempt_id = hashlib.sha256(payload.encode()).hexdigest()
    attempt = p / "attempts" / str(height) / (attempt_id + ".json")
    attempt.parent.mkdir(parents=True, exist_ok=True)
    attempt.write_text(payload)
    print(json.dumps(coverage, indent=2), flush=True)


def preserve(root, stage, coin="mvc"):
    if coin not in ("mvc", "bsv"):
        raise ValueError("Unsupported archive ledger")
    from archive_layout import active_path_base, ledger_root, raw_path
    path_base = active_path_base(root)
    custody = ledger_root(coin, path_base)
    coverage_dir = Path("data/coverage") / coin
    ticker = "SPACE" if coin == "mvc" else "BSV"
    import json
    import shutil
    import sys
    for item in sorted(p for p in stage.rglob("*") if p.is_file() and p.suffix in (".json",".tx")):
        relative = item.relative_to(stage)
        if not (relative.is_relative_to(custody) or relative.is_relative_to(coverage_dir)):
            raise ValueError("Unexpected path in ledger stage")
        if relative.is_relative_to(custody) and restricted(relative.name):
            continue
        target = root / relative
        if item.resolve() != item or target.resolve() != target:
            raise ValueError("Symlink in ledger stage or destination")
        if target.exists() and relative.as_posix() not in (f"data/coverage/{coin}/pilot.json", f"data/coverage/{coin}/forward.json", f"data/coverage/{coin}/verified-forward.json", f"data/coverage/{coin}/verified-backward.json"):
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
    for item in sorted((stage / custody).rglob("*")):
        if not item.is_file() or item.name == "block.json" or item.name.endswith(".meta.json") or item.suffix not in (".json",".tx"):
            continue
        if restricted(item.name):
            continue
        tx = read_native_metadata(item) if item.suffix == ".tx" else json.loads(item.read_text())
        txid = tx["txid"]
        raw = raw_path(item.relative_to(stage), path_base)
        if (coin, txid) in rows and rows[(coin, txid)].get("rawPath") == raw:
            continue
        old = rows.get((coin, txid), {})
        rows[(coin, txid)] = {
            **old,
            "txid": txid, "coin": coin, "ticker": ticker, "sourceId": coin,
            "rawPath": raw, "archivePathBase": path_base, "streamLabel": ticker + " archive",
            "summary": {**old.get("summary", {}), "txid": txid, "coin": coin, "ticker": ticker,
                        "blockTime": tx["blockTime"], "blockHeight": tx["blockHeight"],
                        "transactionBytes": tx.get("size"), "title": old.get("summary", {}).get("title", ticker + " transaction")},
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
    parser.add_argument("--coin", choices=["mvc", "bsv"], default="mvc")
    parser.add_argument("--direction", choices=["forward", "backward"], default="backward")
    args = parser.parse_args()
    if args.operation == "scan":
        if args.scanner is None:
            parser.error("scan requires --scanner")
        try:
            scan(args.root.resolve(), args.stage.resolve(), args.scanner.resolve(),
                 height_override=args.height, start=args.start_ordinal, seconds=args.seconds, direction=args.direction, coin=args.coin)
        except CaughtUp as exc:
            print(exc, flush=True)
            raise SystemExit(76)
    else:
        preserve(args.root.resolve(), args.stage.resolve(), coin=args.coin)


if __name__ == "__main__":
    main()
