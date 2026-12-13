#!/usr/bin/env python3
"""Publish bounded Thunderword slices using the same local/Actions runner."""
import argparse
from pathlib import Path
import subprocess
import sys

from run_mvc_local import sync, git
from thunderword_ingest import API, plan_page, preserve, CHECKPOINT, CATALOG, MANIFEST

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scanner",type=Path,required=True)
    p.add_argument("--mode",choices=["head","backfill","both"],default="both")
    p.add_argument("--pages",type=int,default=1)
    p.add_argument("--seconds",type=int,default=100)
    args=p.parse_args()
    if not 1<=args.pages<=10 or not 15<=args.seconds<=150:
        p.error("Invalid bounded slice")
    root=Path(__file__).resolve().parent
    catalog=args.scanner.resolve()/"tools/archive_weekly.py"
    if not catalog.is_file():
        p.error("Missing shared catalog generator")
    for _ in range(args.pages):
        for mode in (("head","backfill") if args.mode=="both" else (args.mode,)):
            sync(root)
            state,records,examined=plan_page(root,API(seconds=args.seconds),mode)
            git(root,"fetch","origin","main")
            if git(root,"rev-parse","HEAD",capture=True).strip()!=git(root,"rev-parse","origin/main",capture=True).strip():
                print("Remote archive advanced; no local writes; retry.",file=sys.stderr)
                return 75
            changed=preserve(root,state,records)
            paths=[str(CHECKPOINT)]
            if changed:
                subprocess.run([sys.executable,str(catalog),str(root),"--apply"],check=True)
                paths.extend([str(CATALOG),str(MANIFEST),"data/transactions/bitcoin",
                              "data/weekly.manifest.json","data/index/weekly"])
            git(root,"add","--",*paths)
            result=subprocess.run(["git","-C",str(root),"diff","--cached","--quiet"]).returncode
            if result==1:
                git(root,"commit","-m",f"Preserve BTC Main Thunderword {mode} slice ({changed} new records)")
                git(root,"push","origin","HEAD:main")
            elif result!=0:
                raise RuntimeError("Could not inspect staged changes")
            print(f"{mode}: {examined} examined, {len(records)} selected, {changed} new; cursor {state}",flush=True)
    return 0

if __name__=="__main__":
    sys.exit(main())
