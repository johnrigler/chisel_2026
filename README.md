# Chisel 2026

Public UTC calendar year archive. [Browse the archive](https://johnrigler.github.io/chisel_2026/).

## MVC / SPACE

Initial public API observation: [2026-12-08](data/observations/mvc/2026-12-08.json). This is provider metadata, not a transaction or a claim of scanned coverage.

The [GitHub-native MVC ingestion pilot](.github/workflows/mvc-ingest.yml) scans up to 20 confirmed mainnet blocks per run (eight-minute scan budget, 12-minute job limit), moving backward from its initial height. It verifies transaction identifiers and block enumeration using a pinned scanner, writes selected records and block receipts, updates the portal index and manifest, then advances the checkpoint in the same commit. Each completed block is pushed independently; an interruption leaves the next unfinished block for the next run. Manual runs can request 1–20 blocks. Pages publication follows completed ingestion runs, including failed runs, so already-pushed verified blocks can still be published.

- [Current checkpoint](data/coverage/mvc/pilot.json)
- [Per-block coverage receipts](data/coverage/mvc/)
- [Portal index](data/index/portal.index.json)
- [Actions](https://github.com/johnrigler/chisel_2026/actions)

Selected records are stored at:

    data/transactions/mvc/<height>/<first-byte>/<txid>.json

A complete receipt means the scanner enumerated and verified the block's transactions; it does not mean every transaction was retained. Each block is bounded by transaction count and byte limits; the scan deadline may interrupt and discard an unfinished staged block. A block exceeding those limits stops the pilot without advancing its checkpoint. Coverage is not a claim of full-chain archival.

The Pages build checks that the coverage receipts, checkpoint, raw-file metadata and catalog agree. Run that same consistency check locally without dependencies:

    python3 audit_mvc.py

The check validates stored metadata and references; it does not independently rederive transaction IDs or Merkle roots. Those checks belong to ingestion.

## Optional local ingestion

The [MVC Skulker](https://github.com/johnrigler/chisel/blob/08b8d8e0dc8042114db5e23a9cc68ffcc2937086/tools/mvc_skulker.py) is also usable from a Chisel checkout, with annual repositories in ~/mnt:

    python3 tests/test_mvc_skulker.py -v
    python3 tools/mvc_skulker.py --start 202173 --blocks 1
    python3 tools/mvc_skulker.py --start 202173 --blocks 100 --archives ~/mnt

The first scan is dry-run; the last writes local files only. Review and index local selections before committing. Coordinate with the GitHub pilot to avoid concurrent conflicting writes. Local hardware and rigler.org are optional for the pilot, not required.
