#!/usr/bin/env python3
"""Build the archive's cascading HTML directory navigator after rendering."""
import argparse
from collections import defaultdict
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
import os
import shutil
import re

TXID = re.compile(r"(?:0x)?([0-9a-f]{64})\.json", re.I)
STYLE = """
:root{color-scheme:light dark;font:16px system-ui,sans-serif}
body{margin:1rem;line-height:1.5}a{color:inherit}
nav{display:flex;gap:1rem;flex-wrap:wrap;margin:.5rem 0 1rem}
ul{list-style:none;padding-left:0}li{padding:.2rem 0}
a{overflow-wrap:anywhere}small{opacity:.75}
code{overflow-wrap:anywhere}
"""


def e(value):
    return escape(str(value), quote=True)


def relative(page, target):
    return quote(os.path.relpath(target, page.parent).replace(os.sep, "/"),
                 safe="/")


def link(href, label, top=False):
    return ('<a href="' + e(href) + '"' +
            (' target="_top"' if top else '') + '>' + e(label) + '</a>')


def write_page(path, title, body, style=STYLE):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>' + e(title) + '</title><style>' + style +
        '</style></head><body>' + body + '</body></html>\n',
        encoding="utf-8")


def nav(page, site, parent=None):
    links = [link(relative(page, site / "browse.html"), "Directory home", True)]
    if parent:
        links.append(link(relative(page, parent), "../ Parent"))
    return '<nav>' + ' '.join(links) + '</nav>'


class Sources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            url = urlsplit(href)
            if not url.scheme and not url.netloc and TXID.fullmatch(
                    Path(unquote(url.path)).name):
                self.paths.append(unquote(url.path))


def prefix_pages(site):
    rawroot = site / "data/transactions"
    blocks = []
    for folder in sorted(site.iterdir()):
        if not folder.is_dir() or folder.name in (
                "data", "blocks", "vendor", "fixtures", "data-bundled", "mvc"):
            continue
        networks = ([p for p in folder.iterdir()
                     if p.is_dir() and p.name.isdecimal()]
                    if folder.name == "evm" else [folder])
        for network in networks:
            blocks += [p for p in network.iterdir() if p.is_dir()
                       and p.name.isdecimal() and (p / "index.html").is_file()]
    made = 0
    for block in blocks:
        groups = defaultdict(dict)
        pages = [block / "index.html"] + sorted(block.glob("page-*.html"))
        for page in pages:
            parser = Sources()
            parser.feed(page.read_text(encoding="utf-8"))
            for href in parser.paths:
                target = (page.parent / href).resolve()
                if not target.is_relative_to(rawroot) or not target.is_file():
                    continue
                match = TXID.fullmatch(target.name)
                txid = match[1].lower()
                groups[txid[:2]][txid] = target
        prefix_links = []
        for prefix, records in sorted(groups.items()):
            dest = block / prefix / "index.html"
            body = nav(dest, site, block / "index.html")
            body += "<h1>" + e(block.relative_to(site)) + "/" + prefix + "</h1>"
            body += f"<p>{len(records):,} preserved source records</p><ul>"
            for txid, target in sorted(records.items()):
                body += "<li>" + link(relative(dest, target), txid + ".json") + "</li>"
            write_page(dest, block.name + "/" + prefix, body + "</ul>")
            made += 1
            prefix_links.append(link(prefix + "/index.html", prefix))
        if prefix_links:
            page = block / "index.html"
            html = page.read_text(encoding="utf-8")
            section = '<details open><summary>TXID byte directories</summary><nav>'
            section += " ".join(prefix_links) + "</nav></details>"
            html = html.replace("</h1>", "</h1>" + section, 1)
            page.write_text(html, encoding="utf-8")
    return made


def directory_listing(folder, dest, site):
    entries = sorted((p for p in folder.iterdir() if not p.name.startswith(".")
                      and not p.is_symlink() and p != dest),
                     key=lambda p: (not p.is_dir(), p.name.lower()))
    parent = (site / "directory.html" if folder.parent == site else
              folder.parent / "index.html") if folder != site else None
    label = str(folder.relative_to(site)) if folder != site else "chisel_2026"
    body = nav(dest, site, parent) + "<h1>" + e(label) + "/</h1><ul>"
    for p in entries:
        if p.is_dir():
            body += "<li>" + link(relative(dest, p / "index.html"), p.name + "/") + "</li>"
        elif p.is_file():
            body += "<li>" + link(relative(dest, p), p.name) + (
                f" <small>{p.stat().st_size:,} bytes</small></li>")
    write_page(dest, label, body + "</ul>")


def generate(site):
    site = site.resolve()
    root = site / "index.html"
    portal = site / "portal.html"
    if portal.exists() or not root.is_file():
        raise ValueError("Expected a fresh assembled archive")
    shutil.copy2(root, portal)
    # Keep the interactive app at the same directory depth so its
    # relative assets and manifest references still resolve.
    html = portal.read_text(encoding="utf-8")
    html = html.replace('href="blocks/">Browse archived blocks',
                        'href="blocks/index.html">Browse archived blocks')
    html = html.replace('href="blocks/index.html">Browse archived blocks</a>',
                        'href="blocks/index.html">Browse archived blocks</a> · <a href="browse.html">Directory tree</a>', 1)
    portal.write_text(html, encoding="utf-8")
    root.write_text(html, encoding="utf-8")
    blocks = site / "blocks/index.html"
    html = blocks.read_text(encoding="utf-8")
    html = html.replace('href="../">Chisel Portal',
                        'href="../portal.html" target="_top">Chisel Portal')
    html = html.replace("<nav>", '<nav><a href="../index.html" target="_top">Archive home</a> ', 1)
    blocks.write_text(html, encoding="utf-8")

    made = prefix_pages(site)
    # Provide physical filesystem navigation too. Existing specialized
    # block/chain index pages are retained rather than overwritten.
    dirs = [p for p in site.rglob("*") if p.is_dir() and not p.is_symlink()
            and not any(part.startswith(".") for part in p.relative_to(site).parts)]
    for folder in sorted(dirs, key=lambda p: (-len(p.parts), str(p))):
        dest = folder / "index.html"
        if not dest.exists():
            directory_listing(folder, dest, site)
    directory_listing(site, site / "directory.html", site)

    # Service worker's navigation fallback should remain the Portal.
    worker = site / "service-worker.js"
    if worker.is_file():
        s = worker.read_text(encoding="utf-8")
        # Keep the interactive index.html as the root and offline shell.
        s = re.sub(r"(const CACHE = '[^']+)(';)", r"\g<1>-directory-v1\g<2>", s)
        # Directory navigation is network-first and must not turn
        # missing directories into a cached interactive application.
        s = s.replace("if (isNav) {\n        const shell", 
                      "if (isNav && (url.pathname.endsWith('/portal.html') || url.pathname.endsWith('/index.html') && url.pathname === new URL('./index.html',self.registration.scope).pathname || url.pathname === new URL('./',self.registration.scope).pathname)) {\n        const shell")
        worker.write_text(s, encoding="utf-8")

    outer = """<header><h1>chisel_2026</h1>
<nav><a href="directory.html" target="archive">Root directory</a>
<a href="blocks/index.html" target="archive">Block catalog</a>
<a href="portal.html">Chisel Portal</a>
<a href="directory.html">Unframed tree</a>
<a href="https://github.com/johnrigler/chisel_2026">GitHub source</a></nav>
<details open><summary>Archive notes and instructions</summary>
<p>Walk from chain to block; MVC exposes its selected transactions directly.\nOther chains may use TXID byte directories. Every directory has
an index.html. Use Parent to climb the filesystem; use Archive home to
reset. The block view shows preserved records, not necessarily every
transaction on the ledger. Source JSON links are original archive files.
The interactive Portal is the archive home page.</p>
<p>Pages are generated at publication time. The graphical renderer may
fall back to text when a record cannot be rendered. Refresh this outer
page to return to the root directory.</p></details></header>
<iframe name="archive" title="Archive directory tree" src="directory.html"
sandbox="allow-same-origin allow-top-navigation-by-user-activation allow-popups"></iframe>
<noscript><p><a href="directory.html">Browse directories directly</a></p></noscript>
<script>
// Existing compact record URLs and old Portal query links still work.
if (location.hash || new URLSearchParams(location.search).has("mode") ||
    new URLSearchParams(location.search).has("txid") ||
    new URLSearchParams(location.search).has("coin") ||
    new URLSearchParams(location.search).has("opreturn"))
  location.replace("portal.html"+location.search+location.hash);
</script>"""
    write_page(site / "browse.html", "chisel_2026 directories", outer, STYLE + """
body{margin:0;min-height:100vh;display:flex;flex-direction:column}
header{padding:.6rem 1rem;border-bottom:1px solid #8886}
h1{font-size:1.25rem;margin:0}header p{margin:.35rem 0;font-size:.875rem}
header nav{margin:.5rem 0}iframe{border:0;width:100%;flex:1;min-height:65vh}
""")
    print(f"Directory navigation: {len(dirs):,} directories; {made:,} byte pages")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    generate(parser.parse_args().site)
