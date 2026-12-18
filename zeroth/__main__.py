"""Run or verify an offline demonstration."""

import argparse
import json
import sqlite3
from pathlib import Path

from .journal import run, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("demo", "verify"))
    parser.add_argument("--db", type=Path, default=Path(".zeroth/trials.sqlite"))
    args = parser.parse_args()
    try:
        result = (run if args.command == "demo" else verify)(args.db)
    except (sqlite3.Error, OSError, ValueError) as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
