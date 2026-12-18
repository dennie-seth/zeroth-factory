"""A single offline review lane. No provider, command runner or background loop."""

import argparse
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .journal import digest, publish
from .trial import CONTRACT, EXPECTED

CRITERIA = digest(json.dumps([CONTRACT, EXPECTED], sort_keys=True))
LEASE = 300
REVIEWER = "fixture-reviewer"
AUTHOR = "fixture-author"


def initialize(path, deadline, quota=1):
    if type(deadline) is not int or type(quota) is not int or quota < 0:
        raise ValueError("Invalid fixture limits")
    publish(path, lambda stage: create(stage, deadline, quota))


def create(path, deadline, quota):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE control (
                id INTEGER PRIMARY KEY CHECK(id=1), deadline INTEGER NOT NULL,
                remaining INTEGER NOT NULL CHECK(remaining>=0),
                paused INTEGER NOT NULL CHECK(paused IN (0,1)),
                last_sweep INTEGER, last_tick INTEGER
            );
            CREATE TABLE work (
                key TEXT PRIMARY KEY NOT NULL, envelope TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN
                ('queued','claimed','received','quarantined','expired','closed','superseded')),
                lease INTEGER, result TEXT
            );
            CREATE TRIGGER frozen BEFORE UPDATE OF key,envelope ON work
                BEGIN SELECT RAISE(ABORT,'Frozen handoff'); END;
            CREATE TABLE events (
                id INTEGER PRIMARY KEY, at INTEGER, key TEXT, action TEXT
            );
        """)
        db.execute("INSERT INTO control VALUES(1,?,?,0,NULL,NULL)", (deadline, quota))


def envelope(revision, deadline, attempt):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a full Git revision")
    if type(attempt) is not int or attempt not in (1, 2):
        raise ValueError("Invalid attempt")
    return json.dumps(dict(project="zeroth", task="note-location", attempt=attempt,
                           author=AUTHOR, recipient=REVIEWER, operation="review",
                           revision=revision, criteria=CRITERIA, expires=deadline,
                           artifact="zeroth/trial.py", units=1), sort_keys=True)


def step(path, action, *, revision="", actor="coordinator", ready=False,
         result=None, attempt=1, clock=time.time):
    """Arguments represent a trusted test driver. Each call uses a fresh connection."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        now = int(clock())
        control = db.execute("SELECT * FROM control WHERE id=1").fetchone()
        if control is None:
            raise ValueError("Missing controls")
        if control["last_tick"] is not None and now < control["last_tick"]:
            raise ValueError("Clock moved backwards")
        db.execute("UPDATE control SET last_tick=?", (now,))
        deadline = control["deadline"]

        def event(key, name):
            db.execute("INSERT INTO events(at,key,action) VALUES(?,?,?)", (now, key, name))

        if action in ("pause", "resume"):
            if actor != "owner":
                raise PermissionError("Owner only")
            db.execute("UPDATE control SET paused=?", (action == "pause",))
            event(None, action)
            return action
        if action == "sweep":
            if actor != "coordinator":
                raise PermissionError("Coordinator only")
            for row in db.execute("SELECT * FROM work ORDER BY key").fetchall():
                state = row["state"]
                if state == "queued" and now >= deadline:
                    state = "expired"
                elif state in ("claimed", "received") and now >= row["lease"]:
                    state = "quarantined"
                if state != row["state"]:
                    db.execute("UPDATE work SET state=? WHERE key=?", (state, row["key"]))
                    event(row["key"], state)
            db.execute("UPDATE control SET last_sweep=?", (now,))
            rows = [tuple(r) for r in db.execute("SELECT * FROM work ORDER BY key")]
            cursor = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
            fingerprint = digest(json.dumps([rows, cursor, control["paused"], deadline,
                                             control["remaining"]]))
            return dict(sha256=fingerprint, cursor=cursor, last_sweep=now,
                        paused=bool(control["paused"]), expired=now >= deadline,
                        remaining=control["remaining"], states=[r[2] for r in rows],
                        work=[dict(key=r[0], revision=json.loads(r[1])["revision"],
                                   attempt=json.loads(r[1])["attempt"],
                                   state=r[2], lease=r[3], result=r[4]) for r in rows])

        raw = envelope(revision, deadline, attempt)
        key = digest(raw)
        item = db.execute("SELECT * FROM work WHERE key=?", (key,)).fetchone()
        if item and item["envelope"] != raw:
            raise ValueError("Envelope mismatch")
        if action == "submit" and actor == AUTHOR and attempt == 1:
            if item:
                return key
            if control["paused"] or now >= deadline:
                raise PermissionError("Admission closed")
            for old in db.execute("SELECT key,state FROM work WHERE state IN "
                                  "('queued','claimed','received')").fetchall():
                state = "superseded" if old["state"] == "queued" else "quarantined"
                db.execute("UPDATE work SET state=? WHERE key=?", (state, old["key"]))
                event(old["key"], state)
            db.execute("INSERT INTO work VALUES(?,?,'queued',NULL,NULL)", (key, raw))
            event(key, "queued")
            return key
        if not item:
            raise ValueError("Unknown revision or criteria")
        state = item["state"]
        if action == "reconcile" and actor == "owner":
            if state != "quarantined":
                raise ValueError("No unresolved handoff")
            if result not in ("confirmed-pass", "confirmed-fail", "confirmed-unissued"):
                raise ValueError("Resolve the effect first")
            if result == "confirmed-unissued":
                db.execute("UPDATE control SET remaining=remaining+1")
                latest = db.execute("SELECT key FROM work ORDER BY rowid DESC LIMIT 1").fetchone()
                if latest["key"] == key and attempt == 1 and now < deadline:
                    retry = envelope(revision, deadline, 2)
                    db.execute("INSERT INTO work VALUES(?,?,'queued',NULL,NULL)",
                               (digest(retry), retry))
                    event(digest(retry), "queued")
            target = "closed"
        else:
            if actor != REVIEWER or actor == AUTHOR:
                raise PermissionError("Separate reviewer required")
            if control["paused"] or now >= deadline or ready is not True:
                raise PermissionError("Review unavailable")
            if action == "claim" and state == "queued":
                if not control["remaining"] or db.execute(
                    "SELECT 1 FROM work WHERE state IN ('claimed','received','quarantined')"
                ).fetchone():
                    raise PermissionError("No capacity")
                db.execute("UPDATE control SET remaining=remaining-1")
                db.execute("UPDATE work SET lease=? WHERE key=?", (min(now + LEASE, deadline), key))
                target = "claimed"
            elif state in ("claimed", "received") and now < item["lease"]:
                if action == "ack" and state == "claimed":
                    target = "received"
                elif action == "finish" and state == "received" and result in ("pass", "fail"):
                    target = "closed"
                else:
                    raise ValueError("Invalid receipt or result")
            else:
                raise ValueError("Stale or invalid transition")
        if target != "closed" and result is not None:
            raise ValueError("Premature result")
        db.execute("UPDATE work SET state=?,result=? WHERE key=?", (target, result, key))
        event(key, result or target)
        return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "sweep", "pause", "resume", "submit",
                                          "claim", "ack", "finish", "reconcile"])
    parser.add_argument("--db", type=Path, default=Path(".zeroth/mailbox.sqlite"))
    parser.add_argument("--revision", default="")
    parser.add_argument("--result")
    parser.add_argument("--attempt", type=int, default=1)
    args = parser.parse_args()
    try:
        if args.action == "init":
            initialize(args.db, int(time.time()) + 1800)
            output = "initialized"
        else:
            actor = {"submit": AUTHOR, "sweep": "coordinator", "pause": "owner",
                     "resume": "owner", "reconcile": "owner"}.get(args.action, REVIEWER)
            output = step(args.db, args.action, revision=args.revision,
                          actor=actor, result=args.result, ready=True, attempt=args.attempt)
        print(json.dumps(output))
    except (sqlite3.Error, ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
