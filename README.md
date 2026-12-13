# Chisel 2026

Public UTC calendar year archive. [Browse the archive](https://johnrigler.github.io/chisel_2026/).

## MVC / SPACE

Initial public API observation: [2026-12-08](data/observations/mvc/2026-12-08.json). This is provider metadata, not a transaction or a claim of scanned coverage.

The [GitHub-native MVC ingestion pilot](.github/workflows/mvc-ingest.yml) examines up to 20 blocks per run, with bounded transaction slices. Selected transactions are independently stored in the year/network/ISO-week/height/TXID-prefix tree for new records. Complete block receipts are optional; partial attempts record the next ordinal, missing transactions and stop reason under data/coverage/mvc/attempts/. The backward cursor moves past partial or unavailable blocks. Manually revisit any height with the workflow height and start_ordinal inputs without moving that cursor. A scan slice is pushed as a unit, so a hard runner interruption before its push can still lose staged work.

- [Current checkpoint](data/coverage/mvc/pilot.json)
- [Per-block coverage receipts](data/coverage/mvc/)
- [Portal index](data/index/portal.index.json)
- [Actions](https://github.com/johnrigler/chisel_2026/actions)

Selected records are stored at:

    data/transactions/mvc/<ISO-week-year>-W<week>/<height>/block.json
    data/transactions/mvc/<ISO-week-year>-W<week>/<height>/<txid>.json

The annual repository is assigned by UTC calendar year; ISO week labels include
the ISO week-year to handle New Year correctly. For example, 2027-01-01 UTC
belongs in chisel_2027 under 2026-W53. Existing MVC files remain at their original weekly or legacy height/prefix
paths; revisits do not duplicate them. New MVC records go directly in the
week/block directory, and generated MVC block pages omit byte subdirectories.
Other currencies are unchanged.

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

This is an address-directed discovery source, independent of the MVC block
Skulker. It queries the canonical zero-HASH160 P2PKH address
`1111111111111111111114oLvT2` through mempool.space. It retains every verified
transaction paying that locking script, including ordinary payments, OP_RETURN
messages and witness bytes. It does not claim complete block coverage.

The same Python worker runs from Actions or a local checkout. Confirmed
transactions are routed by UTC calendar year; the 2026 job only writes 2026.
Separate head and backfill cursors allow new records to arrive while old
history is being explored. The head cursor is not advanced past a failed
page. An address-history cursor is provider evidence, not a proof of exhaustive
ledger history. TXIDs are independently computed from stripped wire bytes;
witness bytes are retained but not authenticated by the TXID alone.

Dry run (no writes):

    python3 thunderword_ingest.py --mode backfill

Apply one bounded page, review and commit locally:

    python3 thunderword_ingest.py --mode backfill --apply
    python3 thunderword_ingest.py --mode head --apply

Or run the shared clean-checkout publishing wrapper (same as the MVC local
worker, no force push):

    python3 run_thunderword_local.py --scanner ~/mnt/chisel --mode backfill

Use the Actions workflow to run the same wrapper without local hardware.
Coordinate local and hosted writers; a concurrent push is rejected normally.
The archive catalog and weekly shards are updated in the same commit.
No FileProxy, full node or private keys are required.

- Checkpoint: `data/coverage/bitcoin/thunderword.json`
- Historical records: `data/transactions/bitcoin/<ISO-week>/<height>/<prefix>/<txid>.json`
- BSV and MVC use the same marker but require separate provider adapters.
  MVC's published address history is limited to recent history, so its block
  Skulker remains necessary for historical completeness until a full-history
  endpoint is verified.

## Bitcoin Main Thunderword

Address-driven ingestion uses the shared Chisel Python scanner rather than
walking unrelated blocks. The [scheduled workflow](.github/workflows/thunderword-ingest.yml)
maintains separate historical and new-arrival cursors in
`data/coverage/bitcoin/thunderword.json`. It preserves complete raw Bitcoin
transactions containing the zero-HASH160 output, including SegWit transactions,
and adds them to the same annual portal and weekly indexes.

Local (no automatic push):
```bash
git -C ~/mnt/chisel pull --ff-only
git -C ~/mnt/chisel_2026 pull --ff-only
python3 ~/mnt/chisel/tools/thunderword_skulker.py ~/mnt/chisel_2026 --mode backfill
python3 ~/mnt/chisel/tools/thunderword_skulker.py ~/mnt/chisel_2026 --mode head
python3 ~/mnt/chisel/tools/archive_weekly.py ~/mnt/chisel_2026 --apply
```
Use a clean checkout and review changes before committing. A concurrent
remote writer may cause the push to fail; never force-push. This source does
not establish full-block coverage. BSV and MVC adapters are future work.
