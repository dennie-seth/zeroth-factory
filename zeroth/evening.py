"""Offline daily accounting. Only repeat idempotent, read-only collection jobs."""
from collections import Counter
from datetime import datetime, timedelta
import json


def window(day):
    """Local civil time, including 23 and 25 hour days. End is exclusive."""
    end = datetime.combine(day, datetime.min.time()).replace(hour=22)
    return int((end - timedelta(days=1)).timestamp()), int(end.timestamp())


def account(start, end, runs, blocks=()):
    """Union overlapping activity first. Never infer a quota refusal from silence.

    Runs are (start, last_evidence, trigger, outcome). A missing end must be
    represented by the last observed time, never by an assumed day-long lease.
    Blocks are (start, end, reason) for the same actor, requiring direct evidence.
    """
    if end <= start:
        raise ValueError("invalid window")
    starts, finishes, spans, points = Counter(), Counter(), [], {start, end}
    for a, b, trigger, outcome in runs:
        if b < a:
            raise ValueError("clock reversal")
        if start <= a < end:
            starts[trigger] += 1
        if start <= b < end and outcome != "open":
            finishes[trigger + "/" + outcome] += 1
        if a < end and b > start:
            spans.append((max(a, start), min(b, end), None))
    for a, b, reason in blocks:
        if b < a or not reason:
            raise ValueError("invalid block")
        if a < end and b > start:
            spans.append((max(a, start), min(b, end), reason))
    for a, b, _ in spans:
        points.update((a, b))
    active = idle = unknown = 0
    gaps = []
    times = sorted(points)
    for a, b in zip(times, times[1:]):
        causes = {r for x, y, r in spans if x <= a and b <= y}
        if None in causes:
            active += b - a
            continue
        if causes:
            idle += b - a
        else:
            unknown += b - a
        label = " + ".join(sorted(causes)) or "unattributed"
        if gaps and gaps[-1][1:] == [a, label]:
            gaps[-1][1] = b
        else:
            gaps.append([a, b, label])
    return dict(starts=dict(starts), finishes=dict(finishes), active=active,
                blocked=idle, unknown=unknown, gaps=gaps)


class Later(Exception):
    """A collector is temporarily unavailable. A reset is only a recheck time."""
    def __init__(self, reason, until=0):
        self.reason, self.until = reason, until


def collect(db, day, sources, clock, *, lease=300):
    """Persist independent daily reads, retaining successes across restarts.

    No commands, provider launches or task payloads are accepted from storage.
    An expired read may be repeated. Fencing prevents late results overwriting
    a newer collection. The caller owns the connection and bounds each reader.
    """
    if lease <= 0:
        raise ValueError("invalid lease")
    key = day.isoformat()
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS daily(
            day TEXT, source TEXT, due INTEGER, attempt INTEGER, reason TEXT,
            result TEXT, PRIMARY KEY(day,source))""")
        db.executemany("INSERT OR IGNORE INTO daily VALUES(?,?,0,0,'pending',NULL)",
                       [(key, name) for name in sources])
    for name, read in sources.items():
        now = clock()
        with db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""UPDATE daily SET due=?,attempt=attempt+1,reason='reading'
                WHERE day=? AND source=? AND result IS NULL AND due<=?""",
                                 (now + lease, key, name, now)).rowcount
            if not changed:
                continue
            attempt = db.execute("SELECT attempt FROM daily WHERE day=? AND source=?",
                                 (key, name)).fetchone()[0]
        try:
            result = json.dumps(read(*window(day)), allow_nan=False)
            reason, due = "done", 0
        except Exception as exc:
            result = None
            reason = "timeout" if isinstance(exc, TimeoutError) else "unavailable"
            due = clock() + min(3600, 300 * 2 ** min(attempt - 1, 4))
            if isinstance(exc, Later):
                reason, due = exc.reason, max(due, exc.until)
        with db:
            db.execute("""UPDATE daily SET due=?,reason=?,result=?
                WHERE day=? AND source=? AND attempt=? AND result IS NULL""",
                       (due, reason, result, key, name, attempt))
    return {s: dict(attempt=n, reason=r, due=t, result=json.loads(v) if v else None)
            for s, n, r, t, v in db.execute(
                "SELECT source,attempt,reason,due,result FROM daily WHERE day=?", (key,))
            if s in sources}
