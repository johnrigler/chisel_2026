#!/usr/bin/env python3
"""Compatibility entry point for the common UTXO archive worker."""
import sys
from run_mvc_local import main

if __name__ == "__main__":
    sys.argv.extend(["--coin", "bsv"])
    sys.exit(main())
