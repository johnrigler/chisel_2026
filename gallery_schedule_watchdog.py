#!/usr/bin/env python3
"""Plan recovery dispatches for existing gallery ingestion workflows."""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_time(value):
    if not isinstance(value, str) or not value:
        raise ValueError("missing chain update timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("chain update timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def should_dispatch(status, runs, now, stale_after):
    updated = parse_time(status.get("updatedAt"))
    active = any(run.get("status") in ("queued", "pending", "in_progress", "waiting", "requested") for run in runs)
    return now - updated >= stale_after and not active


def plan(status_doc, bsv_runs, mvc_runs, now=None, stale_minutes=45):
    now = now or datetime.now(timezone.utc)
    stale_after = timedelta(minutes=stale_minutes)
    chains = status_doc.get("chains")
    if not isinstance(chains, dict):
        raise ValueError("gallery status has no chains object")
    result = {}
    for chain, runs in (("bsv", bsv_runs), ("mvc", mvc_runs)):
        record = chains.get(chain)
        if not isinstance(record, dict):
            raise ValueError(f"gallery status missing {chain} chain")
        result[chain] = should_dispatch(record, runs, now, stale_after)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", required=True)
    parser.add_argument("--bsv-runs", required=True)
    parser.add_argument("--mvc-runs", required=True)
    parser.add_argument("--stale-minutes", type=int, default=45)
    args = parser.parse_args()
    if args.stale_minutes < 15:
        parser.error("stale-minutes must be at least 15")
    status = read_json(args.status)
    if status.get("schema") != "chisel-gallery-status-v1":
        raise ValueError("unsupported gallery status schema")
    bsv = read_json(args.bsv_runs).get("workflow_runs", [])
    mvc = read_json(args.mvc_runs).get("workflow_runs", [])
    if not isinstance(bsv, list) or not isinstance(mvc, list):
        raise ValueError("workflow run response is malformed")
    result = plan(status, bsv, mvc, stale_minutes=args.stale_minutes)
    lines = [f"{chain}={'true' if dispatch else 'false'}" for chain, dispatch in result.items()]
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
