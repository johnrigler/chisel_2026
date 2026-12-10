#!/usr/bin/env python3
"""Generate static block pages from a prepared Chisel Pages tree."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import re

TXID = re.compile(r"(?:0x)?([0-9a-f]{64})", re.I)
NETWORK = re.compile(r"[a-z0-9_-]+")
PAGE_SIZE = 250
STYLE = """
:root{color-scheme:light dark;font:16px system-ui,sans-serif}
body{max-width:72rem;margin:0 auto;padding:1rem;line-height:1.45}
a{color:inherit;text-decoration:underline;text-underline-offset:3px}
nav{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0}
article{border-top:1px solid #8886;padding:.85rem 0}
code,pre{overflow-wrap:anywhere;white-space:pre-wrap}
small,.muted{opacity:.75}h2{font-size:1.1rem;margin:.3rem 0}
ul{padding-left:1.4rem}li{padding:.2rem 0}
"""


def obj(value):
    return value if isinstance(value, dict) else {}


def integer(*values):
    for value in values:
        if isinstance(value, bool):
            continue
        try:
            if isinstance(value, str):
                value = int(value, 16 if value.startswith("0x") else 10)
            if isinstance(value, int) and value >= 0:
                return value
        except ValueError:
            pass
    return None


def timestamp(value):
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat() if value else ""
    except (ValueError, OverflowError, OSError):
        return ""


def e(value):
    return escape(str(value), quote=True)


def link(path, label):
    return '<a href="' + e(path) + '">' + e(label) + "</a>"


def relative(page, target):
    return os.path.relpath(target, page.parent).replace(os.sep, "/")


def page(path, title, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>' + e(title) + '</title><style>' + STYLE +
        '</style></head><body>' + body + '</body></html>\n',
        encoding="utf-8")


def metadata(doc, hint):
    tx = obj(doc.get("tx")) or doc
    summary = obj(doc.get("summary"))
    status = obj(tx.get("status"))
    h = integer(tx.get("blockheight"), tx.get("blockHeight"), tx.get("height"),
                status.get("block_height"), tx.get("blockNumber"),
                summary.get("blockHeight"), hint.get("blockHeight"))
    t = integer(tx.get("blocktime"), tx.get("blockTime"),
                status.get("block_time"), tx.get("timeStamp"), tx.get("time"),
                summary.get("blockTime"), hint.get("blockTime"))
    size = integer(tx.get("size"), doc.get("size"),
                   summary.get("transactionBytes"), hint.get("transactionBytes"))
    blockhash = tx.get("blockhash") or tx.get("blockHash") or status.get("block_hash")
    if not isinstance(blockhash, str) or not TXID.fullmatch(blockhash):
        blockhash = None
    return tx, summary, h, t, size, blockhash


def preview(tx, summary, hint):
    texts = []
    for value in (summary.get("opReturnText"), hint.get("opReturnText")):
        if isinstance(value, str) and value and value not in texts:
            texts.append(value)
    count = 0
    outputs = tx.get("vout", [])
    for output in outputs if isinstance(outputs, list) else []:
        output = obj(output)
        script = obj(output.get("scriptPubKey"))
        raw = script.get("hex") or output.get("scriptpubkey") or ""
        if not isinstance(raw, str):
            continue
        if (raw.lower().startswith(("6a", "006a"))
                or script.get("type") == "nulldata"
                or output.get("scriptpubkey_type") == "op_return"):
            count += 1
            value = obj(script.get("opReturn")).get("text")
            if isinstance(value, str) and value and value not in texts:
                texts.append(value)
    return count, "\n".join(texts)[:3000]


def load_indexes(site):
    data = site / "data"
    manifest = json.loads((data / "manifest.json").read_text())
    paths = [manifest["defaultIndex"]] + [x["path"] for x in manifest.get("pages", [])]
    if manifest.get("promotedIndex"):
        paths.append(manifest["promotedIndex"])
    docs, hints = [], {}
    for name in dict.fromkeys(paths):
        path = (data / name).resolve()
        if not path.is_relative_to(data):
            raise ValueError("Index outside data")
        doc = json.loads(path.read_text())
        rows = doc if isinstance(doc, list) else doc["transactions"]
        docs.append((path, doc, rows))
        for row in rows:
            s = obj(row.get("summary"))
            coin = row.get("coin") or s.get("coin")
            txid = row.get("txid") or s.get("txid")
            match = TXID.fullmatch(str(txid))
            if match and isinstance(coin, str):
                chain = integer(row.get("chainId"), s.get("chainId"))
                key = (coin, chain if coin == "evm" else 0, match[1].lower())
                hints[key] = s
    return docs, hints


def generate(site):
    site = site.resolve()
    rawroot = site / "data/transactions"
    if not rawroot.is_dir():
        raise ValueError("Missing published transaction directory")
    docs, hints = load_indexes(site)
    blocks = defaultdict(dict)
    locations = defaultdict(list)
    errors = unknown = 0
    for path in sorted(rawroot.rglob("*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        parts = path.relative_to(rawroot).parts
        match = TXID.fullmatch(path.stem)
        if len(parts) < 2 or not match or not NETWORK.fullmatch(parts[0]):
            continue
        coin, txid = parts[0], match[1].lower()
        if coin.endswith(("_old", "-old")):
            continue
        chain = integer(parts[1]) if coin == "evm" and len(parts) >= 3 else 0
        if coin == "evm" and not chain:
            unknown += 1
            continue
        key = coin, chain, txid
        hint = hints.get(key, {})
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                raise ValueError("Expected object")
            tx, summary, h, t, size, blockhash = metadata(doc, hint)
            claimed = tx.get("txid") or tx.get("hash") or doc.get("txid")
            if not isinstance(claimed, str) or claimed.lower().removeprefix("0x") != txid:
                raise ValueError("TXID mismatch")
            if obj(tx.get("status")).get("confirmed") is False:
                unknown += 1
                continue
            if h is None:
                unknown += 1
                continue
            count, text = preview(tx, summary, hint)
            title = summary.get("title") or hint.get("title") or ""
            if not isinstance(title, str):
                title = ""
        except (OSError, UnicodeError, ValueError, TypeError):
            errors += 1
            continue
        record = (path, t, size, blockhash, count, text, title[:300])
        network = coin if coin != "evm" else f"evm/{chain}"
        previous = blocks[(network, h)].get(txid)
        # Prefer the height/byte location over a legacy or alternate copy.
        canonical = (parts[-2] == str(h) if coin == "mvc" else
                     parts[-3:-1] == (str(h), txid[:2]))
        if previous is None or canonical:
            blocks[(network, h)][txid] = record
        locations[key].append((h, path, canonical))

    # Repair stale references only in the generated Pages artifact.
    fixed = 0
    for path, doc, rows in docs:
        changed = False
        for row in rows:
            s = obj(row.get("summary"))
            coin = row.get("coin") or s.get("coin")
            match = TXID.fullmatch(str(row.get("txid") or s.get("txid")))
            chain = integer(row.get("chainId"), s.get("chainId"))
            if not match:
                continue
            candidates = locations.get((coin, chain if coin == "evm" else 0,
                                        match[1].lower()), [])
            if len({h for h, _, _ in candidates}) != 1:
                continue
            target = min(candidates, key=lambda x: (not x[2], str(x[1])))[1]
            raw = target.relative_to(site / "data").as_posix()
            if row.get("rawPath") != raw:
                row["rawPath"] = raw
                fixed += 1
                changed = True
        if changed:
            path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    from archive_layout import block_path
    networks = defaultdict(list)
    for network, h in blocks:
        networks[network].append(h)
    root = site / "blocks/index.html"
    for network, heights in sorted(networks.items()):
        heights.sort(reverse=True)
        chain_page = site / network / "index.html"
        chain_links = []
        for i, h in enumerate(heights):
            records = blocks[(network, h)]
            directory = site / network / str(h)
            first = directory / "index.html"
            chain_links.append("<li>" + link(relative(chain_page, first),
                               h) + f" · {len(records):,} preserved</li>")
            ids = sorted(records)
            times = sorted({r[1] for r in records.values() if r[1] is not None})
            hashes = sorted({r[3] for r in records.values() if r[3]})
            pages = (len(ids) + PAGE_SIZE - 1) // PAGE_SIZE
            for n in range(pages):
                dest = first if n == 0 else directory / f"page-{n+1}.html"
                nav = [link(relative(dest, root), "All chains"),
                       link(relative(dest, chain_page), network)]
                for j, label in ((i+1, "Previous archived block"),
                                 (i-1, "Next archived block")):
                    if 0 <= j < len(heights):
                        nav.append(link(f"../{heights[j]}/", label))
                if n:
                    nav.append(link("index.html" if n == 1 else f"page-{n}.html",
                                    "Previous page"))
                if n+1 < pages:
                    nav.append(link(f"page-{n+2}.html", "Next page"))
                body = "<nav>" + " ".join(nav) + "</nav>"
                body += f"<h1>{e(network.upper())} block {h}</h1>"
                body += f"<p>{len(ids):,} preserved transactions · page {n+1}/{pages}</p>"
                body += '<p class="muted">Archive selection, not a complete block inventory. TXID order, not consensus order.</p>'
                if times:
                    body += "<p>Recorded UTC: " + e(timestamp(times[0]))
                    if len(times) > 1:
                        body += " to " + e(timestamp(times[-1])) + " (multiple timestamps)"
                    body += "</p>"
                if network == "mvc" and len(times) == 1:
                    inventory = site / block_path("mvc", h, times[0]) / "block.json"
                    if inventory.is_file():
                        body += "<p>" + link(relative(dest, inventory), "Complete ordered TXID inventory (JSON)") + "</p>"
                        body += "<p>" + link(relative(dest, inventory.parent / "index.html"), "Physical week/block directory") + "</p>"
                if hashes:
                    body += "<p>Recorded block hash(es): <code>" + e(", ".join(hashes)) + "</code></p>"
                for txid in ids[n*PAGE_SIZE:(n+1)*PAGE_SIZE]:
                    raw, t, size, bh, count, text, title = records[txid]
                    body += "<article><h2>" + e(title or "Transaction") + "</h2>"
                    body += "<code>" + link(relative(dest, raw), txid) + "</code>"
                    body += "<p><small>" + (f"{size:,} bytes · " if size is not None else "")
                    body += f"{count} OP_RETURN output(s)</small></p>"
                    if text:
                        body += "<pre>" + e(text) + "</pre>"
                    elif count:
                        body += '<p class="muted">Data output; decoded text not available in source metadata.</p>'
                    body += "</article>"
                body += "<nav>" + " ".join(nav) + "</nav>"
                page(dest, f"{network} {h}", body)
        if network == "mvc":
            chain_links.insert(0, "<li>" + link(relative(chain_page, rawroot / "mvc/index.html"),
                                                  "Browse physical ISO-week directories") + "</li>")
        page(chain_page, network, "<nav>" + link(relative(chain_page, root),
             "All chains") + "</nav><h1>" + e(network) + "</h1><ul>" +
             "".join(chain_links) + "</ul>")
    body = "<nav>" + link("../", "Chisel Portal") + "</nav><h1>Archived blocks</h1><ul>"
    for network, heights in sorted(networks.items()):
        body += "<li>" + link(relative(root, site / network / "index.html"),
                              network) + f" · {len(heights):,} blocks</li>"
    body += f"</ul><p>Unassigned records: {unknown:,}; unreadable or invalid: {errors:,}.</p>"
    page(root, "Archived blocks", body)
    portal = site / "index.html"
    html = portal.read_text()
    html, count = re.subn(r"(<body\b[^>]*>)", r'\1<nav style="padding:.5rem"><a href="blocks/">Browse archived blocks</a></nav>',
                          html, count=1, flags=re.I)
    if count != 1:
        raise ValueError("Missing Portal body")
    portal.write_text(html)
    print(f"Static blocks: {len(blocks):,}; repaired portal paths: {fixed}; "
          f"unknown: {unknown}; invalid: {errors}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    generate(parser.parse_args().site)
