#!/usr/bin/env python3
"""Run shared address scanner against this archive, optionally commit and push."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
def run(*args):
    subprocess.run([str(x) for x in args],cwd=ROOT,check=True)
def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args],text=True).strip()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scanner",type=Path,default=ROOT.parent/"chisel")
    p.add_argument("--mode",choices=["head","backfill"],default="backfill")
    p.add_argument("--pages",type=int,default=1)
    p.add_argument("--push",action="store_true")
    a=p.parse_args()
    if a.push:
        if git("branch","--show-current")!="main" or git("status","--porcelain"):
            p.error("Use clean main checkout for automatic push")
        run("git","pull","--ff-only","origin","main")
        if git("rev-parse","HEAD")!=git("rev-parse","origin/main"):p.error("Unpushed commits")
    scanner=a.scanner.resolve()
    run(sys.executable,scanner/"tools/thunderword_skulker.py",ROOT,"--mode",a.mode,"--pages",a.pages)
    run(sys.executable,scanner/"tools/archive_weekly.py",ROOT,"--apply")
    if a.push:
        run("git","add","--","data/coverage/bitcoin","data/index/portal.index.json","data/manifest.json","data/weekly.manifest.json","data/index/weekly")
        if (ROOT/"data/transactions/bitcoin").is_dir():run("git","add","--","data/transactions/bitcoin")
        if git("diff","--cached","--name-only"):
            run("git","commit","-m","Preserve BTC Main Thunderword address scan")
            run("git","push","origin","HEAD:main")
if __name__=="__main__":main()
