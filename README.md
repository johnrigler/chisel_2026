# Chisel 2026

Public UTC calendar year archive. [Browse the archive](https://johnrigler.github.io/chisel_2026/).

## MVC / SPACE

Initial public API observation: [2026-12-08](data/observations/mvc/2026-12-08.json). This is provider metadata, not a transaction or a claim of scanned coverage.

The [GitHub-native MVC ingestion pilot](.github/workflows/mvc-ingest.yml) examines up to 20 blocks per run, with bounded transaction slices. Selected transactions are independently stored in the existing year/network/height/TXID-prefix tree. Complete block receipts are optional; partial attempts record the next ordinal, missing transactions and stop reason under data/coverage/mvc/attempts/. The backward cursor moves past partial or unavailable blocks. Manually revisit any height with the workflow height and start_ordinal inputs without moving that cursor. A scan slice is pushed as a unit, so a hard runner interruption before its push can still lose staged work.

- [Current checkpoint](data/coverage/mvc/pilot.json)
- [Per-block coverage receipts](data/coverage/mvc/)
- [Portal index](data/index/portal.index.json)
- [Actions](https://github.com/johnrigler/chisel_2026/actions)

Selected records are stored at:

    data/transactions/mvc/<height>/<first-byte>/<txid>.json

A complete receipt means the scanner enumerated and verified all transactions in that attempt, not that every transaction was retained. The 32 MB target is a slice budget, not a block limit; an individual JSON file up to 80 MiB can be retained alone. Larger individual records are deferred pending binary/segmented support. Empty selections create no transaction directory. A partial scan does not block examination of another height.

The Pages build reports coverage audit inconsistencies rather than making that audit a prerequisite for publication. Other existing build checks remain in force. Run that same consistency check locally without dependencies:

    python3 audit_mvc.py

The check validates stored metadata and references; it does not independently rederive transaction IDs or Merkle roots. Those checks belong to ingestion.

## Optional local ingestion

The [MVC Skulker](https://github.com/johnrigler/chisel/blob/08b8d8e0dc8042114db5e23a9cc68ffcc2937086/tools/mvc_skulker.py) is also usable from a Chisel checkout, with annual repositories in ~/mnt:

    python3 tests/test_mvc_skulker.py -v
    python3 tools/mvc_skulker.py --start 202173 --blocks 1
    python3 tools/mvc_skulker.py --start 202173 --blocks 100 --archives ~/mnt

The first scan is dry-run; the last writes local files only. Review and index local selections before committing. Coordinate with the GitHub pilot to avoid concurrent conflicting writes. Local hardware and rigler.org are optional for the pilot, not required.
