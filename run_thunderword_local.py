#!/usr/bin/env python3
"""Run the same bounded Thunderword scan locally or in GitHub Actions."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
CURSOR = Path("data/coverage/bitcoin/thunderword-scan.json")
TXID = re.compile(r"[0-9a-f]{64}")


def git(*args, capture=False):
    result = subprocess.run(["git", *args], cwd=ROOT, text=True,
                            check=True, capture_output=capture)
    return result.stdout.strip() if capture else None


def sync():
    if git("branch", "--show-current", capture=True) != "main":
        raise ValueError("Use main for automatic publication")
    if git("status", "--porcelain", capture=True):
        raise ValueError("Review and commit local changes before running with --push")
    git("pull", "--ff-only", "origin", "main")
    if git("rev-parse", "HEAD", capture=True) != git("rev-parse", "origin/main", capture=True):
        raise ValueError("Unpushed commits; review or push before resuming")


def scan(before):
    args = [sys.executable, str(ROOT / "thunderword_scan.py"), "--write"]
    if before:
        args += ["--before", before]
    with subprocess.Popen(args, cwd=ROOT, text=True, stdout=subprocess.PIPE) as proc:
        last = ""
        for line in proc.stdout:
            print(line, end="", flush=True)
            if line.strip():
                last = line
        if proc.wait():
            raise RuntimeError("Scanner failed; checkpoint not advanced")
    result = json.loads(last)
    next_before = result["nextBefore"]
    if next_before and (not TXID.fullmatch(next_before) or next_before == before):
        raise ValueError("Invalid or stalled pagination")
    return result


def publish(checkpoint):
    paths = []
    from archive_layout import active_path_base, ledger_root
    custody = ledger_root("bitcoin", active_path_base(ROOT))
    if (ROOT / custody).is_dir():
        paths.append(custody.as_posix())
    if checkpoint:
        paths.append(str(CURSOR))
    if paths:
        git("add", "--", *paths)
    if not git("diff", "--cached", "--name-only", capture=True):
        print("No changes; no commit or push.", flush=True)
        return
    git("commit", "-m", "Archive Bitcoin Thunderword scan")
    # Normal fast-forward push only; a failed push retains the local commit.
    git("push", "origin", "HEAD:main")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    # Accept the legacy debug launcher argument; the scanner now lives here.
    p.add_argument("--scanner", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--mode", choices=["head", "backfill"], default="head")
    p.add_argument("--before", help="Explicit starting TXID; bypass saved backfill cursor")
    p.add_argument("--pages", type=int, default=1)
    p.add_argument("--push", action="store_true")
    a = p.parse_args()
    if not 1 <= a.pages <= 20:
        p.error("--pages must be 1-20")
    if a.before and not TXID.fullmatch(a.before):
        p.error("Invalid --before TXID")
    tracked = a.mode == "backfill" and not a.before
    before = a.before
    for i in range(a.pages):
        if a.push:
            sync()
        if tracked:
            path = ROOT / CURSOR
            state = json.loads(path.read_text()) if path.exists() else {}
            if state.get("complete"):
                print("Annual backfill complete.", flush=True)
                return
            before = state.get("nextBefore")
            if before and not TXID.fullmatch(before):
                raise ValueError("Invalid saved cursor")
        result = scan(before)
        done = (result["received"] < 25 or not result["nextBefore"]
                or result["olderThanArchiveYear"] > 0)
        before = result["nextBefore"]
        if tracked:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps({"nextBefore": before, "complete": done}, indent=2) + "\n")
            temp.replace(path)
        if a.push:
            publish(tracked)
        if done:
            break


if __name__ == "__main__":
    main()
