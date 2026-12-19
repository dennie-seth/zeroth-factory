"""Durable local coordination. No command interpreter or provider calls."""
import argparse
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / ".zeroth" / "resume.sqlite"
ACTIONS = "init status pause resume put claim checkpoint defer done hold reconcile history".split()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def run(path, action, *, key="", actor="", revision="", note="", until=0,
        attempt=0, now=None):
    path = Path(path).resolve()
    if action == "init":
        path.parent.mkdir(parents=True, exist_ok=True)
    mode = "rwc" if action == "init" else "rw"
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db, db:
        db.row_factory = sqlite3.Row
        sql = db.execute
        sql("BEGIN IMMEDIATE")
        t = int(time.time()) if now is None else now
        if action == "init":
            sql("CREATE TABLE control(paused INTEGER, last_time INTEGER)")
            sql("INSERT INTO control VALUES (0, ?)", (t,))
            sql("""CREATE TABLE jobs(
                id TEXT PRIMARY KEY, actor TEXT, revision TEXT, message TEXT,
                state TEXT, attempt INTEGER, deadline INTEGER, checkpoint TEXT)""")
            sql("CREATE TABLE events(at INTEGER, action TEXT, id TEXT, attempt INTEGER, note TEXT)")
        paused, previous = sql("SELECT * FROM control").fetchone()
        if action == "history":
            return [dict(r) for r in sql("SELECT * FROM events ORDER BY rowid")]
        if action == "status":
            return dict(paused=bool(paused), now=t, clock_ok=t >= previous,
                        jobs=[dict(r) for r in sql("SELECT * FROM jobs ORDER BY rowid")])
        require(t >= previous, "Clock moved backwards")
        sql("UPDATE control SET last_time=?", (t,))
        require(len(note) <= 4096, "Note too long")
        if action in ("pause", "resume"):
            sql("UPDATE control SET paused=?", (int(action == "pause"),))
        elif action != "init":
            require(re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,95}", key), "Invalid message ID")
            job = sql("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
            if action == "put":
                require(not paused and note.strip(), "Paused or missing message")
                require(re.fullmatch("[a-z][a-z0-9-]{0,31}", actor), "Invalid recipient")
                require(re.fullmatch("[0-9a-f]{40}", revision), "Full Git SHA required")
                if job:
                    require((actor, revision, note) == tuple(job)[1:4], "ID already bound")
                    return dict(job)
                sql("INSERT INTO jobs VALUES(?,?,?,?,'ready',0,0,'')",
                    (key, actor, revision, note))
            else:
                require(job and actor == job["actor"] and revision == job["revision"],
                        "Unknown ID, wrong recipient or stale revision")
                state = job["state"]
                require(attempt == job["attempt"], "Stale attempt")
                require(not paused or action in ("hold", "checkpoint", "done", "defer"),
                        "Queue paused")
                if action == "claim":
                    require(state in ("ready", "waiting") and job["deadline"] <= t,
                            "Not eligible. Reconcile expired claims first.")
                    require(not sql("SELECT 1 FROM jobs WHERE actor=? AND state='waiting' AND deadline>?",
                                    (actor, t)).fetchone(), "Recipient waiting for quota")
                    require(not sql("SELECT 1 FROM jobs WHERE actor=? AND state='running'",
                                    (actor,)).fetchone(), "Recipient busy")
                    attempt += 1
                    sql("UPDATE jobs SET state='running', attempt=?, deadline=? WHERE id=?",
                        (attempt, t + 1800, key))
                else:
                    require(note.strip(), "Checkpoint or evidence required")
                    overdue = state == "running" and t >= job["deadline"]
                    if action == "reconcile":
                        require(state == "held" or overdue, "No uncertain outcome")
                        require(note.startswith(("verified-unissued ", "verified-done ")),
                                "Provide verified-unissued or verified-done plus evidence")
                        state = "ready" if note.startswith("verified-unissued ") else "done"
                    else:
                        require(state == "running" and not overdue, "No active lease")
                        if action == "defer":
                            require(until > t, "Future reset time required")
                        state = {"checkpoint": "running", "done": "done",
                                 "defer": "waiting", "hold": "held"}[action]
                    deadline = until if state == "waiting" else t + 1800 if state == "running" else 0
                    sql("UPDATE jobs SET state=?, deadline=?, checkpoint=? WHERE id=?",
                        (state, deadline, note, key))
        sql("INSERT INTO events VALUES(?,?,?,?,?)", (t, action, key, attempt, note))
        if key:
            return dict(sql("SELECT * FROM jobs WHERE id=?", (key,)).fetchone())
        return {"action": action}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=ACTIONS)
    cli.add_argument("--db", type=Path, default=DEFAULT)
    for name in ("key", "actor", "revision", "note"):
        cli.add_argument("--" + name, default="")
    for name in ("attempt", "until"):
        cli.add_argument("--" + name, type=int, default=0)
    args = vars(cli.parse_args())
    try:
        result = run(args.pop("db"), **args)
    except (ValueError, sqlite3.Error, OSError) as error:
        cli.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
