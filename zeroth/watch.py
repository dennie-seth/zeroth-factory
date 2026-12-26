"""Read-only observations for supervised hosts. Nothing here claims or starts a task."""
from datetime import datetime
import re

from .continuity import diagnose


def _seconds(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("missing time zone")
    return int(stamp.timestamp())


def board(rows, poller, *, now, observed_at, ends_at, active_runs,
          exclude=(), quota="unknown", progress_due=None):
    """Inspect one board. Candidates are leads for human or host vetting only."""
    if type(rows) is not list or not rows or type(poller) is not dict:
        raise ValueError("incomplete snapshot")
    states = {}
    for row in rows:
        key = row["id"]
        if not re.fullmatch(r"T-[0-9]{4,8}", key) or key in states:
            raise ValueError("ambiguous card")
        if type(row["status"]) is not str or not row["status"].strip():
            raise ValueError("invalid card status")
        states[key] = row["status"]
    blocked, candidates, ready = {}, [], []
    for row in rows:
        if row["status"] not in ("ready", "backlog"):
            continue
        key, deps = row["id"], row["depends_on"]
        if type(deps) is not list or not row["agent"] or type(row["requires_approval"]) is not bool:
            raise ValueError("incomplete card")
        reason = None
        if row["agent"] == "dispatch" or row["requires_approval"]:
            reason = "decision"
        elif any(states.get(dep) not in ("done", "retired") for dep in deps):
            reason = "dependency"
        elif key in exclude:
            reason = "reserved"
        if row["status"] == "ready":
            if reason:
                blocked[key] = reason
            else:
                ready.append(key)
        elif not reason:
            candidates.append((row["priority"], key))

    if any(type(poller[k]) is not bool for k in ("running", "enabled", "activeRun")):
        raise ValueError("unknown poller state")
    active = sorted(k for k, v in states.items() if v in ("in-progress", "validation"))
    worker = "active" if active and poller["activeRun"] else "idle"
    if type(active_runs) is not bool:
        raise ValueError("missing worker observation")
    if bool(active) != poller["activeRun"] or active_runs != bool(active) or len(active) > 1:
        worker = "unknown"
    due = now
    if poller["running"] and poller["enabled"] and poller["nextTickAt"] and poller["lastTickAt"]:
        last = _seconds(poller["lastTickAt"])
        interval = poller["intervalMs"]
        if type(interval) is not int or interval <= 0 or last > now:
            raise ValueError("invalid poller clock")
        due = min(_seconds(poller["nextTickAt"]), last + interval // 1000) + 60
    backlog = list(states.values()).count("backlog")
    reasons = diagnose(now=now, observed_at=observed_at, max_age=60, paused=False,
                       ends_at=ends_at, scheduler_due=due, ready=len(ready) + len(blocked),
                       eligible=len(ready), backlog=backlog, worker=worker, quota=quota,
                       progress_due=progress_due if worker == "active" else None)
    usable = not ({"observation-unreliable", "window-ended"} & set(reasons))
    return dict(reasons=list(reasons), active=active, blocked=blocked, backlog=backlog,
                ready=sorted(ready) if usable else [],
                vet=[k for _, k in sorted(candidates)[:max(0, 5-len(ready))]] if usable else [])


def queue(status, acknowledgments):
    """Correlate independent acknowledgments by assignment identity. Never mark done."""
    if status["clock_ok"] is not True or status["paused"] is not False:
        return {"reasons": ["stopped"]}
    flags = {}
    for row in status["jobs"]:
        key, state = row["id"], row["state"]
        identity = (key, row["actor"], row["revision"], row["attempt"])
        if state == "done":
            continue
        if identity in acknowledgments:
            flags[key] = "acknowledged-reconcile"
        elif state == "held" or (state == "running" and row["deadline"] <= status["now"]):
            flags[key] = "reconcile"
        elif state == "waiting":
            flags[key] = "verify-quota" if row["deadline"] <= status["now"] else "waiting"
        elif state in ("ready", "running"):
            flags[key] = state
        else:
            raise ValueError("unknown queue state")
    return {"jobs": flags}


def transition(previous, current, *, prior_missing=()):
    """Compare consecutive observations. Count only adjacent confirmed idle samples."""
    if previous is None:
        return dict(changed=True, idle_sample_seconds=None, ended=[], completed=[],
                    missing_receipts=[], restored_receipts=[])
    elapsed = current["at"] - previous["at"]
    if elapsed <= 0:
        raise ValueError("clock did not advance")
    old, new = previous["board"], current["board"]
    reliable = elapsed <= 1200 and all(
        not set(s["reasons"]).intersection({"unavailable", "observation-unreliable",
                                           "reconcile-worker", "stopped"}) for s in (old, new))
    idle = reliable and all("eligible-work-idle" in s["reasons"] for s in (old, new))
    before, after = set(previous["receipts"]), set(current["receipts"])
    known = before.union(prior_missing)
    return dict(changed=before != after or old != new or previous["queue"] != current["queue"],
                completed=sorted(after - known),
                missing_receipts=sorted(known - after),
                restored_receipts=sorted((after - before) & known),
                idle_sample_seconds=elapsed if idle and old["ready"] == new["ready"] else None,
                ended=sorted(set(old["active"]) - set(new["active"])) if reliable else [])


def record(path, sample):
    """Serialize observations and persist each change together with its evidence."""
    import json
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS samples(at INTEGER PRIMARY KEY, data TEXT, delta TEXT)")
        prior = db.execute("SELECT data, delta FROM samples ORDER BY at DESC LIMIT 1").fetchone()
        previous = json.loads(prior[0]) if prior else None
        missing = json.loads(prior[1]).get("missing_receipts") if prior else []
        if missing is None:
            # Recover history once when opening an older journal mid-gap.
            seen = set()
            for (data,) in db.execute("SELECT data FROM samples"):
                seen.update(json.loads(data)["receipts"])
            missing = seen.difference(previous["receipts"])
        delta = transition(previous, sample, prior_missing=missing)
        db.execute("INSERT INTO samples VALUES(?,?,?)",
                   (sample["at"], json.dumps(sample), json.dumps(delta)))
        return delta
