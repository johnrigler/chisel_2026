"""Canonical annual custody paths; see AGENTS.md."""
from datetime import datetime, timezone
import json
import re
from pathlib import Path


def week_label(stamp):
    iso = datetime.fromtimestamp(stamp, timezone.utc).isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def block_path(coin, height, stamp=None, chain_id=None):
    if not re.fullmatch(r"[a-z0-9_-]+", coin) or type(height) is not int or height < 0:
        raise ValueError("Invalid ledger or height")
    base = Path("data/transactions") / coin
    if coin == "evm":
        if not re.fullmatch(r"[1-9][0-9]*", str(chain_id)):
            raise ValueError("Explicit EVM chain ID required")
        base /= str(chain_id)
    elif chain_id is not None:
        raise ValueError("Chain ID is only used for EVM")
    return base / str(height // 1000) / str(height)


def transaction_path(coin, height, stamp, txid):
    if not re.fullmatch(r"[0-9a-f]{64}", txid):
        raise ValueError("Invalid TXID")
    block = block_path(coin, height, stamp)
    return block / (txid + ".json")


def transaction_candidates(coin, height, stamp, txid):
    """Canonical first, then legacy partition, direct-height and weekly copies."""
    current = transaction_path(coin, height, stamp, txid)
    base = Path("data/transactions") / coin
    directories = (current.parent, base / str(height), base / week_label(stamp) / str(height))
    candidates = tuple(p for d in directories
                       for p in (d / current.name, d / txid[:2] / current.name))
    return tuple(dict.fromkeys(candidates))


def write_inventory(stage, coin, height, stamp, block_hash, merkle_root, ids, source):
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[0-9a-f]{64}", x) for x in ids):
        raise ValueError("Invalid transaction inventory")
    path = stage / block_path(coin, height, stamp) / "block.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"schema": "chisel-block-inventory-v1", "coin": coin,
           "height": height, "blockHash": block_hash, "blockTime": stamp,
           "calendarYear": datetime.fromtimestamp(stamp, timezone.utc).year,
           "isoWeek": week_label(stamp), "transactionCount": len(ids),
           "merkleRoot": merkle_root, "ordering": "consensus", "source": source,
           "txids": ids}
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path


def stage_transaction(root, stage, tx):
    """Keep existing published copies; use the current layout for new records."""
    coin, height, txid = tx["coin"], tx["blockHeight"], tx["txid"]
    relative = transaction_path(coin, height, tx["blockTime"], txid)
    for candidate in transaction_candidates(coin, height, tx["blockTime"], txid):
        existing = root / candidate
        if existing.is_file():
            if any(p.is_symlink() for p in [existing, *existing.parents]):
                raise ValueError("Symlink in custody path")
            old = json.loads(existing.read_text(encoding="utf-8"))
            if old.get("hex") != tx.get("hex") or old.get("blockHash") != tx.get("blockHash"):
                raise ValueError("Existing transaction conflicts: " + txid)
            target = stage / candidate
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(existing.read_bytes())
            return candidate
    target = stage / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(tx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return relative


def stage_native_transaction(root, stage, tx):
    from native_custody import stage_native
    coin, height, txid = tx["coin"], tx["blockHeight"], tx["txid"]
    candidates = tuple(p.with_suffix(".tx") for p in transaction_candidates(coin, height, tx["blockTime"], txid))
    relative = next((p for p in candidates if (root / p).exists()), candidates[0])
    return stage_native(root,stage,relative,tx,bytes.fromhex(tx["hex"]))
