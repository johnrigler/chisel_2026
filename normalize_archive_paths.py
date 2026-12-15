#!/usr/bin/env python3
"""Normalize tracked transaction custody, preserving bytes. Preview by default."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
from archive_layout import block_path

RECORD = re.compile(r"(?:0x)?([a-fA-F0-9]{64})(\.meta\.json|\.json|\.tx)$")
GENERATED = re.compile(r"index\.html|custody-page-[0-9]+\.html")
INVENTORY = {"block.json", "archive.json"}

def number(v):
    if isinstance(v, str):
        try:
            v = int(v, 16 if v.startswith("0x") else 10)
        except ValueError:
            return None
    return v if type(v) is int and v >= 0 else None

def metadata_height(doc):
    values = set()
    tx = doc.get("tx")
    for part in (doc, doc.get("summary"), tx, doc.get("status"),
                 tx.get("status") if isinstance(tx, dict) else None):
        if isinstance(part, dict):
            for key in ("blockHeight", "blockheight", "block_height", "blockNumber", "height"):
                h = number(part.get(key))
                if h is not None:
                    values.add(h)
    if len(values) > 1:
        raise ValueError("conflicting block heights")
    return next(iter(values), None)

def destination(root, rel):
    p = Path(rel)
    coin, *tail = p.parts[2:]
    chain = None
    if coin == "evm":
        if not tail or not tail[0].isdecimal():
            return None
        chain, tail = tail[0], tail[1:]
    name = tail[-1]
    m = RECORD.fullmatch(name)
    if not m and name not in INVENTORY:
        return None
    dirs = list(tail[:-1])
    if m and len(dirs) > 1 and dirs[-1].lower() == m[1][:2].lower():
        dirs.pop()
    h = number(dirs[-1]) if dirs else None
    # A year/prefix directory is not a block directory.
    if len(dirs) == 1 and dirs[0] == root.name.removeprefix("chisel_"):
        h = None
    if h is None:
        source = root / rel
        candidates = (source.with_suffix(".meta.json"), source.with_suffix(".json")) if source.suffix == ".tx" else (source,)
        for candidate in candidates:
            if candidate.is_file():
                h = metadata_height(json.loads(candidate.read_text(encoding="utf-8")))
                if h is not None:
                    break
    if h is None:
        return None
    name = m[1].lower() + m[2] if m else name
    return (block_path(coin, h, chain_id=chain) / name).as_posix()

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()

def rewrite(value, mapping):
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, list):
        return [rewrite(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: rewrite(v, mapping) for k, v in value.items()}
    return value

def normalize(root, apply=False):
    if apply and subprocess.check_output(["git","-C",str(root),"status","--porcelain","--","data"]).strip():
        raise ValueError("Data working tree must be clean before migration")
    tracked = subprocess.check_output(["git","-C",str(root),"ls-files","-z"]).decode().split("\0")
    groups = defaultdict(list)
    generated, unresolved = [], []
    for rel in tracked:
        if not rel.startswith("data/transactions/"):
            continue
        source = root / rel
        if not source.is_file() or any(p.is_symlink() for p in (source,*source.parents)):
            raise ValueError("missing or symlinked tracked path: "+rel)
        if GENERATED.fullmatch(source.name):
            generated.append(rel)
            continue
        try:
            target = destination(root, rel)
        except (OSError, ValueError, TypeError, AttributeError):
            target = None
        if target is None:
            unresolved.append(rel)
        else:
            groups[target].append(rel)
    moves, duplicates, conflicts = [], [], []
    mapping = {}
    for target, sources in sorted(groups.items()):
        if (root/target).exists() and target not in sources:
            raise ValueError("untracked target exists: "+target)
        sources.sort(key=lambda rel:(rel!=target,len(Path(rel).parts),rel))
        primary = sources[0]
        if primary != target:
            moves.append((primary,target))
        for old in sources:
            if old != target:
                mapping[old] = target
                mapping[old.removeprefix("data/")] = target.removeprefix("data/")
            if old == primary:
                continue
            if digest(root/old) == digest(root/primary):
                duplicates.append(old)
            else:
                if target.endswith((".tx",".meta.json")):
                    raise ValueError("conflicting native custody: "+target)
                quarantine = "data/archive-conflicts/"+old.removeprefix("data/transactions/")
                if (root/quarantine).exists():
                    raise ValueError("conflict destination exists: "+quarantine)
                conflicts.append((old,quarantine))
    report = {"moves":len(moves),"identicalDuplicates":len(duplicates),
              "conflictingCaptures":len(conflicts),"unresolvedFiles":len(unresolved),
              "unresolvedExamples":unresolved[:20],"generatedPages":len(generated)}
    print(json.dumps(report,indent=2),flush=True)
    if not apply:
        return report
    for old,new in moves+conflicts:
        target=root/new
        if any(p.is_symlink() for p in (target,*target.parents)):
            raise ValueError("symlink destination: "+new)
        target.parent.mkdir(parents=True,exist_ok=True)
        (root/old).rename(target)
    for old in duplicates:
        (root/old).unlink()
    if moves or conflicts or duplicates:
        for rel in generated:
            (root/rel).unlink()
        for folder in sorted((p for p in (root/"data/transactions").rglob("*") if p.is_dir()),key=lambda p:-len(p.parts)):
            if not any(folder.iterdir()):
                folder.rmdir()
    mutable = [root/"data/index/portal.index.json",root/"data/manifest.json"]
    mutable.extend((root/"data/coverage").rglob("*.json"))
    mutable.extend(root/p for p in groups if Path(p).name=="archive.json")
    for path in mutable:
        if not path.is_file():
            continue
        doc=json.loads(path.read_text(encoding="utf-8"))
        new=rewrite(doc,mapping)
        if new!=doc:
            path.write_text(json.dumps(new,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    normalize(a.archive.resolve(),a.apply)
