"""Durable single-tick watchdog. Schedule from the OS, with no provider dependency."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3


NO_OBSERVATION = frozenset({"unavailable", "board-unavailable", "observation-unreliable", "paused"})


def tick(path, now, observe, *, grace=90):
    """Reserve a slot before a bounded, read-only observation. Preserve failed ticks."""
    if type(now) is not int or now < 0 or type(grace) is not int or grace < 1:
        raise ValueError("invalid clock or tolerance")
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS ticks(
                at INTEGER PRIMARY KEY, gap INTEGER, state TEXT, flags TEXT, changed INTEGER)""")
            prior = db.execute("SELECT at,state,flags FROM ticks ORDER BY at DESC LIMIT 1").fetchone()
            gap = 0
            if prior:
                elapsed = now - prior[0]
                if elapsed < 0:
                    raise ValueError("clock rollback")
                if not elapsed or (prior[1] == "started" and elapsed <= grace):
                    return None
                if elapsed > grace:
                    gap = elapsed
                if prior[1] == "started":
                    db.execute("UPDATE ticks SET state='interrupted',changed=1 WHERE at=?", (prior[0],))
            db.execute("INSERT INTO ticks VALUES(?,?,'started','[]',0)", (now, gap))
        try:
            flags = sorted(set(observe()))
            if any(type(f) is not str or not f.isascii() or not f.replace('-', '').isalnum()
                   or len(f) > 64 for f in flags):
                raise ValueError("invalid signal")
            state = "observed"
        except Exception:
            state, flags = "failed", ["observer-failed"]
        data = json.dumps(flags)
        changed = bool(gap or not prior or prior[1:] != (state, data))
        with db:
            updated = db.execute("UPDATE ticks SET state=?,flags=?,changed=? WHERE at=? AND state='started'",
                                 (state, data, changed, now))
            if updated.rowcount != 1:
                raise ValueError("late observation")
        return dict(at=now, gap=gap, state=state, flags=flags, changed=changed)


def summary(path, now, *, grace=90):
    """Measure contiguous coverage. Never fill a gap or count a stale tick as healthy."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT at,state,flags FROM ticks ORDER BY at").fetchall()
    if not rows or now < rows[-1][0] or grace < 1:
        raise ValueError("missing evidence or clock rollback")
    last = rows[-1][0]
    gaps = []
    start = None
    counts = {}
    seconds = {}
    previous = None
    for at, state, data in rows:
        if previous is not None and at - previous > grace:
            gaps.append(at - previous)
            start = None
        counts[state] = counts.get(state, 0) + 1
        flags = set(json.loads(data))
        if state != "observed" or flags.intersection(NO_OBSERVATION):
            start = None
        elif start is None:
            start = at
        elif flags == old_flags:
            key = ",".join(sorted(flags)) or "clear"
            seconds[key] = seconds.get(key, 0) + at - previous
        old_flags, previous = flags, at
    # A reservation is not proof that the observer finished. Keep the last
    # outcome visible while the next observation is in flight.
    finished = next((row for row in reversed(rows) if row[1] != "started"), None)
    stale = now - (finished[0] if finished else rows[0][0]) > grace
    return dict(first=rows[0][0], last=last, age=now-last, stale=stale, counts=counts,
                recent_flags=json.loads(finished[2]) if finished else [],
                interrupted=bool(finished and finished[1] == "interrupted"), gaps=len(gaps), gap_seconds=sum(gaps),
                sampled_seconds=seconds, continuous_seconds=0 if stale or start is None else last-start)
