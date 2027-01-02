#!/usr/bin/env python3
"""Plan recovery dispatches for existing gallery ingestion and Pages workflows."""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


ACTIVE_STATES = ("queued", "pending", "in_progress", "waiting", "requested")
RETRYABLE_FAILURES = {"failure", "timed_out", "startup_failure"}
MAX_RETRY_MINUTES = 120


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_time(value):
    if not isinstance(value, str) or not value:
        raise ValueError("missing update timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("update timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def has_active_run(runs):
    return any(run.get("status") in ACTIVE_STATES for run in runs)


def retry_ready(runs, now):
    """Apply cross-run exponential backoff after consecutive failed attempts."""
    terminal = [run for run in runs if run.get("status") == "completed"]
    terminal.sort(
        key=lambda run: parse_time(run.get("updated_at") or run.get("created_at")),
        reverse=True,
    )
    failures = 0
    latest_failure = None
    for run in terminal:
        conclusion = run.get("conclusion")
        if conclusion in RETRYABLE_FAILURES:
            failures += 1
            if latest_failure is None:
                latest_failure = parse_time(run.get("updated_at") or run.get("created_at"))
        else:
            break
    if failures == 0:
        return True
    delay_minutes = min(15 * (2 ** (failures - 1)), MAX_RETRY_MINUTES)
    return now >= latest_failure + timedelta(minutes=delay_minutes)


def should_dispatch(status, runs, now, stale_after):
    updated = parse_time(status.get("updatedAt"))
    return (
        now - updated >= stale_after
        and not has_active_run(runs)
        and retry_ready(runs, now)
    )


def should_publish(bsv_runs, mvc_runs, pages_runs, main_sha, now):
    if has_active_run(bsv_runs) or has_active_run(mvc_runs) or has_active_run(pages_runs):
        return False
    if not pages_runs:
        return True
    latest = max(pages_runs, key=lambda run: parse_time(run.get("created_at")))
    if latest.get("conclusion") != "success":
        return now - parse_time(latest.get("created_at")) >= timedelta(minutes=15)
    return latest.get("head_sha") != main_sha


def plan(status_doc, bsv_runs, mvc_runs, pages_runs, main_sha, now=None, stale_minutes=45):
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
    result["pages"] = not (result["bsv"] or result["mvc"]) and should_publish(
        bsv_runs, mvc_runs, pages_runs, main_sha, now
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", required=True)
    parser.add_argument("--bsv-runs", required=True)
    parser.add_argument("--mvc-runs", required=True)
    parser.add_argument("--pages-runs", required=True)
    parser.add_argument("--main-sha", required=True)
    parser.add_argument("--stale-minutes", type=int, default=45)
    args = parser.parse_args()
    if args.stale_minutes < 15:
        parser.error("stale-minutes must be at least 15")
    status = read_json(args.status)
    if status.get("schema") != "chisel-gallery-status-v1":
        raise ValueError("unsupported gallery status schema")
    bsv = read_json(args.bsv_runs).get("workflow_runs", [])
    mvc = read_json(args.mvc_runs).get("workflow_runs", [])
    pages = read_json(args.pages_runs).get("workflow_runs", [])
    if not all(isinstance(value, list) for value in (bsv, mvc, pages)):
        raise ValueError("workflow run response is malformed")
    result = plan(status, bsv, mvc, pages, args.main_sha, stale_minutes=args.stale_minutes)
    lines = [f"{name}={'true' if dispatch else 'false'}" for name, dispatch in result.items()]
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
