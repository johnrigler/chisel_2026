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
rawPath values (relative to data/) for legacy records. Old weekly, direct-height and byte-prefix layouts are retired.
The operator accepts obsolete physical links breaking. Normalize tracked
custody with `normalize_archive_paths.py` (preview by default), preserve
source bytes, remove byte-identical duplicates, retain divergent JSON
captures outside the live tree, and regenerate all internal indexes. New browser URLs must resolve the correct partition and exact
file, without requiring FileProxy. Never claim missing archive files mean
missing ledger transactions.

Chisel, FileProxy and annual archive readers/writers must follow this same
contract. Test boundary heights, repeat ingestion and old-path compatibility.
Use main. GitHub Actions serializes normalization with scanner writes,
stages relocations before refreshing custody and weekly catalogs, and
publishes the derived directory tree. Local FileProxy SQLite catalogs
must be rebuilt after pulling the relocation. No redirects are required.

## Approved archive layout v2 (cutover pending)

Read the [root-custody and positional-route migration contract](https://github.com/johnrigler/chisel/blob/main/docs/ARCHIVE_LAYOUT_V2.md) before changing archive paths. The approved next layout removes `data/transactions/` from physical custody and exposes `chisel_YYYY/#coin/height/txid` through the root index. This is not yet the deployed layout. Do not switch individual writers or readers independently, infer the new layout from duplicate root files, or claim migration is complete until the shared renderer, all callers, Actions, local indexes and deployments are verified. Existing external record links may break at cutover; no legacy active copies or redirects are required.
