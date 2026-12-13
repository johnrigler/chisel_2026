#!/usr/bin/env python3
"""Run bounded MVC ingestion batches against the same committed cursor as Actions.

Requires a clean annual archive checkout on main and an adjacent Chisel checkout.
Pushes normally, never force-pushes or discards unpushed commits.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from mvc_ingest import scan, preserve, UpstreamUnavailable
from audit_mvc import audit


def git(root, *args, capture=False):
    return subprocess.run(["git","-C",str(root),*args],check=True,
                          text=True,capture_output=capture).stdout if capture else subprocess.run(
                              ["git","-C",str(root),*args],check=True)


def cursor(root, direction):
    p=root/"data/coverage/mvc"/("forward.json" if direction=="forward" else "pilot.json")
    doc=json.loads(p.read_text()) if p.exists() else {}
    return doc.get("nextHeight",202174 if direction=="forward" else 202173),doc.get("nextOrdinal",0)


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


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scanner",type=Path,required=True)
    p.add_argument("--direction", choices=["forward","backward"], default="forward")
    p.add_argument("--blocks",type=int,default=1,help="Maximum scan slices (1-20)")
    p.add_argument("--seconds",type=int,default=60,help="Time budget per slice (15-180)")
    args=p.parse_args()
    if not 1<=args.blocks<=20 or not 15<=args.seconds<=180:
        p.error("Invalid batch limits")
    root=Path(__file__).resolve().parent
    scanner=args.scanner.resolve()
    if not (scanner/"tools/mvc_skulker.py").is_file():
        p.error("Scanner checkout missing")
    sync(root)
    for _ in range(args.blocks):
        before=cursor(root,args.direction)
        with tempfile.TemporaryDirectory(prefix="chisel-mvc-") as tmp:
            stage=Path(tmp)
            try:
                scan(root,stage,scanner,seconds=args.seconds,direction=args.direction)
            except UpstreamUnavailable as exc:
                print(str(exc),file=sys.stderr,flush=True)
                return 75
            # If the remote writer advanced during the scan, leave the
            # committed cursor alone and discard the temporary staging data.
            git(root,"fetch","origin","main")
            if git(root,"rev-parse","HEAD",capture=True).strip()!=git(root,"rev-parse","origin/main",capture=True).strip():
                print("Remote archive advanced; staged slice discarded. Rerun to resume.",file=sys.stderr)
                return 75
            preserve(root,stage)
            audit(root)
            git(root,"add","--","data/coverage/mvc","data/transactions/mvc","data/index/portal.index.json","data/manifest.json")
            pending = subprocess.run(["git","-C",str(root),"diff","--cached","--quiet"]).returncode
            if pending == 1:
                git(root,"commit","-m",f"Preserve native MVC selection at {before[0]}:{before[1]}")
                git(root,"push","--quiet","origin","HEAD:main")
            elif pending != 0:
                raise RuntimeError("Unable to inspect staged changes")
            else:
                print("No new archive evidence; no commit or push.",flush=True)
        after=cursor(root,args.direction)
        print("Published checkpoint:",after,flush=True)
        if before==after:
            print("No checkpoint progress; ending batch.")
            return 75
        sync(root)
    return 0


if __name__=="__main__":
    sys.exit(main())
