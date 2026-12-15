# Canonical 2026 archive layout

Read this before modifying any archive writer, scanner, browser reader,
indexer or publisher. This file is the shared path contract; reuse
[archive_layout.py](archive_layout.py) for Python UTXO path construction.

The archive year is the UTC calendar year of the confirmed block timestamp.
The partition is floor(blockHeight / 1000), written in decimal without
extra padding. Bitcoin block 962050 belongs in 962/962050.

    data/transactions/<coin>/<partition>/<height>/<txid>.json
    data/transactions/<coin>/<partition>/<height>/<txid>.tx
    data/transactions/<coin>/<partition>/<height>/<txid>.meta.json
    data/transactions/<coin>/<partition>/<height>/block.json
    data/transactions/evm/<chainId>/<partition>/<height>/<txid>.json

New custody must not use ISO-week or TXID-byte directories. ISO week is
metadata, not a custody path. Preserve native formats and distinguish
block.json (consensus inventory) from archive.json (partial captures).

Readers should prefer the canonical path and honor actual published
rawPath values (relative to data/) for legacy records. Old weekly, direct
height and byte-prefix paths remain readable until an audited migration.
Do not duplicate, delete or rewrite historical captures simply to change
their path. New browser URLs must resolve the correct partition and exact
file, without requiring FileProxy. Never claim missing archive files mean
missing ledger transactions.

Chisel, FileProxy and annual archive readers/writers must follow this same
contract. Test boundary heights, repeat ingestion and old-path compatibility.
Use main; do not mass-move historical data as part of a path-code change.
