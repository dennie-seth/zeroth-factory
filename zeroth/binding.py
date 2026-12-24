"""Zeroth opt-in plan binding: a trusted host registry that pins each plan_id to one ledger and folder.

The registry is a dedicated SQLite file. create(path) provisions it exclusively and never resets it.
bind(path, plan_id, ledger, folder) pre-registers one immutable binding for a pristine new run.
wake(path, avail, items, now, providers, probe) reads the registry read-only and opens only the bound
Gate for each item. It then delegates at most once to availability.wake. Core modules are unchanged.
There are no commands, no network and no clock reads. Limits are described in docs/binding.md.
"""
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path

from zeroth import availability
from zeroth import gate as gmod

HEX64 = re.compile(r"[0-9a-f]{64}")
SCHEMA = (
    "CREATE TABLE zeroth_binding(id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)",
    "CREATE TABLE binding(plan TEXT PRIMARY KEY, ledger TEXT NOT NULL UNIQUE, folder TEXT NOT NULL"
    " UNIQUE, ldev TEXT, lino TEXT, fdev TEXT, fino TEXT, CHECK(ledger<>folder))",
    "CREATE TRIGGER binding_no_update BEFORE UPDATE ON binding BEGIN SELECT RAISE(ABORT,'immutable'); END",
    "CREATE TRIGGER binding_no_delete BEFORE DELETE ON binding BEGIN SELECT RAISE(ABORT,'immutable'); END",
    "INSERT INTO zeroth_binding VALUES(1,1)",
)


def _sql(path, mode):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=" + mode, uri=True, timeout=5,
                           isolation_level=None)


def _connect(path, mode):
    """Open an existing registry and read every row. A missing path is never created."""
    if os.path.islink(path) or not os.path.isfile(path):
        raise ValueError("no binding registry at path")
    db = _sql(path, mode)
    try:
        ok = db.execute("SELECT version FROM zeroth_binding WHERE id=1").fetchone() == (1,)
        rows = db.execute("SELECT plan,ledger,folder,ldev,lino,fdev,fino FROM binding").fetchall()
    except sqlite3.DatabaseError:
        ok = False
    if not ok:
        db.close()
        raise ValueError("not a binding registry")
    return db, {r[0]: tuple(r[1:]) for r in rows}


def _canon(p):
    try:
        return type(p) is str and p.isprintable() and os.path.isabs(p) and os.path.realpath(p) == p
    except (OSError, ValueError, RecursionError):
        return False


def _overlap(left, right):
    a, b = Path(left), Path(right)
    return a == b or a in b.parents or b in a.parents


def _ident(p):
    """(device, inode) as text where the platform reports an inode. Otherwise (None, None)."""
    st = os.stat(p, follow_symlinks=False)
    return (str(st.st_dev), str(st.st_ino)) if st.st_ino else (None, None)


def create(path):
    """Exclusively provision a new empty registry. Refuses any existing path."""
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        raise ValueError("registry path already exists") from None
    db = _sql(path, "rw")
    try:
        db.execute("BEGIN IMMEDIATE")
        for stmt in SCHEMA:
            db.execute(stmt)
        db.execute("COMMIT")
    finally:
        db.close()


def bind(path, plan_id, ledger, folder):
    """Immutably bind plan_id to a pristine ledger and an empty evidence folder. Idempotent for the same tuple."""
    if type(plan_id) is not str or not HEX64.fullmatch(plan_id):
        raise ValueError("plan_id must be 64 lowercase hex")
    if (not (_canon(ledger) and _canon(folder)) or _overlap(ledger, folder)
            or any(_overlap(os.path.realpath(path), p) for p in (ledger, folder))):
        raise ValueError("ledger and folder must be distinct absolute canonical paths")
    if not os.path.isfile(ledger) or not os.path.isdir(folder):
        raise ValueError("ledger file and evidence directory must exist")
    want = (ledger, folder, *_ident(ledger), *_ident(folder))
    db, rows = _connect(path, "rw")
    try:
        if rows.get(plan_id) == want:
            return None
        if plan_id in rows or any(_overlap(p, q) for r in rows.values()
                                  for p in (ledger, folder) for q in r[:2]):
            raise ValueError("binding conflict")
        g = gmod.Gate.open(ledger)
        try:
            st = g.status()
            fresh = g.plan_id == plan_id and st["state"] == "open" and not st["steps"]
        finally:
            g.close()
        if not fresh:
            raise ValueError("ledger plan mismatch or run not pristine")
        with os.scandir(folder) as it:
            if next(it, None) is not None:
                raise ValueError("evidence directory not empty")
        if (*_ident(ledger), *_ident(folder)) != want[2:]:
            raise ValueError("paths changed during bind")
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO binding VALUES(?,?,?,?,?,?,?)", (plan_id, *want))
            db.execute("COMMIT")
        except BaseException as e:
            if db.in_transaction:
                db.execute("ROLLBACK")
            if isinstance(e, sqlite3.IntegrityError):
                raise ValueError("binding conflict") from None
            raise
    finally:
        db.close()
    return None


def _prepare(item, rows, counts):
    """Return (gate, None) for a fully matching bound item. Otherwise return (None, fixed reason)."""
    if "gate" in item:
        return None, "malformed"
    pid, ledger, folder = item.get("plan_id"), item.get("ledger"), item.get("folder")
    if type(pid) is not str or not HEX64.fullmatch(pid) or not _canon(ledger) or not _canon(folder):
        return None, "malformed"
    row = rows.get(pid)
    if row is None:
        return None, "unbound"
    if counts[pid] > 1:
        return None, "conflicting plan"
    if (ledger, folder) != row[:2]:
        return None, "binding mismatch"
    try:
        if (*_ident(ledger), *_ident(folder)) != row[2:]:
            return None, "identity changed"
    except OSError:
        return None, "missing"
    if not os.path.isfile(ledger) or not os.path.isdir(folder):
        return None, "missing"
    try:
        g = gmod.Gate.open(ledger)
    except Exception:
        return None, "unreadable ledger"
    try:
        ok = g.plan_id == pid and (*_ident(ledger), *_ident(folder)) == row[2:]
    except OSError:
        ok = False
    if not ok:
        g.close()
        return None, "binding mismatch"
    return g, None


def wake(path, avail, items, now, providers, probe):
    """Translate ledger items into bound Gate items, then call availability.wake once. Gates are always closed."""
    db, rows = _connect(path, "ro")
    db.close()  # no registry connection or transaction stays open across callbacks
    items = list(items)
    counts = Counter(i.get("plan_id") for i in items if type(i) is dict and type(i.get("plan_id")) is str)
    out, gates, reasons = [], [], {}
    try:
        for item in items:
            iid = item.get("id") if type(item) is dict else None
            if not availability._id(iid):
                out.append({"id": iid})
                continue
            g, why = _prepare(item, rows, counts)
            if g is None:  # keep the id in place so that duplicates stay visible to the scheduler
                reasons[iid] = why
                out.append({"id": iid, "blocked": True})
            else:
                gates.append(g)
                out.append({**item, "gate": g})
        res = availability.wake(avail, out, now, providers, probe)
    finally:
        for g in gates:
            g.close()
    res["skipped"] = [(i, reasons[i] if w == "blocked" and i in reasons else w) for i, w in res["skipped"]]
    return res
