#!/usr/bin/env python3
"""Read one confirmed Bitcoin Main Thunderword history page.

Default: preview only. --write saves provider JSON in the existing year layout.
No git, database, block scan, or dependencies beyond the Python standard library.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

from archive_layout import active_path_base, transaction_path, transaction_candidates

ADDRESS = "1111111111111111111114oLvT2"
BASE = "https://mempool.space/api"
TXID = re.compile(r"[0-9a-f]{64}")


def get_page(before):
    url = f"{BASE}/address/{ADDRESS}/txs/chain"
    if before:
        url += "/" + before
    request = Request(url, headers={"User-Agent": "Chisel-Thunderword/1"})
    with urlopen(request, timeout=30) as response:
        page = json.load(response)
    if not isinstance(page, list) or len(page) > 25:
        raise ValueError("Unexpected history page")
    return page


from content_guard import restricted, require_available


def record(tx):
    txid = tx["txid"]
    require_available(txid)
    status = tx["status"]
    if not TXID.fullmatch(txid) or status.get("confirmed") is not True:
        raise ValueError("Expected confirmed transaction")
    stamp, height, block_hash = (status[k] for k in
                                 ("block_time", "block_height", "block_hash"))
    if type(stamp) is not int or stamp <= 0 or type(height) is not int or height < 0:
        raise ValueError("Invalid block metadata")
    if not TXID.fullmatch(block_hash):
        raise ValueError("Invalid block hash")
    # Require the queried marker to appear in an input or output.
    if not (any(v.get("scriptpubkey_address") == ADDRESS for v in tx["vout"])
            or any((v.get("prevout") or {}).get("scriptpubkey_address") == ADDRESS
                   for v in tx["vin"])):
        raise ValueError("Transaction does not reference the Main Thunderword")
    return dict(tx, coin="bitcoin", blockHeight=height, blockHash=block_hash,
                blockTime=stamp, source=BASE, thunderword=ADDRESS,
                txidVerified=False, custodyFormat="provider-json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", help="Last TXID from the previous page")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.before and not TXID.fullmatch(args.before):
        parser.error("--before must be a lowercase 64-character TXID")
    root = Path(__file__).resolve().parent
    year = int(root.name.removeprefix("chisel_"))
    path_base = active_path_base(root)
    page = get_page(args.before)
    records = [record(tx) for tx in page if not restricted(tx.get('txid'))]
    if len({r["txid"] for r in records}) != len(records):
        raise ValueError("Duplicate transactions in page")
    written = 0
    outside = 0
    older = 0
    for tx in records:
        record_year = datetime.fromtimestamp(tx["blockTime"], timezone.utc).year
        if record_year != year:
            outside += 1
            older += int(record_year < year)
            continue
        txid, height, stamp = tx["txid"], tx["blockHeight"], tx["blockTime"]
        path = root / transaction_path("bitcoin", height, stamp, txid, path_base=path_base)
        exists = any((root / p).exists() for p in transaction_candidates(
            "bitcoin", height, stamp, txid, path_base=path_base))
        if args.write and not exists:
            if any(p.is_symlink() for p in (path, *path.parents)):
                raise ValueError("Symlink in custody path")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as f:
                json.dump(tx, f, ensure_ascii=False, indent=2)
                f.write("\n")
            written += 1
        print(json.dumps({"txid": txid, "height": height, "exists": exists,
                          "opReturn": [v["scriptpubkey"] for v in tx["vout"]
                                       if v.get("scriptpubkey_type") == "op_return"],
                          "path": str(path.relative_to(root))}), flush=True)
    print(json.dumps({"received": len(records), "written": written,
                      "outsideArchiveYear": outside, "olderThanArchiveYear": older,
                      "nextBefore": records[-1]["txid"] if records else None,
                      "mode": "write" if args.write else "preview"}), flush=True)


if __name__ == "__main__":
    main()
