"""Check one expected review receipt from a separate, read-only process."""

import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def status(path, key, due, now):
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.execute("BEGIN")
        control = db.execute("SELECT last_sweep, deadline FROM control WHERE id=1").fetchone()
        item = db.execute("SELECT envelope, state, lease, result FROM work WHERE key=?",
                          (key,)).fetchone()
        events = db.execute("SELECT at, action FROM events WHERE key=? ORDER BY id",
                            (key,)).fetchall()
    if not control or not item:
        return "missing"
    sweep, deadline = control
    raw, state, lease, result = item
    if not isinstance(raw, str) or hashlib.sha256(raw.encode()).hexdigest() != key:
        return "inconsistent"
    if type(deadline) is not int or json.loads(raw).get("expires") != deadline:
        return "inconsistent"
    if sweep is None:
        return "no-sweep"
    if type(sweep) is not int or sweep > now:
        return "inconsistent"
    if now - sweep > 300:
        return "stale-sweep"
    times = [at for at, _ in events]
    actions = [action for _, action in events]
    if (not times or any(type(at) is not int or at > now for at in times)
            or times != sorted(times)):
        return "inconsistent"
    if state == "closed":
        # A manual reconciliation is not a direct delivery receipt.
        if result in ("confirmed-unissued", "confirmed-pass", "confirmed-fail"):
            return "reconciled"
        if (result not in ("pass", "fail")
                or actions != ["queued", "claimed", "received", result]
                or type(lease) is not int or lease != min(times[1] + 300, deadline)
                or times[-1] >= lease):
            return "inconsistent"
        if times[-1] >= due:
            return "late"
        return "delivered" if result == "pass" else "rejected"
    if state in ("expired", "quarantined", "superseded"):
        return state
    if state not in ("queued", "claimed", "received") or actions[-1] != state:
        return "inconsistent"
    if state != "queued" and type(lease) is not int:
        return "inconsistent"
    cutoff = min(due, deadline, lease if state != "queued" else deadline)
    return "overdue" if now >= cutoff else "pending"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--due", type=int, required=True, help="exclusive Unix time in seconds")
    args = parser.parse_args()
    try:
        outcome = status(args.db, args.key, args.due, int(time.time()))
    except (sqlite3.Error, OSError, ValueError, AttributeError):
        outcome = "unavailable"
    print(json.dumps({"status": outcome}))
    return 0 if outcome == "delivered" else 1


if __name__ == "__main__":
    raise SystemExit(main())
