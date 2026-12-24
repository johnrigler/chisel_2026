# Chisel 2026

Public UTC calendar year archive. [Browse the archive](https://johnrigler.github.io/chisel_2026/).

## MVC / SPACE

Initial public API observation: [2026-12-08](data/observations/mvc/2026-12-08.json). This is provider metadata, not a transaction or a claim of scanned coverage.

The [GitHub-native MVC ingestion pilot](.github/workflows/mvc-ingest.yml) examines up to 20 blocks per run, with bounded transaction slices. Selected transactions are independently stored in the canonical thousand-block partition tree for new records. Complete block receipts are optional; partial attempts record the next ordinal, missing transactions and stop reason under data/coverage/mvc/attempts/. The backward cursor moves past partial or unavailable blocks. Manually revisit any height with the workflow height and start_ordinal inputs without moving that cursor. A scan slice is pushed as a unit, so a hard runner interruption before its push can still lose staged work.

- [Current checkpoint](data/coverage/mvc/pilot.json)
- [Per-block coverage receipts](data/coverage/mvc/)
- [Portal index](data/index/portal.index.json)
- [Actions](https://github.com/johnrigler/chisel_2026/actions)

Selected records follow [the archive path contract](AGENTS.md):

    data/transactions/mvc/<height // 1000>/<height>/block.json
    data/transactions/mvc/<height // 1000>/<height>/<txid>.json

UTC calendar year determines the repository. ISO week is metadata only.
All new UTXO records use the partition/block/file layout, with no TXID-byte
directory. Existing legacy files remain readable without duplication.
Use [archive_layout.py](archive_layout.py) for executable path resolution.

Each block.json records every enumerated TXID in verified consensus order,
with height, hash, UTC timestamp, Merkle root and provenance, independently
of selection. The scan-attempt receipts record sizes and selection reasons
for interrogated transactions; unknown sizes remain unknown. Even a block
with zero retained transactions may have an inventory. The physical
directory pages expose these files without SQLite or FileProxy.

A complete receipt means the scanner enumerated and verified all transactions in that attempt, not that every transaction was retained. The 32 MB target is a slice budget, not a block limit; an individual JSON file up to 80 MiB can be retained alone. Larger individual records are deferred pending binary/segmented support. Empty selections create no transaction payload files; the inventory remains useful. A partial scan does not block examination of another height.

The local archive build reports coverage audit inconsistencies rather than making that audit a prerequisite for publication. Other existing build checks remain in force. Run that same consistency check locally without dependencies:

    python3 audit_mvc.py

The check validates stored metadata and references; it does not independently rederive transaction IDs or Merkle roots. Those checks belong to ingestion.

## Optional local ingestion

The [MVC Skulker](https://github.com/johnrigler/chisel/blob/08b8d8e0dc8042114db5e23a9cc68ffcc2937086/tools/mvc_skulker.py) is also usable from a Chisel checkout, with annual repositories in ~/mnt:

    python3 tests/test_mvc_skulker.py -v
    python3 tools/mvc_skulker.py --start 202173 --blocks 1
    python3 tools/mvc_skulker.py --start 202173 --blocks 100 --archives ~/mnt

The first scan is dry-run; the last writes local files only. Review and index local selections before committing. Coordinate with the GitHub pilot to avoid concurrent conflicting writes. Local hardware and rigler.org are optional for the pilot, not required.

## Shared JavaScript enrichment

The ingestion job runs `node enrich_mvc.cjs . /path/to/pinned/chisel` before and after scanning. It uses Chisel's shared browser transform, writes derived public MetaID text and image metadata into the catalog, and extracts complete signature-matched raster payloads under `data/assets/mvc/`. The asset name includes its SHA-256 digest. Raw transactions remain unchanged. It is incremental and requires no npm packages or FileProxy. Actual resized thumbnails and broader MetaID variants are not yet implemented. The archive pins the same core revision for ingestion and Pages.


## Local publication (rigler.org, Chromebook or other Linux host)

The MVC ingestion workflow is independent of publication and remains scheduled.
It continues preserving and enriching data while a local host is offline.
The browser can read the live annual manifest from GitHub without a Pages build.

Pull both existing checkouts (review any dirty local files first):

    git -C ~/mnt/chisel pull --ff-only
    git -C ~/mnt/chisel_2026 pull --ff-only

Prepare and stage the publication using the pinned core revision, not the
moving Chisel main branch:

    python3 ~/mnt/chisel/tools/publish_archive.py ~/mnt/chisel_2026 --apply --skip-render

This first-pass option needs Python 3.9+ and Node.js (24 recommended), but
not Chromium. It builds the interactive portal and base static block/directory
HTML. The native graphical renderer and its browser contract checks are
skipped explicitly. For the full renderer, install Playwright 1.56.1 and
Chromium locally, set CHISEL_PLAYWRIGHT to its installed package path, and
omit --skip-render.

Add --enrich if you want the incremental MVC worker to process the saved
transactions before publication; it uses shared Chisel JavaScript. Review
and stage its changed index and MVC asset files separately before committing.
The publication tool never stages raw ledger records or working databases.

    cd ~/mnt/chisel_2026
    git diff --cached --stat
    git status --short
    git commit -m 'Publish local Chisel 2026 reader'
    git push origin main

The root is the locally generated site with relative annual data and block
views. Serve it through a dedicated public-only static directory or IPFS
export; do not expose a Git checkout including .git or private working files
through an unfiltered web server. The docs/ directory is the lightweight
Pages reader. Its manifest points to the annual repository's raw public data,
so a new data-only push does not require Pages to deploy again. It intentionally
does not contain the full static block tree, which remains in the repository.
The existing custom Pages workflow now only publishes the committed docs/
directory and does not perform ingestion or rendering.

The first local publication must be committed before the new Pages workflow
can succeed. To use traditional branch publication instead, select Deploy
from a branch, main, /docs in Settings > Pages, then disable the custom Pages
workflow to avoid duplicate deployments. Ingestion remains independent.
GitHub Pages hosting limits still apply; the reader has a 200 MiB budget.


## Main Thunderword address ingestion (Bitcoin)

The standalone scanner queries confirmed history for the zero-HASH160
P2PKH address `1111111111111111111114oLvT2` using mempool.space.
It archives provider JSON (not independently verified raw transaction bytes)
for the UTC calendar year of this repository. It does not establish block
coverage.

Preview or save one page without Git:

    python3 thunderword_scan.py
    python3 thunderword_scan.py --write

The same publishing wrapper runs locally and in the
[scheduled workflow](.github/workflows/thunderword-ingest.yml):

    python3 run_thunderword_local.py --mode head --push
    python3 run_thunderword_local.py --mode backfill --pages 10 --push

Each page is committed and pushed if anything changed. Backfill resumes from
`data/coverage/bitcoin/thunderword-scan.json`, separate from the legacy raw
scanner cursor, and stops at the year boundary or end of history. Head mode
starts at the newest page. The hosted job polls one head page every 30 minutes;
a burst of more than 25 new records between polls requires additional paging.
Use `--before TXID` for explicit paging without changing the backfill cursor.
Without `--push` the wrapper writes locally but does not commit or push.
Use a clean main checkout for publishing. Concurrent remote updates can
reject a normal push; review and reconcile the retained local commit, never
force-push. Archive index maintenance is separate. No FileProxy is required.

## Shared BSV / MVC Skulker

Both ledgers use the same staged block scan, native custody and directional checkpoint worker. BSV uses the Chisel WhatsOnChain adapter, with its own TXID algorithm and Merkle verification. Start forward at the former BSV head anchor 976666 (or the six-block-lagged tip if lower), then optionally backfill from the adjacent earlier height. The verified cursors use separate filenames, preserving any old provider-only forward checkpoint. The cursor does not claim older imported BSV history is complete.

    python3 run_bsv_local.py --scanner ../chisel --direction forward --blocks 1 --seconds 60
    python3 run_bsv_local.py --scanner ../chisel --direction backward --blocks 1 --seconds 60

The hosted workflow uses the same runner, serializes publication with MVC, and polls every 15 minutes. BSV starts conservatively with three seconds between provider requests, one transaction per raw fetch, and at most 12 transactions examined in a 90-second scheduled slice (20 seconds reserved for final header verification). A 429 terminates the slice without advancing its committed cursor; a locally exhausted request budget leaves that ordinal retryable. The logs retain a validated Retry-After value when available. The original bulk transport remains available for future tuning after stable runs, not enabled on this scan path. MVC pacing is unchanged. Existing Mogwai SQLite custody is not deleted or migrated. The earlier annual provider-position-only BSV workflow is retired; its source remains in Git history.

## Physical archive maintenance

The operator accepts old physical links breaking. Use the canonical [path contract](AGENTS.md). The serialized archive-indexes workflow normalizes tracked paths and rebuilds its internal catalogs. Preview locally with `python3 normalize_archive_paths.py .`. A clean, synchronized checkout is required for `--apply`.
