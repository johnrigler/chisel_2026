#!/usr/bin/env python3
"""Compatibility entry point for the shared UTXO archive runner."""
import sys
from run_utxo_local import main

if __name__ == "__main__":
    sys.exit(main("bsv"))
