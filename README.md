# Chisel 2026

Public UTC calendar year archive.

## MVC / SPACE

Initial public API observation: [2026-12-08](data/observations/mvc/2026-12-08.json). This is provider metadata, not a transaction or a claim of scanned coverage.

The [MVC Skulker](https://github.com/johnrigler/chisel/blob/506aaf6dd0c82861665c77c9d761fa625b9e05ca/tools/mvc_skulker.py) in Chisel can write verified records to:

    data/transactions/mvc/<height>/<first-byte>/<txid>.json

From a current Chisel checkout, with annual repositories in ~/mnt:

    python3 tests/test_mvc_skulker.py -v
    python3 tools/mvc_skulker.py --start 202173 --blocks 1
    python3 tools/mvc_skulker.py --start 202173 --blocks 100 --archives ~/mnt

The first scan is dry-run; the last writes local files only. Review and commit selected 2026 records after validation. The scanner rejects an incorrect archive year, incomplete block lists, Merkle mismatches and TXID mismatches. No historical 2024 fixture is included here. MVC catalog/portal integration and an updated core pin are separate from this observation; existing archive presentation remains unchanged.
