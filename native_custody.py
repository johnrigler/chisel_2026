"""Native transaction custody. Metadata is separate from original wire bytes."""
import hashlib
import json
import re
from content_guard import require_available


def metadata_path(path):
    return path.with_suffix(".meta.json")


def read_native_metadata(path):
    require_available(path.name)
    meta = json.loads(metadata_path(path).read_text(encoding="utf-8"))
    raw = path.read_bytes()
    if (meta.get("schema") != "chisel-native-transaction-v1" or
        meta.get("txid") != path.stem or meta.get("txidVerified") is not True or
        meta.get("size") != len(raw) or meta.get("wireSha256") != hashlib.sha256(raw).hexdigest()):
        raise ValueError("Native custody metadata or digest mismatch: " + str(path))
    return meta


def stage_native(root, stage, relative, tx, raw):
    """Caller independently verifies chain-specific TXID before staging."""
    require_available(relative.name, tx.get('txid'))
    if (relative.suffix != ".tx" or relative.stem != tx.get("txid") or
        not re.fullmatch(r"[0-9a-f]{64}", relative.stem) or tx.get("txidVerified") is not True or
        tx.get("size") != len(raw) or len(raw) > 80*1024*1024):
        raise ValueError("Unverified or invalid native transaction")
    meta = {k: tx[k] for k in ("coin","txid","size","version","blockHeight","blockHash","blockTime",
            "blockOrdinal","source","txidVerified","txidAlgorithm","selectionReasons") if k in tx}
    meta.update(schema="chisel-native-transaction-v1",wireSha256=hashlib.sha256(raw).hexdigest())
    for rel, content in ((relative,raw),(metadata_path(relative),(json.dumps(meta,sort_keys=True,separators=(",",":"))+"\n").encode())):
        target = stage / rel
        existing = root / rel
        if any(p.is_symlink() for p in (existing,*existing.parents,target,*target.parents)):
            raise ValueError("Symlink in native custody path")
        if existing.exists():
            if rel.suffix == ".tx" and existing.read_bytes() != raw:
                raise ValueError("Existing native transaction differs: " + str(rel))
            if rel.suffix == ".json":
                previous = read_native_metadata(root / relative)
                for key in ("coin","txid","size","blockHash","blockHeight","blockTime","wireSha256"):
                    if previous.get(key) != meta.get(key):
                        raise ValueError("Existing native metadata differs: " + key)
                content = existing.read_bytes()
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(content)
    return relative
