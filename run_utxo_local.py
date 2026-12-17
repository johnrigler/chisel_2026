#!/usr/bin/env python3
"""Run bounded UTXO ingestion batches against the same committed cursor as Actions.

Requires a clean annual archive checkout on main and an adjacent Chisel checkout.
Pushes normally, never force-pushes or discards unpushed commits.
"""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from utxo_ingest import scan, preserve, UpstreamUnavailable, CaughtUp


def git(root, *args, capture=False):
    return subprocess.run(["git","-C",str(root),*args],check=True,
                          text=True,capture_output=capture).stdout if capture else subprocess.run(
                              ["git","-C",str(root),*args],check=True)


def cursor(root, direction, coin="mvc"):
    p=root/"data/coverage"/coin/(("verified-forward.json" if direction=="forward" else "verified-backward.json") if coin=="bsv" else ("forward.json" if direction=="forward" else "pilot.json"))
    doc=json.loads(p.read_text()) if p.exists() else {}
    return doc.get("nextHeight", (202174 if direction=="forward" else 202173) if coin=="mvc" else None),doc.get("nextOrdinal",0)


def sync(root):
    if git(root,"branch","--show-current",capture=True).strip()!="main":
        raise ValueError("Local archive must be on main")
    if git(root,"status","--porcelain",capture=True).strip():
        raise ValueError("Archive checkout must be clean; review local changes")
    git(root,"fetch","origin","main")
    local=git(root,"rev-parse","HEAD",capture=True).strip()
    remote=git(root,"rev-parse","origin/main",capture=True).strip()
    if local!=remote:
        git(root,"merge","--ff-only","origin/main")
    if git(root,"rev-parse","HEAD",capture=True).strip()!=remote:
        raise ValueError("Unpushed local commits; review or push before resuming")


def main(default_coin=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scanner",type=Path,required=True)
    p.add_argument("--coin",choices=["mvc","bsv"],default=default_coin,required=default_coin is None)
    p.add_argument("--direction", choices=["forward","backward"], default="forward")
    p.add_argument("--blocks",type=int,default=1,help="Maximum scan slices (1-20)")
    p.add_argument("--seconds",type=int,default=60,help="Time budget per slice (15-180)")
    args=p.parse_args()
    if not 1<=args.blocks<=20 or not 15<=args.seconds<=180:
        p.error("Invalid batch limits")
    root=Path(__file__).resolve().parent
    scanner=args.scanner.resolve()
    if not (scanner/"tools"/(args.coin+"_skulker.py")).is_file():
        p.error("Scanner checkout missing")
    # Serialize the two local block workers over the same annual checkout.
    lockpath = Path(git(root,"rev-parse","--absolute-git-dir",capture=True).strip()) / "utxo-scan.lock"
    with lockpath.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Annual UTXO scan busy; retry later.",flush=True)
            return 75
        return run(root,scanner,args)


def run(root,scanner,args):
    print(f"{args.coin.upper()} {args.direction}: synchronizing annual archive",flush=True)
    sync(root)
    for _ in range(args.blocks):
        before=cursor(root,args.direction,args.coin)
        print(f"{args.coin.upper()} checkpoint {before}; scanning up to {args.seconds}s",flush=True)
        with tempfile.TemporaryDirectory(prefix=f"chisel-{args.coin}-") as tmp:
            stage=Path(tmp)
            try:
                scan(root,stage,scanner,seconds=args.seconds,direction=args.direction,coin=args.coin)
            except CaughtUp as exc:
                print(str(exc),flush=True)
                return 0
            except UpstreamUnavailable as exc:
                print(str(exc),file=sys.stderr,flush=True)
                return 75
            # If the remote writer advanced during the scan, leave the
            # committed cursor alone and discard the temporary staging data.
            git(root,"fetch","origin","main")
            if git(root,"rev-parse","HEAD",capture=True).strip()!=git(root,"rev-parse","origin/main",capture=True).strip():
                print("Remote archive advanced; staged slice discarded. Rerun to resume.",file=sys.stderr)
                return 75
            preserve(root,stage,coin=args.coin)
            if args.coin == "mvc":
                from audit_mvc import audit
                audit(root)
            paths = [f"data/coverage/{args.coin}", "data/index/portal.index.json", "data/manifest.json"]
            from archive_layout import active_path_base, ledger_root
            custody = ledger_root(args.coin, active_path_base(root))
            if (root / custody).is_dir():
                paths.append(custody.as_posix())
            git(root,"add","--",*paths)
            pending = subprocess.run(["git","-C",str(root),"diff","--cached","--quiet"]).returncode
            if pending == 1:
                git(root,"commit","-m",f"Preserve native {args.coin.upper()} selection at {before[0]}:{before[1]}")
                git(root,"push","--quiet","origin","HEAD:main")
            elif pending != 0:
                raise RuntimeError("Unable to inspect staged changes")
            else:
                print("No new archive evidence; no commit or push.",flush=True)
        after=cursor(root,args.direction,args.coin)
        print("Published checkpoint:",after,flush=True)
        if before==after:
            print("No checkpoint progress; ending batch.")
            return 75
        sync(root)
    return 0


if __name__=="__main__":
    sys.exit(main())
