"""Canonical annual custody paths; see AGENTS.md."""
from datetime import datetime, timezone
import json
import re
from pathlib import Path


MARKER = "archive-layout.json"
V2 = {"schema":"chisel-archive-layout-v2","pathBase":"root"}
NETWORKS = {"bitcoin":"bitcoin","bsv":"bsv","mvc":"mvc","litecoin":"litecoin","digibyte":"digibyte",
            "dogecoin":"dogecoin","ravencoin":"ravencoin","ecash":"xec","xec":"xec","evm":"evm",
            "litecointestnet":"litecoinTestnet","bsvtestnet":"bsvTestnet"}


def active_path_base(root):
    p=Path(root)/MARKER
    if p.is_symlink():
        raise ValueError("Symlinked archive layout marker")
    if not p.exists():
        return "data"
    def pairs(items):
        d=dict(items)
        if len(d)!=len(items):
            raise ValueError("Duplicate archive layout field")
        return d
    if not p.is_file() or p.stat().st_size>1024 or json.loads(p.read_text(),object_pairs_hook=pairs)!=V2:
        raise ValueError("Unrecognized archive layout marker")
    for old in ("data/transactions","ecash"):
        path=Path(root)/old
        if path.is_symlink() or (path.exists() and (not path.is_dir() or any(path.iterdir()))):
            raise ValueError("Mixed custody trees")
    return "root"


def archive_bucket(stamp):
    """Return the UTC calendar-year bucket or legacy for a confirmed stamp."""
    if type(stamp) is not int or stamp < 0:
        raise ValueError("Invalid archive block timestamp")
    try:
        year = datetime.fromtimestamp(stamp, timezone.utc).year
    except (ValueError, OSError, OverflowError) as exc:
        raise ValueError("Invalid archive block timestamp") from exc
    return str(year) if year >= 2019 else "legacy"


def archive_year_for_root(root):
    """An existing checkout name supplies the year; dates never select a root path."""
    name = Path(root).name
    if name == "chisel_legacy":
        return "legacy"
    match = re.fullmatch(r"chisel_([0-9]{4})", name)
    if not match or int(match[1]) < 2019:
        raise ValueError("Expected a configured annual archive or chisel_legacy")
    return match[1]


def checked_block_stamp(header, height, bucket):
    """Reject a mismatched header before transaction enumeration or custody IO."""
    if not isinstance(header, dict) or type(header.get("height")) is not int or header["height"] != height:
        raise ValueError("Block header height mismatch")
    for key in ("blockHash", "merkleRoot"):
        value = header.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
            raise ValueError("Invalid block header identity")
    if type(header.get("txCount")) is not int or header["txCount"] < 1:
        raise ValueError("Invalid block transaction count")
    stamp = header.get("timestamp")
    if type(stamp) is not int or stamp < 0:
        raise ValueError("Invalid block header timestamp")
    stamp //= 1000
    if archive_bucket(stamp) != bucket:
        raise ValueError("Block UTC year does not match target archive")
    return stamp


class PinnedBlockAPI:
    """Reuse the admitted header without making an extra provider request."""

    def __init__(self, api, height, header):
        self.api, self.path, self.header = api, "/block/" + str(height), dict(header)

    def get(self, path):
        return dict(self.header) if path == self.path else self.api.get(path)

    def request(self, *args, **kwargs):
        return self.api.request(*args, **kwargs)


def ledger_root(coin,path_base="data"):
    if path_base=="data" and re.fullmatch(r"[a-z0-9_-]+",coin):
        return Path("data/transactions")/coin
    if path_base=="root" and coin.lower() in NETWORKS:
        return Path(NETWORKS[coin.lower()])
    raise ValueError("Invalid ledger or path base")


def raw_path(relative,path_base):
    p=Path(relative)
    return p.as_posix() if path_base=="root" else p.relative_to("data").as_posix()


def week_label(stamp):
    iso = datetime.fromtimestamp(stamp, timezone.utc).isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def block_path(coin, height, stamp=None, chain_id=None, *, path_base="data"):
    if type(height) is not int or height < 0:
        raise ValueError("Invalid ledger or height")
    base = ledger_root(coin,path_base)
    if coin == "evm":
        if not re.fullmatch(r"[1-9][0-9]*", str(chain_id)):
            raise ValueError("Explicit EVM chain ID required")
        base /= str(chain_id)
    elif chain_id is not None:
        raise ValueError("Chain ID is only used for EVM")
    return base / str(height // 1000) / str(height)


def transaction_path(coin, height, stamp, txid, *, path_base="data"):
    if not re.fullmatch(r"[0-9a-f]{64}", txid):
        raise ValueError("Invalid TXID")
    block = block_path(coin, height, stamp, path_base=path_base)
    return block / (txid + ".json")


def transaction_candidates(coin, height, stamp, txid, *, path_base="data"):
    """Canonical first, then legacy partition, direct-height and weekly copies."""
    current = transaction_path(coin, height, stamp, txid, path_base=path_base)
    if path_base=="root":
        return (current,)
    base = ledger_root(coin,path_base)
    directories = (current.parent, base / str(height), base / week_label(stamp) / str(height))
    candidates = tuple(p for d in directories
                       for p in (d / current.name, d / txid[:2] / current.name))
    return tuple(dict.fromkeys(candidates))


def write_inventory(stage, coin, height, stamp, block_hash, merkle_root, ids, source, *, path_base="data"):
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[0-9a-f]{64}", x) for x in ids):
        raise ValueError("Invalid transaction inventory")
    path = stage / block_path(coin, height, stamp, path_base=path_base) / "block.json"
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
    path_base = active_path_base(root)
    relative = transaction_path(coin, height, tx["blockTime"], txid, path_base=path_base)
    for candidate in transaction_candidates(coin, height, tx["blockTime"], txid, path_base=path_base):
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
    candidates = tuple(p.with_suffix(".tx") for p in transaction_candidates(coin, height, tx["blockTime"], txid, path_base=active_path_base(root)))
    relative = next((p for p in candidates if (root / p).exists()), candidates[0])
    return stage_native(root,stage,relative,tx,bytes.fromhex(tx["hex"]))
