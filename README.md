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
    data/transactions/mvc/<ISO-week-year>-W<week>/<height>/<first-byte>/<txid>.json

The annual repository is assigned by UTC calendar year; ISO week labels include
the ISO week-year to handle New Year correctly. For example, 2027-01-01 UTC
belongs in chisel_2027 under 2026-W53. Existing MVC files remain at their
legacy height/prefix paths; revisits do not duplicate them. Other currencies
are unchanged.

Each block.json records every enumerated TXID in verified consensus order,
with height, hash, UTC timestamp, Merkle root and provenance, independently
of selection. The scan-attempt receipts record sizes and selection reasons
for interrogated transactions; unknown sizes remain unknown. Even a block
with zero retained transactions may have an inventory. The physical
directory pages expose these files without SQLite or FileProxy.

A complete receipt means the scanner enumerated and verified all transactions in that attempt, not that every transaction was retained. The 32 MB target is a slice budget, not a block limit; an individual JSON file up to 80 MiB can be retained alone. Larger individual records are deferred pending binary/segmented support. Empty selections create no transaction payload files; the inventory remains useful. A partial scan does not block examination of another height.

The Pages build reports coverage audit inconsistencies rather than making that audit a prerequisite for publication. Other existing build checks remain in force. Run that same consistency check locally without dependencies:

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
