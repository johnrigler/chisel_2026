"""Ledger-neutral selection slices. Storage and verification are adapter callbacks."""
import time
from email.utils import parsedate_to_datetime


def retry_after(exc):
    """Return only a validated Retry-After value, never arbitrary headers."""
    value = getattr(exc, 'headers', None)
    value = value.get('Retry-After', '') if value is not None else ''
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
        return int(value)
    if isinstance(value, str) and len(value) <= 64:
        try:
            stamp = parsedate_to_datetime(value)
            if stamp.tzinfo is not None:
                return stamp.isoformat()
        except (ValueError, TypeError, OverflowError):
            pass
    return None
from content_guard import restricted


def select_slice(ids, fetch_verified, classify, retain, *, start=0, native=False,
                 max_transactions=500, max_bytes=32_000_000,
                 max_file_bytes=80 * 1024 * 1024, deadline=float("inf"),
                 stop_on_rate_limit=False):
    """Return honest partial coverage. retain(tx) must durably stage one record."""
    import json
    if not 0 <= start <= len(ids):
        raise ValueError("Invalid start ordinal")
    selected, unavailable, observations = [], [], []
    ordinal, verified, size = start, 0, 0
    stop = "end"
    retry = None
    while ordinal < len(ids):
        if ordinal - start >= max_transactions or time.monotonic() >= deadline:
            stop = "scan-budget"
            break
        txid = ids[ordinal]
        if restricted(txid):
            # A policy exclusion is not a provider outage and carries no identity in diagnostics.
            observations.append({"ordinal": ordinal, "policyExcluded": True})
            ordinal += 1
            continue
        try:
            tx = fetch_verified(ordinal, txid)
            reasons = classify(tx)
        except (OSError, ValueError, KeyError) as exc:
            if stop_on_rate_limit and getattr(exc, "code", None) == 429:
                stop = "provider-rate-limit"
                retry = retry_after(exc)
                break
            if stop_on_rate_limit and isinstance(exc, TimeoutError):
                # A timed-out request is not an examined transaction.
                stop = "scan-budget"
                break
            unavailable.append({"ordinal": ordinal, "txid": txid, "reason": str(exc)[:300]})
            ordinal += 1
            continue
        observation = {"ordinal": ordinal, "txid": txid,
                       "size": tx.get("size"), "selectionReasons": reasons,
                       "preserved": False}
        if reasons:
            tx["selectionReasons"] = reasons
            n = len(bytes.fromhex(tx["hex"])) + 2048 if native else len((json.dumps(tx, ensure_ascii=False, indent=2) + "\n").encode())
            if n > max_file_bytes:
                unavailable.append({"ordinal": ordinal, "txid": txid, "reason": "individual transaction exceeds file budget"})
            elif size and size + n > max_bytes:
                stop = "selected-byte-budget"
                break
            else:
                retain(tx)
                selected.append(txid)
                observation["preserved"] = True
                size += n
        observations.append(observation)
        verified += 1
        ordinal += 1
    return {"startOrdinal": start, "nextOrdinal": ordinal,
            "enumerated": len(ids), "verified": verified, "selected": len(selected),
            "selectedTxids": selected, "unavailable": unavailable, "observations": observations,
            "stop": stop,
            **({"providerRetryAfter": retry} if stop == "provider-rate-limit" else {}),
            "complete": start == 0 and ordinal == len(ids) and not unavailable and verified == len(ids)}
