"""Zeroth provider availability: durable per-provider cooldowns and one guarded wake.

Host boundary: the trusted host supplies explicit int epoch time, the ordered items (existing
gate.Gate objects plus evidence folder, task, catalog, failures and supervise callbacks), the
explicit (actor, model) -> provider mapping and probe(provider). Nothing here reads a real clock, sleeps,
retries, spawns processes or uses the network. This is not a task queue: the store holds only
verified cooldown deadlines, a clock high-water mark and the last dispatched item id. It never substitutes a provider, never
cancels or edits a gate reservation and dispatches at most one supervise.advance per wake.
"""
import contextlib
from collections import Counter
import os
import sqlite3
from pathlib import Path

from zeroth import gate as gmod, supervise, team

CURSOR = "CREATE TABLE IF NOT EXISTS rr_cursor(id INTEGER PRIMARY KEY CHECK(id=1), last TEXT NOT NULL)"
SCHEMA = ("CREATE TABLE clock(id INTEGER PRIMARY KEY CHECK(id=1), high INTEGER NOT NULL)",
          "CREATE TABLE cooldown(provider TEXT PRIMARY KEY, deadline INTEGER NOT NULL)", CURSOR)


def _connect(path):
    # mode=rw never creates a file. isolation_level=None means only explicit transactions are used.
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, timeout=5,
                           isolation_level=None)


@contextlib.contextmanager
def _tx(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _name(v):
    return type(v) is str and bool(v.strip()) and v == v.strip()


def _id(v):
    return _name(v) and len(v) <= 512 and v.isprintable()


class Availability:
    def __init__(self, db):
        """Internal. Use Availability.create or Availability.open."""
        self._db = db
        try:
            row = db.execute("SELECT high FROM clock WHERE id=1").fetchone()
            db.execute("SELECT provider,deadline FROM cooldown LIMIT 1").fetchall()
        except sqlite3.DatabaseError as e:
            db.close()
            raise ValueError(f"not an availability store: {e}") from None
        if row is None or type(row[0]) is not int:
            db.close()
            raise ValueError("not an availability store")

    @classmethod
    def create(cls, path):
        """Create a new empty store. Refuses an existing path."""
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            raise ValueError("store path already exists") from None
        db = _connect(path)
        with _tx(db):
            for stmt in SCHEMA:
                db.execute(stmt)
            db.execute("INSERT INTO clock VALUES(1,0)")
        return cls(db)

    @classmethod
    def open(cls, path):
        """Reopen an existing store. A missing path is an error and is never created."""
        if os.path.islink(path) or not os.path.isfile(path):
            raise ValueError("no availability store at path")
        return cls(_connect(path))

    def close(self):
        self._db.close()

    def cursor(self):
        """Last dispatched item id, or None. Stores without the cursor table read as None."""
        if not self._db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rr_cursor'").fetchone():
            return None
        row = self._db.execute("SELECT last FROM rr_cursor WHERE id=1").fetchone()
        if row and not _id(row[0]):
            raise ValueError("invalid scheduler cursor")
        return row[0] if row else None

    def mark(self, item_id):
        """Persist the selected item id before dispatch. Adds the table to older stores."""
        if not _id(item_id):
            raise ValueError("invalid item id")
        with _tx(self._db) as db:
            db.execute(CURSOR)
            db.execute("INSERT INTO rr_cursor VALUES(1,?) ON CONFLICT(id) DO UPDATE SET last=excluded.last",
                       (item_id,))

    @staticmethod
    def _tick(db, now):
        if type(now) is not int or not 0 <= now < 2**63:
            raise ValueError("now must be a non-negative int epoch")
        if now < db.execute("SELECT high FROM clock").fetchone()[0]:
            raise ValueError("clock rollback refused")
        db.execute("UPDATE clock SET high=?", (now,))

    def observe(self, now):
        """Record trusted time. Any time earlier than one already seen is refused."""
        with _tx(self._db) as db:
            self._tick(db, now)

    def defer(self, provider, verified_reset_epoch, now):
        """Persist a verified future reset. Never shortens. Returns the stored deadline."""
        if not _name(provider) or type(verified_reset_epoch) is not int or verified_reset_epoch >= 2**63:
            raise ValueError("need a provider name and an explicit int reset epoch")
        with _tx(self._db) as db:
            self._tick(db, now)
            if verified_reset_epoch <= now:
                raise ValueError("reset must be in the future")
            db.execute("INSERT INTO cooldown VALUES(?,?) ON CONFLICT(provider) DO UPDATE"
                       " SET deadline=MAX(deadline,excluded.deadline)", (provider, verified_reset_epoch))
            return db.execute("SELECT deadline FROM cooldown WHERE provider=?",
                              (provider,)).fetchone()[0]

    def waiting(self, provider, now):
        """True while a stored deadline is ahead. False is never proof of availability."""
        if not _name(provider):
            raise ValueError("provider must be a non-empty str")
        with _tx(self._db) as db:
            self._tick(db, now)
            row = db.execute("SELECT deadline FROM cooldown WHERE provider=?", (provider,)).fetchone()
        return row is not None and now < row[0]


def _route(gate, step, actor, providers):
    role = "implement" if step.startswith("implement:") else step
    entry = gate.plan["allocation"][role]
    if entry["actor"] != actor:
        return None
    return providers.get((actor, entry["model"]))


def _screen(item, providers):
    """Return (reason, provider) from a fresh gate snapshot. A reason of None means probe next."""
    try:
        if not _id(item.get("id")):
            return "unknown", None
        if item.get("blocked", False) is not False:
            return "blocked", None
        if (not all(callable(item[k]) for k in ("preflight", "review_plan", "implement", "review_final"))
                or not {"task", "catalog", "failures"} <= item.keys()):
            return "unknown", None
        gate, folder = item["gate"], Path(item["folder"])
        st = gate.status()
        if st["paused"] is not False:
            return "paused", None
        if st["state"] != "open":
            return "closed", None
        rows = st["steps"]
        if any(r["status"] == "unknown" for r in rows):
            return "unknown outcome", None
        idx = next((i for i, r in enumerate(rows) if r["status"] != "charged"), len(rows))
        if idx >= len(gate.steps):
            return "blocked", None
        marker = folder / f"{idx:02d}.started.json"
        if marker.exists() or marker.is_symlink():
            return "started", None
        if isinstance(gate, gmod.Gate):  # pure check, before any probe
            try:
                team.revalidate(gate.plan, item["task"], item["catalog"], item["failures"])
            except ValueError:
                return "stale", None
        step, actor, _ = gate.steps[idx]
        prov = _route(gate, step, actor, providers)
    except Exception:
        return "unknown", None
    return (None, prov) if _name(prov) else ("unmapped", None)


def _guard(avail, item, providers, probe, now, prov):
    """Preflight passed to advance. It is re-run fresh at reserve time and again before start."""
    host = item["preflight"]

    def preflight(info):
        try:
            return (type(info) is dict and _route(item["gate"], info["step"], info["actor"], providers) == prov
                    and item["gate"].status()["paused"] is False
                    and avail.waiting(prov, now) is False
                    and probe(prov) is True and host(info) is True
                    and avail.waiting(prov, now) is False
                    and item["gate"].status()["paused"] is False)
        except Exception:
            return False
    return preflight


def wake(avail, items, now, providers, probe, advance=supervise.advance):
    """Scan items round-robin after the last dispatched id; advance the first eligible one, at most once."""
    if type(providers) is not dict or not callable(probe) or not callable(advance):
        raise ValueError("providers must be a dict; probe and advance must be callable")
    providers, items = dict(providers), list(items)
    avail.observe(now)
    ids = [item.get("id") if type(item) is dict else None for item in items]
    good = [i for i in ids if _id(i)]
    dup = {i for i, count in Counter(good).items() if count > 1}
    last = avail.cursor()
    start = next((n + 1 for n, i in enumerate(ids) if _id(i) and i not in dup and i == last), 0)
    skipped, seen = [], {}
    for n in list(range(start, len(items))) + list(range(start)):
        item, iid = items[n], ids[n]
        if not _id(iid):
            skipped.append((iid, "unknown"))
            continue
        why, prov = ("duplicate id", None) if iid in dup else _screen(item, providers)
        if why is None:
            if prov not in seen:
                if avail.waiting(prov, now):
                    seen[prov] = "waiting"
                else:
                    try:
                        seen[prov] = None if probe(prov) is True else "probe refused"
                    except Exception:
                        seen[prov] = "probe error"
            why = seen[prov]
        if why is not None:
            skipped.append((iid, why))
            continue
        avail.mark(iid)  # commit the selection before advance
        state = advance(item["gate"], item["folder"], item["task"], item["catalog"], item["failures"],
                        _guard(avail, item, providers, probe, now, prov),
                        item["review_plan"], item["implement"], item["review_final"])
        return {"dispatched": iid, "provider": prov, "state": state, "skipped": skipped}
    return {"dispatched": None, "provider": None, "state": None, "skipped": skipped}
