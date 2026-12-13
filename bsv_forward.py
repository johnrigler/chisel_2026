#!/usr/bin/env python3
"""Legacy entry point; delegates to the common BSV/MVC worker."""
import sys
from run_mvc_local import main

if __name__ == "__main__":
    sys.argv.extend(["--coin", "bsv"])
    sys.exit(main())
