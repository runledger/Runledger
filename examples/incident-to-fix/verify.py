"""Run the installed fictional refund workflow from the source example."""
import sys

from runledger.incidents.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["verify-fix", *sys.argv[1:]]))
