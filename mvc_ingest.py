#!/usr/bin/env python3
"""Compatibility entry point for shared UTXO ingestion."""
from utxo_ingest import scan, preserve, checkpoint_after_slice, UpstreamUnavailable, CaughtUp, main

if __name__ == "__main__":
    main()
