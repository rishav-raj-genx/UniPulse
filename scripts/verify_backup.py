"""Verify a snapshot and restore it into a new private directory."""

import argparse
import json
import sqlite3
from pathlib import Path

from backup import restore_snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--restore", type=Path, required=True)
    parser.add_argument("--expected-image", required=True)
    args = parser.parse_args()
    try:
        snapshot = restore_snapshot(args.snapshot, args.restore, expected_image=args.expected_image)
        print(
            json.dumps(
                {
                    "restore": "verified",
                    "schema": snapshot.schema_version,
                    "tables": len(snapshot.state),
                }
            )
        )
        return 0
    except (OSError, ValueError, sqlite3.Error):
        print("Restore failed; existing destinations retained; details withheld")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
