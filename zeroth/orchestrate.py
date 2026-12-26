"""Durable zero-LLM orchestrator: one SQLite store, one trusted host scheduler, one dispatch per tick.

The host supplies the clock, the callback registry and a live preflight. Task data can only name a
registered callback. This module starts no process, opens no network connection and makes no model
call. It never retries an uncertain outcome, renews a grant or switches provider on its own.

Dispatch order: reserve (commit), preflight, recheck and mark started (commit), callback, receipt
(commit). A crash before the start marker proves that nothing was launched. A crash after it leaves
an unknown outcome that only reconcile() or a matching completion can settle.

See docs/orchestrator.md for the state tables, host duties and limits.
"""
import contextlib
import json
import sqlite3
from pathlib import Path

from . import schedule
from .continuity import diagnose
from .journal import publish
from .schedule import LIVE, UNCERTAIN, canon, digest, is_hex, is_id, is_int, require

VERSION = 1
LAUNCH_GRACE = 120      # seconds for a launch callback to return its receipt
RENOTIFY = 1800         # a condition that flaps is not announced again within this period
MAX_DEFERS = 10
SAFETY = ("reconcile", "completion-conflict", "task-held", "task-expired", "task-review",
          "deadline-missed", "launch-refused")  # still tracked and announced while stopped
MAX_RESET = 8 * 86400   # a reset further away than this is not credible
SCHEMA = (
    "CREATE TABLE meta(id INTEGER PRIMARY KEY CHECK(id=1), store TEXT NOT NULL, owner TEXT NOT NULL,"
    " paused INTEGER NOT NULL CHECK(paused IN (0,1)), pause_reason TEXT, high INTEGER NOT NULL,"
    " ends_at INTEGER NOT NULL, max_active INTEGER NOT NULL, tick_seconds INTEGER NOT NULL,"
    " low_water INTEGER NOT NULL, last_tick INTEGER,"
    " tick_seq INTEGER NOT NULL)",
    "CREATE TABLE task(seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, spec TEXT NOT NULL,"
    " digest TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN"
    " ('ready','active','review','done','held','expired','cancelled')), reason TEXT,"
    " not_before INTEGER NOT NULL DEFAULT 0, refusals INTEGER NOT NULL DEFAULT 0)",
    "CREATE TRIGGER task_frozen BEFORE UPDATE OF seq,id,spec,digest ON task"
    " BEGIN SELECT RAISE(ABORT,'immutable task'); END",
    "CREATE TRIGGER task_kept BEFORE DELETE ON task BEGIN SELECT RAISE(ABORT,'immutable task'); END",
    "CREATE TABLE attempt(id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES task(id), n INTEGER NOT NULL,"
    " provider TEXT NOT NULL, cost INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN"
    " ('reserved','started','running','stalled','lost','unknown','settled','released')), reason TEXT,"
    " reserved_at INTEGER NOT NULL, started_at INTEGER, hard_due INTEGER, progress_due INTEGER,"
    " progress_seq INTEGER NOT NULL DEFAULT 0, handle TEXT, outcome TEXT, evidence TEXT, failure TEXT,"
    " charged INTEGER, record TEXT, settled_at INTEGER, conflict INTEGER NOT NULL DEFAULT 0,"
    " UNIQUE(task,n))",
    "CREATE TABLE checkpoint(attempt TEXT NOT NULL REFERENCES attempt(id), evidence TEXT NOT NULL,"
    " seq INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(attempt,evidence))",
    "CREATE TABLE permit(task TEXT PRIMARY KEY REFERENCES task(id), digest TEXT NOT NULL,"
    " issuer TEXT NOT NULL, expires_at INTEGER NOT NULL, revoked INTEGER NOT NULL)",
    "CREATE TABLE provider(name TEXT PRIMARY KEY, windows TEXT NOT NULL, auth_age INTEGER NOT NULL,"
    " quota_age INTEGER NOT NULL, lanes INTEGER NOT NULL)",
    "CREATE TABLE auth(provider TEXT PRIMARY KEY, status TEXT NOT NULL, observed_at INTEGER NOT NULL,"
    " expires_at INTEGER)",
    "CREATE TABLE quota(provider TEXT NOT NULL, window TEXT NOT NULL, status TEXT NOT NULL,"
    " observed_at INTEGER NOT NULL, exhausted_at INTEGER, reset_at INTEGER, PRIMARY KEY(provider,window))",
    "CREATE TABLE budget(scope TEXT PRIMARY KEY, ceiling INTEGER NOT NULL)",
    "CREATE TABLE external(source TEXT PRIMARY KEY, provider TEXT NOT NULL, state TEXT NOT NULL,"
    " observed_at INTEGER NOT NULL, max_age INTEGER NOT NULL, attention TEXT NOT NULL)",
    "CREATE TABLE event(seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, kind TEXT NOT NULL,"
    " subject TEXT NOT NULL, key TEXT UNIQUE, data TEXT NOT NULL)",
    "CREATE TRIGGER event_frozen BEFORE UPDATE ON event BEGIN SELECT RAISE(ABORT,'append only'); END",
    "CREATE TRIGGER event_kept BEFORE DELETE ON event BEGIN SELECT RAISE(ABORT,'append only'); END",
    "CREATE TABLE notice(kind TEXT NOT NULL, subject TEXT NOT NULL, source TEXT NOT NULL,"
    " generation INTEGER NOT NULL, open INTEGER NOT NULL, muted INTEGER NOT NULL, data TEXT NOT NULL,"
    " opened_at INTEGER NOT NULL, seen_at INTEGER NOT NULL, delivered_at INTEGER,"
    " tries INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(kind,subject))",
)


def _connect(path, mode):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=" + mode, uri=True, timeout=5,
                         isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
    except sqlite3.DatabaseError as error:
        db.close()
        raise ValueError(f"not an orchestrator store: {error}") from None
    return db


@contextlib.contextmanager
def _transaction(db, begin="BEGIN IMMEDIATE"):
    db.execute(begin)
    try:
        yield db
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


class Store:
    def __init__(self, db, readonly=False):
        """Internal. Use Store.create or Store.open."""
        self._db = db
        try:
            if readonly:
                db.execute("PRAGMA query_only=ON")
            ok = (db.execute("PRAGMA user_version").fetchone()[0] == VERSION
                  and db.execute("PRAGMA quick_check").fetchone()[0] == "ok")
            schema = {r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")}
            row = db.execute("SELECT store,owner FROM meta WHERE id=1").fetchone() if ok else None
            require(ok and row is not None and schema == set(SCHEMA), "unexpected schema or damage")
        except (sqlite3.DatabaseError, ValueError) as error:
            db.close()
            raise ValueError(f"not an orchestrator store: {error}") from None
        self.id, self.owner = row

    # Lifecycle

    @classmethod
    def create(cls, path, *, store, owner, now, ends_at, max_active=1, tick_seconds=300, low_water=1):
        """Publish a complete new store. An existing path is never touched. Work needs grants first."""
        require(is_id(store) and is_id(owner), "store and owner ids required")
        require(is_int(now) and is_int(ends_at) and ends_at > now, "a future window end is required")
        require(is_int(max_active, 1, 64) and is_int(tick_seconds, 1, 86400) and is_int(low_water, 1, 1000),
                "invalid limits")

        def write(stage):
            db = sqlite3.connect(stage, isolation_level=None)
            try:
                with _transaction(db):
                    for statement in SCHEMA:
                        db.execute(statement)
                    db.execute("INSERT INTO meta VALUES(1,?,?,0,NULL,?,?,?,?,?,NULL,0)",
                               (store, owner, now, ends_at, max_active, tick_seconds, low_water))
                    db.execute(f"PRAGMA user_version={VERSION}")
            finally:
                db.close()

        try:
            publish(Path(path), write)
        except FileExistsError:
            raise ValueError("store path already exists") from None
        return cls.open(path)

    @classmethod
    def open(cls, path, readonly=False):
        """Reopen a store. A missing path is an error. An independent monitor uses readonly=True."""
        path = Path(path)
        require(path.is_file() and not path.is_symlink(), "no orchestrator store at path")
        return cls(_connect(path, "ro" if readonly else "rw"), readonly)

    def close(self):
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    @contextlib.contextmanager
    def _write(self, now):
        require(is_int(now), "now must be a non-negative integer epoch")
        with _transaction(self._db) as db:
            high = db.execute("SELECT high FROM meta").fetchone()[0]
            require(now >= high, "clock moved backwards")
            db.execute("UPDATE meta SET high=?", (now,))
            yield db

    @staticmethod
    def _event(db, now, kind, subject, data=None, key=None):
        db.execute("INSERT INTO event(at,kind,subject,key,data) VALUES(?,?,?,?,?)",
                   (now, kind, subject, key, canon(data or {})))

    def _owner(self, actor):
        if actor != self.owner:
            raise PermissionError("owner only")

    # Owner controls

    def pause(self, now, actor, reason):
        """Any identified actor may stop new work. In-flight work is not cancelled."""
        require(is_id(actor) and type(reason) is str and 0 < len(reason) <= 500, "actor and reason required")
        with self._write(now) as db:
            db.execute("UPDATE meta SET paused=1,pause_reason=?", (reason,))
            self._event(db, now, "paused", actor, {"reason": reason})

    def resume(self, now, actor):
        self._owner(actor)
        with self._write(now) as db:
            db.execute("UPDATE meta SET paused=0,pause_reason=NULL")
            self._event(db, now, "resumed", actor)

    def configure(self, now, actor, name, *, windows, auth_age, quota_age, lanes=1):
        """Declare one provider and every quota window that must be verified before dispatch."""
        self._owner(actor)
        require(is_id(name) and type(windows) in (list, tuple) and windows
                and len(windows) <= 8 and all(map(is_id, windows)) and len(set(windows)) == len(windows),
                "provider name and unique windows required")
        require(is_int(auth_age, 1) and is_int(quota_age, 1) and is_int(lanes, 1, 64), "invalid limits")
        with self._write(now) as db:
            db.execute("INSERT OR REPLACE INTO provider VALUES(?,?,?,?,?)",
                       (name, canon(sorted(windows)), auth_age, quota_age, lanes))
            self._event(db, now, "provider-configured", name, {"windows": sorted(windows), "lanes": lanes})

    def set_budget(self, now, actor, scope, ceiling):
        """Set the cumulative ceiling for "*" or one provider. Charges are never reset."""
        self._owner(actor)
        require((scope == "*" or is_id(scope)) and is_int(ceiling), "scope and ceiling required")
        with self._write(now) as db:
            db.execute("INSERT OR REPLACE INTO budget VALUES(?,?)", (scope, ceiling))
            self._event(db, now, "budget-set", scope, {"ceiling": ceiling})

    def grant(self, now, actor, task, spec_digest, expires_at):
        """Authorize exactly one spec until an expiry. A changed spec needs a new task and grant."""
        self._owner(actor)
        require(is_int(expires_at) and expires_at > now, "future expiry required")
        with self._write(now) as db:
            require(self._task(db, task)["digest"] == spec_digest, "grant does not match the task spec")
            db.execute("INSERT OR REPLACE INTO permit VALUES(?,?,?,?,0)", (task, spec_digest, actor, expires_at))
            self._cap_attempts(db, expires_at, task=task)
            self._event(db, now, "granted", task, {"digest": spec_digest, "expires_at": expires_at})

    def revoke(self, now, actor, task):
        """Withdraw authority at once. In-flight work cannot be recalled, so it goes to reconciliation."""
        require(is_id(actor), "actor required")
        with self._write(now) as db:
            db.execute("UPDATE permit SET revoked=1 WHERE task=?", (task,))
            self._cap_attempts(db, now, task=task)
            self._event(db, now, "revoked", task, {"actor": actor})

    # Tasks

    @staticmethod
    def _task(db, task):
        row = db.execute("SELECT * FROM task WHERE id=?", (task,)).fetchone()
        require(row is not None, "unknown task")
        return row

    def add(self, now, spec):
        """Queue one immutable spec and return its digest. An identical repeat changes nothing."""
        spec = schedule.validate(spec)
        sha = digest(spec)
        with self._write(now) as db:
            row = db.execute("SELECT digest FROM task WHERE id=?", (spec["id"],)).fetchone()
            if row is not None:
                require(row[0] == sha, "task id already bound to another spec")
                return sha
            require(spec["deadline"] is None or spec["deadline"] > now, "deadline already passed")
            db.execute("INSERT INTO task(id,spec,digest,state) VALUES(?,?,?,'ready')", (spec["id"], canon(spec), sha))
            self._event(db, now, "queued", spec["id"], {"digest": sha})
        return sha

    def _move(self, db, now, task, state, reason=None, **data):
        db.execute("UPDATE task SET state=?,reason=? WHERE id=?", (state, reason, task))
        self._event(db, now, "task-" + state, task, {"reason": reason, **data})

    def cancel(self, now, actor, task, reason):
        """Withdraw idle work. An active attempt must be settled first."""
        self._owner(actor)
        require(is_id(reason), "reason id required")
        with self._write(now) as db:
            require(self._task(db, task)["state"] in ("ready", "held", "expired"), "task is not idle")
            self._move(db, now, task, "cancelled", reason)

    def requeue(self, now, actor, task, evidence):
        """The owner returns a held task after a new diagnosis. The attempt cap still applies."""
        self._owner(actor)
        require(is_hex(evidence), "evidence digest required")
        with self._write(now) as db:
            row = self._task(db, task)
            require(row["state"] == "held", "task is not held")
            require(self._failures(db, task) < json.loads(row["spec"])["max_attempts"],
                    "attempt cap reached; queue a new task")
            self._move(db, now, task, "ready", evidence=evidence)

    def accept(self, now, reviewer, task, dispatch_id, evidence, approve):
        """Record an independent verdict on the exact completed evidence."""
        require(is_id(reviewer) and type(approve) is bool, "reviewer and verdict required")
        with self._write(now) as db:
            row, att = self._task(db, task), self._attempt(db, dispatch_id)
            latest, conflict = db.execute(
                "SELECT MAX(n), MAX(conflict) FROM attempt WHERE task=?", (task,)
            ).fetchone()
            require(row["state"] == "review" and att["task"] == task and att["outcome"] == "ok"
                    and att["n"] == latest and att["state"] == "settled"
                    and att["evidence"] == evidence, "verdict does not match the completed evidence")
            require(conflict == 0, "resolve conflicting completions before review")
            require(reviewer != json.loads(row["spec"])["actor"], "independent reviewer required")
            self._move(db, now, task, "done" if approve else "held", None if approve else "rejected",
                       reviewer=reviewer, evidence=evidence, dispatch=dispatch_id)

    # Observations

    def observe_auth(self, now, provider, status, observed_at, expires_at=None):
        require(status in schedule.AUTH and is_int(observed_at) and observed_at <= now
                and (expires_at is None or is_int(expires_at)), "invalid auth observation")
        with self._write(now) as db:
            self._known(db, provider)
            old = db.execute("SELECT status,observed_at FROM auth WHERE provider=?", (provider,)).fetchone()
            if old and (old["observed_at"] > observed_at
                        or (old["observed_at"] == observed_at and old["status"] != "ok")):
                return False
            db.execute("INSERT OR REPLACE INTO auth VALUES(?,?,?,?)", (provider, status, observed_at, expires_at))
            if expires_at is not None:
                self._cap_attempts(db, expires_at, provider=provider)
            if old is None or old["status"] != status:
                self._event(db, now, "auth-" + status, provider)
        return True

    def observe_quota(self, now, provider, window, status, observed_at, reset_at=None):
        with self._write(now) as db:
            self._quota(db, now, provider, window, status, observed_at, reset_at)

    @staticmethod
    def _known(db, provider):
        row = db.execute("SELECT * FROM provider WHERE name=?", (provider,)).fetchone()
        require(row is not None, "unknown provider")
        return row

    def _quota(self, db, now, provider, window, status, observed_at, reset_at):
        """Distinguish an exhaustion hold from the expiry of a positive reading."""
        require(status in schedule.QUOTA and is_int(observed_at) and observed_at <= now
                and (reset_at is None or is_int(reset_at)), "invalid quota observation")
        require(window in json.loads(self._known(db, provider)["windows"]), "window not configured")
        old = db.execute("SELECT * FROM quota WHERE provider=? AND window=?", (provider, window)).fetchone()
        spent, reset = (old["exhausted_at"], old["reset_at"]) if old else (None, None)
        boundary = reset_at if reset_at is not None and observed_at < reset_at <= observed_at + MAX_RESET else None
        if status == "exhausted":
            # A later positive reading already verified this past reset. Replaying
            # it must not turn the next ordinary rollover into a new hold.
            if (old and old["status"] in ("available", "low") and old["observed_at"] > observed_at
                    and boundary is not None and old["observed_at"] >= boundary):
                return
            if spent is None and boundary is not None:
                reset = None
            spent = max(spent or 0, observed_at)
            if boundary is not None:
                reset = max(reset or 0, boundary)
        elif status in ("available", "low") and (not old or observed_at >= old["observed_at"]):
            if spent is None or observed_at >= max(spent + 1, reset or 0):
                spent = None
                if reset is not None and observed_at >= reset:
                    reset = None
                if boundary is not None:
                    reset = min(reset, boundary) if reset is not None else boundary
        rank = schedule.QUOTA.index
        if old and (old["observed_at"] > observed_at
                    or (old["observed_at"] == observed_at and rank(old["status"]) > rank(status))):
            status, observed_at = old["status"], old["observed_at"]
        db.execute("INSERT OR REPLACE INTO quota VALUES(?,?,?,?,?,?)",
                   (provider, window, status, observed_at, spent, reset))
        if old is None or (old["status"], old["reset_at"]) != (status, reset):
            self._event(db, now, "quota-" + status, provider, {"window": window, "reset_at": reset})

    def observe_external(self, now, source, provider, state, observed_at, max_age, attention=()):
        """Record work outside this store that shares a provider lane, such as a board runner.

        attention lists condition ids that its adapter wants tracked as one deduplicated notice.
        """
        require(type(attention) in (list, tuple) and len(attention) <= 16 and all(map(is_id, attention)),
                "attention: condition ids required")
        require(is_id(source) and state in ("active", "idle", "unknown") and is_int(observed_at)
                and observed_at <= now and is_int(max_age, 1), "invalid external observation")
        with self._write(now) as db:
            self._known(db, provider)
            old = db.execute("SELECT state,observed_at FROM external WHERE source=?", (source,)).fetchone()
            if old and old["observed_at"] > observed_at:
                return False
            db.execute("INSERT OR REPLACE INTO external VALUES(?,?,?,?,?,?)",
                       (source, provider, state, observed_at, max_age, canon(sorted(set(attention)))))
            if old is None or old["state"] != state:
                self._event(db, now, "external-" + state, source, {"provider": provider})
        return True

    def observe_process(self, now, dispatch_id, alive):
        """A live process never renews progress. A dead one without a completion becomes lost."""
        require(alive in (True, False, None) and type(alive) in (bool, type(None)), "invalid liveness")
        with self._write(now) as db:
            att = self._attempt(db, dispatch_id)
            if alive is False and att["state"] in ("started", "running", "stalled"):
                self._uncertain(db, now, att, "lost", "process-gone")

    def progress(self, now, dispatch_id, seq, evidence):
        """Renew the progress deadline only for a checkpoint with evidence not seen before."""
        require(is_int(seq, 1) and is_hex(evidence), "checkpoint sequence and evidence digest required")
        with self._write(now) as db:
            att = self._attempt(db, dispatch_id)
            require(att["state"] in ("started", "running", "stalled"), "attempt is not running")
            if (seq <= att["progress_seq"] or now >= att["hard_due"] or db.execute(
                    "SELECT 1 FROM checkpoint WHERE attempt=? AND evidence=?", (att["id"], evidence)).fetchone()):
                return False
            due = min(att["hard_due"], now + json.loads(self._task(db, att["task"])["spec"])["progress_seconds"])
            db.execute("INSERT INTO checkpoint VALUES(?,?,?,?)", (att["id"], evidence, seq, now))
            db.execute("UPDATE attempt SET progress_seq=?,progress_due=?,reason=NULL,"
                       "state=CASE state WHEN 'stalled' THEN 'running' ELSE state END WHERE id=?", (seq, due, att["id"]))
        return True

    # Attempts

    @staticmethod
    def _attempt(db, dispatch_id):
        row = db.execute("SELECT * FROM attempt WHERE id=?", (dispatch_id,)).fetchone()
        require(row is not None, "unknown dispatch")
        return row

    @staticmethod
    def _failures(db, task):
        return db.execute("SELECT count(*) FROM attempt WHERE task=? AND outcome='failed'", (task,)).fetchone()[0]

    def _uncertain(self, db, now, att, state, reason):
        db.execute("UPDATE attempt SET state=?,reason=? WHERE id=?", (state, reason, att["id"]))
        self._event(db, now, "attempt-" + state, att["task"], {"dispatch": att["id"], "reason": reason})

    def _release(self, db, now, att, reason):
        """Nothing was started, so refund the reservation and retry later with a bounded backoff."""
        n = self._task(db, att["task"])["refusals"]
        db.execute("UPDATE attempt SET state='released',reason=?,settled_at=? WHERE id=?", (reason, now, att["id"]))
        db.execute("UPDATE task SET refusals=refusals+1,not_before=? WHERE id=?",
                   (now + min(60 * 2 ** min(n, 6), 3600), att["task"]))
        self._move(db, now, att["task"], "ready", reason, dispatch=att["id"])

    @staticmethod
    def _cap_attempts(db, end, *, task=None, provider=None):
        """Persist the shorter limit before another observation can replace it."""
        db.execute("UPDATE attempt SET hard_due=min(hard_due,?),progress_due=min(progress_due,?)"
                   " WHERE (task=? OR provider=?) AND state IN ('started','running','stalled','unknown')",
                   (end, end, task, provider))

    def _tighten(self, db):
        """Authority that now ends sooner shortens a live attempt. Nothing ever extends one."""
        view = self._view(db)
        for att in view["attempts"]:
            if att["state"] in ("started", "running", "stalled", "unknown"):
                end = min(schedule.limits(view, view["tasks"][att["task"]]).values())
                if end < att["hard_due"]:
                    db.execute("UPDATE attempt SET hard_due=?,progress_due=min(progress_due,?) WHERE id=?",
                               (end, end, att["id"]))

    def _sweep(self, db, now):
        self._tighten(db)
        for row in db.execute("SELECT id,spec FROM task WHERE state='ready' ORDER BY seq").fetchall():
            due = json.loads(row["spec"])["deadline"]
            if due is not None and now >= due:
                self._move(db, now, row["id"], "expired", "deadline-passed")
        for att in db.execute("SELECT * FROM attempt WHERE state IN ('reserved','started','running')").fetchall():
            if att["state"] == "reserved" and now >= att["reserved_at"] + LAUNCH_GRACE:
                self._release(db, now, att, "never-started")
            elif att["state"] == "started" and now >= min(att["started_at"] + LAUNCH_GRACE, att["hard_due"]):
                self._uncertain(db, now, att, "unknown", "no-launch-receipt")
            elif att["state"] == "running" and now >= min(att["progress_due"], att["hard_due"]):
                self._uncertain(db, now, att, "stalled",
                                "time-limit" if now >= att["hard_due"] else "progress-overdue")

    def recover(self, now):
        """Call once at host startup, when no other scheduler can be running on this store."""
        with self._write(now) as db:
            for att in db.execute("SELECT * FROM attempt WHERE state IN ('reserved','started')").fetchall():
                if att["state"] == "reserved":
                    self._release(db, now, att, "never-started")
                else:
                    self._uncertain(db, now, att, "unknown", "interrupted-launch")
            self._sweep(db, now)

    def complete(self, now, dispatch_id, outcome, evidence, *, actual=None, failure=None,
                 window=None, reset_at=None):
        """Durably record one completion. An exact repeat is a no-op, a different one is a conflict.

        ok needs a separate verdict when the spec asks for review. failed needs a failure of the form
        {"class": id, "artifact": digest}. deferred names the exhausted quota window. A missing actual
        cost charges the full reservation.
        """
        require(outcome in ("ok", "failed", "deferred", "unknown") and is_hex(evidence),
                "outcome and evidence digest required")
        require(actual is None or is_int(actual), "invalid actual cost")
        require((outcome == "failed") == (failure is not None) and (failure is None or (
            type(failure) is dict and set(failure) == {"class", "artifact"} and is_id(failure["class"])
            and is_hex(failure["artifact"]))), "a failed outcome needs a class and artifact digest")
        require((outcome == "deferred") == (window is not None) and (reset_at is None or window is not None),
                "a deferred outcome needs its quota window")
        record = digest([outcome, evidence, actual, failure, window, reset_at])
        with self._write(now) as db:
            att = self._attempt(db, dispatch_id)
            if att["state"] == "settled" and att["record"] == record:
                return {"applied": False, "reason": "duplicate"}
            if att["state"] in ("settled", "released", "reserved"):
                db.execute("UPDATE attempt SET conflict=1 WHERE id=?", (dispatch_id,))
                self._event(db, now, "completion-conflict", att["task"],
                            {"dispatch": dispatch_id, "outcome": outcome, "evidence": evidence})
                if self._task(db, att["task"])["state"] == "ready":
                    self._move(db, now, att["task"], "held", "conflicting-completion")
                return {"applied": False, "reason": "conflict"}
            if outcome == "unknown":
                if att["state"] != "unknown":
                    self._uncertain(db, now, att, "unknown", "reported-unknown")
                return {"applied": True, "reason": None}
            self._settle(db, now, att, outcome, evidence, record, actual, failure, window, reset_at)
        return {"applied": True, "reason": None}

    def _settle(self, db, now, att, outcome, evidence, record, actual, failure, window, reset_at):
        task = self._task(db, att["task"])
        spec, print_ = json.loads(task["spec"]), failure and digest(failure)
        repeated = failure is not None and db.execute(
            "SELECT 1 FROM attempt WHERE task=? AND failure=?", (att["task"], print_)).fetchone()
        charged = att["cost"] if actual is None else actual
        db.execute("UPDATE attempt SET state='settled',reason=NULL,outcome=?,evidence=?,failure=?,charged=?,"
                   "record=?,settled_at=? WHERE id=?",
                   (outcome, evidence, print_, charged, record, now, att["id"]))
        self._event(db, now, "completed", att["task"],
                    {"dispatch": att["id"], "outcome": outcome, "evidence": evidence, "charged": charged,
                     "reserved": att["cost"], "late": spec["deadline"] is not None and now >= spec["deadline"]},
                    key="completed:" + att["id"])
        if outcome == "ok":
            state, reason = ("review", "awaiting-verdict") if spec["review"] else ("done", None)
        elif outcome == "deferred":
            self._quota(db, now, att["provider"], window, "exhausted", now, reset_at)
            defers = db.execute("SELECT count(*) FROM attempt WHERE task=? AND outcome='deferred'",
                                (att["task"],)).fetchone()[0]
            state, reason = ("held", "deferred-repeatedly") if defers >= MAX_DEFERS else ("ready", "deferred")
        elif repeated:
            state, reason = "held", "repeated-failure"
        elif self._failures(db, att["task"]) >= spec["max_attempts"]:
            state, reason = "held", "attempts-exhausted"
        else:
            state, reason = "ready", "retry"
        self._move(db, now, att["task"], state, reason, dispatch=att["id"])

    def clear_conflict(self, now, actor, dispatch_id, evidence):
        """The owner has compared both completions. A held task still needs requeue or cancel."""
        self._owner(actor)
        require(is_hex(evidence), "evidence digest required")
        with self._write(now) as db:
            att = self._attempt(db, dispatch_id)
            db.execute("UPDATE attempt SET conflict=0 WHERE id=?", (dispatch_id,))
            self._event(db, now, "conflict-cleared", att["task"], {"dispatch": dispatch_id, "evidence": evidence})

    def reconcile(self, now, lookup):
        """Ask a trusted read-only lookup about each uncertain attempt. Silence settles nothing.

        lookup(info) returns {"state": "unknown"}, or one of these with an "evidence" digest:
        "unissued" (nothing was launched), "running" (with "handle"), "dead" (terminated and its
        effects were checked), or "completed" with "result", the keyword arguments for complete().
        """
        out = {}
        with _transaction(self._db, "BEGIN") as db:
            rows = [dict(r) for r in db.execute(
                "SELECT * FROM attempt WHERE state IN ('stalled','lost','unknown') ORDER BY reserved_at,id")]
        for att in rows:
            try:
                found = lookup({k: att[k] for k in ("id", "task", "n", "state", "handle", "started_at")})
                out[att["id"]] = self._reconciled(now, att, found)
            except Exception as error:  # one broken lookup must not hide the others
                out[att["id"]] = "lookup-error:" + type(error).__name__
        return out

    def _reconciled(self, now, att, found):
        state = found.get("state") if type(found) is dict else None
        if state == "completed":
            require(set(found) == {"state", "result"} and type(found["result"]) is dict, "malformed result")
            done = self.complete(now, att["id"], **found["result"])
            return done["reason"] or "completed"
        if state not in ("unissued", "running", "dead") or not is_hex(found.get("evidence")):
            return "unknown"
        if state == "dead":
            self.complete(now, att["id"], "failed", found["evidence"],
                          failure={"class": "worker-died", "artifact": found["evidence"]})
            return "dead"
        with self._write(now) as db:
            row = self._attempt(db, att["id"])
            if row["state"] != att["state"]:
                return "changed"
            if state == "unissued":
                if row["handle"] is not None or row["progress_seq"]:
                    return "contradicts-receipt"
                self._event(db, now, "reconciled", att["task"], {"dispatch": att["id"], "evidence": found["evidence"]})
                self._release(db, now, row, "verified-unissued")
                return "unissued"
            if row["state"] != "unknown" or not is_id(found.get("handle")) or now >= min(
                    row["progress_due"], row["hard_due"]):
                return "unknown"  # presence alone never revives lost or overdue work
            if row["handle"] not in (None, found["handle"]):
                return "contradicts-receipt"
            db.execute("UPDATE attempt SET state='running',reason=NULL,handle=? WHERE id=?",
                       (found["handle"], att["id"]))
            self._event(db, now, "reconciled", att["task"], {"dispatch": att["id"], "evidence": found["evidence"]})
            return "running"

    # Scheduling

    @staticmethod
    def _view(db, without=None):
        meta = dict(db.execute("SELECT * FROM meta").fetchone())
        rows = lambda table: [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]  # noqa: E731
        return {**meta, "paused": bool(meta["paused"]),
                "tasks": {t["id"]: {**t, "spec": json.loads(t["spec"])} for t in rows("task")},
                "attempts": [a for a in rows("attempt") if a["id"] != without],
                "grants": {g["task"]: g for g in rows("permit")},
                "providers": {p["name"]: {**p, "windows": json.loads(p["windows"])} for p in rows("provider")},
                "auth": {a["provider"]: a for a in rows("auth")},
                "quota": {(q["provider"], q["window"]): q for q in rows("quota")},
                "budgets": {b["scope"]: b["ceiling"] for b in rows("budget")}, "external": rows("external")}

    def tick(self, clock, callbacks, preflight, notify=None):
        """Sweep deadlines, launch at most one eligible task and refresh notices.

        clock() returns an integer epoch. callbacks maps names to trusted host launchers. A launcher
        must deduplicate on info["dispatch"], return promptly and answer {"accepted": bool,
        "handle": id or None}. preflight(info) must return exactly True: it rechecks identity, live
        pause, permissions and checkout. notify(notice) must return True once it is durably taken.
        """
        require(type(callbacks) is dict and all(is_id(k) and callable(f) for k, f in callbacks.items()),
                "callbacks must map ids to callables")
        require(callable(clock) and callable(preflight) and (notify is None or callable(notify)),
                "clock, preflight and notify must be callable")
        now = clock()
        with self._write(now) as db:
            # Read before any work, so a completion that arrives during this tick requests another one.
            db.execute("UPDATE meta SET last_tick=?,tick_seq=(SELECT coalesce(max(seq),0) FROM event)", (now,))
            self._sweep(db, now)
            first = schedule.choose(self._view(db), now, callbacks)
        refused, result = {}, None
        for task in first["order"]:
            result = self._dispatch(clock, callbacks, preflight, task)
            if result["state"] not in ("refused", "ineligible"):
                break
            refused[task], result = result["reason"], None
        now = clock()
        with self._write(now) as db:
            final = schedule.choose(self._view(db), now, callbacks)
            self._notices(db, now, final)
        delivered = self._deliver(now, notify, final["stop"] in ("paused", "window-ended")) if notify else 0
        return {"at": now, "dispatched": result, "refused": refused, "skipped": final["skipped"],
                "stop": first["stop"], "delivered": delivered}

    def due(self, now):
        """Why a tick is needed: "completion" (own or external) since the last tick, "periodic" fallback, or None."""
        require(is_int(now), "now must be a non-negative integer epoch")
        with _transaction(self._db, "BEGIN") as db:
            last, every, seq = db.execute("SELECT last_tick,tick_seconds,tick_seq FROM meta").fetchone()
            if db.execute("SELECT 1 FROM event WHERE seq>? AND kind IN ('completed','external-idle')", (seq,)).fetchone():
                return "completion"
        return "periodic" if last is None or now >= last + every else None

    def pulse(self, clock, callbacks, preflight, notify=None, limit=4):
        """Tick only when due, then again while launches or completions leave more to do.

        The host calls this right after recording a completion and also on its periodic schedule. The
        trigger is durable: if the host dies between complete() and pulse(), the next periodic call
        still sees it. limit bounds the ticks in one call and anything left stays due.
        """
        require(is_int(limit, 1, 64), "limit: 1 to 64 required")
        trigger, ticks = self.due(clock()), []
        while len(ticks) < limit and (self.due(clock()) or (ticks and ticks[-1]["dispatched"])):
            ticks.append(self.tick(clock, callbacks, preflight, notify))
        return {"trigger": trigger, "ticks": ticks, "due": self.due(clock())}

    def _dispatch(self, clock, callbacks, preflight, task):
        with self._write(clock()) as db:
            now, view = db.execute("SELECT high FROM meta").fetchone()[0], self._view(db)
            picked = schedule.choose(view, now, callbacks)
            if task not in picked["order"]:
                return {"task": task, "state": "ineligible", "reason": picked["stop"] or "changed"}
            row = view["tasks"][task]
            spec, n = row["spec"], sum(a["task"] == task for a in view["attempts"]) + 1
            did = digest([self.id, task, row["digest"], n])
            db.execute("INSERT INTO attempt(id,task,n,provider,cost,state,reserved_at) VALUES(?,?,?,?,?,'reserved',?)",
                       (did, task, n, spec["provider"], spec["cost"], now))
            self._move(db, now, task, "active", dispatch=did, cost=spec["cost"])
        info = {"dispatch": did, "digest": row["digest"], "attempt": n, "store": self.id, "spec": spec}
        try:
            live = preflight(json.loads(canon(info))) is True
        except Exception:
            live = False
        with self._write(clock()) as db:
            now = db.execute("SELECT high FROM meta").fetchone()[0]
            att, view = self._attempt(db, did), self._view(db, without=did)
            if att["state"] != "reserved":
                return {"task": task, "state": "ineligible", "reason": "reservation-changed"}
            why = [] if live else ["preflight-refused"]
            why += ["conflicting-completion"] if att["conflict"] else []
            why += [r for r in [schedule.stopped(view, now)] if r]
            why += schedule.reasons(view, view["tasks"][task], now, callbacks, schedule.cycles(view["tasks"]))
            if why:
                self._release(db, now, att, why[0])
                return {"task": task, "state": "refused", "reason": why[0]}
            hard = min(now + spec["max_seconds"], *schedule.limits(view, view["tasks"][task]).values())
            db.execute("UPDATE attempt SET state='started',started_at=?,hard_due=?,progress_due=? WHERE id=?",
                       (now, hard, min(hard, now + spec["progress_seconds"]), did))
            self._event(db, now, "started", task, {"dispatch": did}, key="started:" + did)
        info.update(hard_due=hard)
        try:  # the only external effect in this module
            receipt, error = callbacks[spec["callback"]](json.loads(canon(info))), None
        except Exception as caught:
            receipt, error = None, "callback-raised:" + type(caught).__name__
        return self._receipt(clock(), task, did, receipt, error)

    def _receipt(self, now, task, did, receipt, error):
        good = (type(receipt) is dict and set(receipt) == {"accepted", "handle"}
                and type(receipt["accepted"]) is bool
                and (is_id(receipt["handle"]) if receipt["accepted"] else receipt["handle"] is None))
        with self._write(now) as db:
            att = self._attempt(db, did)
            late = att["state"] == "started" and now >= min(att["started_at"] + LAUNCH_GRACE, att["hard_due"])
            if late:
                self._uncertain(db, now, att, "unknown", "late-receipt")
            if late or att["state"] != "started":
                # Already uncertain or settled. Keep the handle as evidence for reconcile(), never as life.
                if good and receipt["accepted"] and att["handle"] is None:
                    db.execute("UPDATE attempt SET handle=? WHERE id=?", (receipt["handle"], did))
                self._event(db, now, "receipt-ignored", task, {"dispatch": did, "state": att["state"], "good": good})
                att = self._attempt(db, did)
                return {"task": task, "state": att["state"], "reason": att["reason"], "dispatch": did}
            if not good:
                state, reason = "unknown", error or "malformed-receipt"
                self._uncertain(db, now, att, state, reason)
            elif receipt["accepted"]:
                state, reason = "running", None
                db.execute("UPDATE attempt SET state='running',reason=NULL,handle=? WHERE id=?", (receipt["handle"], did))
                db.execute("UPDATE task SET refusals=0,reason=NULL WHERE id=?", (task,))
                self._event(db, now, "launched", task, {"dispatch": did, "handle": receipt["handle"]})
            elif att["progress_seq"]:
                state, reason = "unknown", "declined-after-progress"
                self._uncertain(db, now, att, state, reason)
            else:
                state, reason = "declined", "launcher-declined"
                self._release(db, now, att, reason)
        return {"task": task, "state": state, "reason": reason, "dispatch": did}

    # Notices

    @staticmethod
    def _conditions(view, choice, now):
        """Everything that needs a person or planner now, derived only from durable state."""
        out = {}
        for att in view["attempts"]:
            if att["state"] in UNCERTAIN:
                out["reconcile", att["task"]] = {"state": att["state"], "reason": att["reason"], "dispatch": att["id"]}
            if att["conflict"]:
                out["completion-conflict", att["id"]] = {"task": att["task"]}
        for key, task in view["tasks"].items():
            due = task["spec"]["deadline"]
            if task["state"] in ("held", "expired", "review"):
                out["task-" + task["state"], key] = {"reason": task["reason"]}
            if task["state"] == "active" and due is not None and now >= due:
                out["deadline-missed", key] = {"deadline": due}
            if task["state"] == "ready" and task["refusals"] >= 3:
                out["launch-refused", key] = {"reason": task["reason"]}
        if view["paused"] or now >= view["ends_at"]:
            return out
        counts = {s: sum(t["state"] == s for t in view["tasks"].values()) for s in ("ready", "active", "review", "held")}
        if counts["ready"] < view["low_water"]:
            out["planning-needed", "pool"] = counts
        for ext in view["external"]:
            found = json.loads(ext["attention"])
            if found:
                out["external-attention", ext["source"]] = {"reason": ",".join(found)}
        live = any(a["state"] in LIVE for a in view["attempts"])
        skipped = choice["skipped"]
        if counts["ready"] and len(skipped) == counts["ready"] and not live:
            out["pool-blocked", "pool"] = {"tasks": sorted(skipped)}
        asks = {"unauthorized": "authorization-needed", "authorization-expired": "authorization-needed",
                "budget-missing": "budget-needed", "budget-exceeded": "budget-needed",
                "dependency-missing": "dependency-broken", "dependency-cycle": "dependency-broken",
                "dependency-failed": "dependency-broken", "callback-unknown": "configuration-needed",
                "provider-unknown": "configuration-needed"}
        for key, why in skipped.items():
            for reason in why:
                name = reason.split(":")[0]
                if name in asks:
                    out[asks[name], key] = {"reason": reason}
                elif name != "quota-waiting" and name.startswith(("auth-", "quota-", "external-")):
                    entry = out.setdefault(("capacity-check", view["tasks"][key]["spec"]["provider"]), {"reasons": []})
                    entry["reasons"] = sorted({*entry["reasons"], reason})
        return out

    def _notices(self, db, now, choice):
        """Open, refresh or close one row per condition. Repeats and brief flaps stay silent."""
        view = self._view(db)
        want = self._conditions(view, choice, now)
        frozen = view["paused"] or now >= view["ends_at"]
        have = {(r["kind"], r["subject"]): r for r in db.execute("SELECT * FROM notice").fetchall()}
        for (kind, subject), data in sorted(want.items()):
            row = have.get((kind, subject))
            # The source identifies one occurrence. A second lost attempt is news, a changed count is not.
            source = data.get("dispatch") or data.get("reason") or ""
            if row is None:
                db.execute("INSERT INTO notice VALUES(?,?,?,1,1,0,?,?,?,NULL,0)",
                           (kind, subject, source, canon(data), now, now))
                self._event(db, now, "notice-open", kind, {"subject": subject, "generation": 1})
                continue
            if row["open"] and row["source"] == source:
                last = row["delivered_at"]
                if not (row["muted"] and last is not None and now - last >= RENOTIFY):
                    db.execute("UPDATE notice SET data=?,seen_at=? WHERE kind=? AND subject=?",
                               (canon(data), now, kind, subject))
                    continue
            recent = row["delivered_at"] is not None and now - row["delivered_at"] < RENOTIFY
            quiet = row["source"] == source and recent
            db.execute("UPDATE notice SET source=?,generation=generation+?,open=1,muted=?,data=?,opened_at=?,"
                       "seen_at=?,delivered_at=?,tries=0 WHERE kind=? AND subject=?",
                       (source, int(not quiet), int(quiet), canon(data), now, now,
                        row["delivered_at"] if quiet else None, kind, subject))
            if not quiet:
                self._event(db, now, "notice-open", kind, {"subject": subject, "generation": row["generation"] + 1})
        for (kind, subject), row in have.items():
            if row["open"] and (kind, subject) not in want and not (
                    frozen and kind not in SAFETY):
                db.execute("UPDATE notice SET open=0,seen_at=? WHERE kind=? AND subject=?", (now, kind, subject))
                self._event(db, now, "notice-closed", kind, {"subject": subject})

    def _deliver(self, now, notify, frozen, limit=20):
        """At least once, with a stable key. The host deduplicates on that key."""
        done = 0
        fresh = [n for n in self.notices() if n["delivered_at"] is None and not (frozen and n["kind"] not in SAFETY)]
        for note in fresh[:limit]:
            try:
                taken = notify(json.loads(canon(note))) is True
            except Exception:
                taken = False
            with self._write(now) as db:
                db.execute("UPDATE notice SET tries=tries+1,delivered_at=? WHERE kind=? AND subject=? AND generation=?",
                           (now if taken else None, note["kind"], note["subject"], note["generation"]))
            done += taken
        return done

    # Read-only views, also valid on a store opened with readonly=True

    def notices(self):
        """Open notices, each with a stable key for this occurrence."""
        with _transaction(self._db, "BEGIN") as db:
            rows = [dict(r) for r in db.execute("SELECT * FROM notice WHERE open=1 ORDER BY opened_at,kind,subject")]
        return [{"key": digest([self.id, r["kind"], r["subject"], r["generation"]]), "kind": r["kind"],
                 "subject": r["subject"], "generation": r["generation"], "data": json.loads(r["data"]),
                 "opened_at": r["opened_at"], "seen_at": r["seen_at"], "delivered_at": r["delivered_at"],
                 "tries": r["tries"]} for r in rows]

    def events(self, after=0, limit=500):
        """Append-only log. A consumer keeps its own seq cursor and can replay after a crash."""
        require(is_int(after) and is_int(limit, 1, 5000), "invalid cursor")
        with _transaction(self._db, "BEGIN") as db:
            return [{**dict(r), "data": json.loads(r["data"])} for r in db.execute(
                "SELECT * FROM event WHERE seq>? ORDER BY seq LIMIT ?", (after, limit))]

    def status(self, now, callbacks=()):
        """Current state and continuity diagnosis without writing. It is not a launch instruction."""
        require(is_int(now), "now must be a non-negative integer epoch")
        with _transaction(self._db, "BEGIN") as db:
            view = self._view(db)
        choice = schedule.choose(view, now, callbacks)
        atts = [a for a in view["attempts"] if a["state"] in LIVE + UNCERTAIN]
        states = {a["state"] for a in atts}
        worker = "unknown" if states & set(UNCERTAIN) else "active" if states else "idle"
        why = {r for name in view["providers"] for r in schedule.capacity(view, name, now) if r.startswith("quota-")}
        quota = ("available" if view["providers"] and not why else
                 "waiting" if why and all(r.startswith("quota-waiting") for r in why) else "unknown")
        ready = sum(t["state"] == "ready" for t in view["tasks"].values())
        due = [a["progress_due"] for a in atts if a["progress_due"] is not None]
        started = view["last_tick"] if view["last_tick"] is not None else view["high"]
        diagnosis = diagnose(
            now=now, observed_at=now, max_age=1, paused=view["paused"], ends_at=view["ends_at"],
            scheduler_due=started + 2 * view["tick_seconds"], ready=ready, eligible=ready - len(choice["skipped"]),
            backlog=0, quota=quota, worker=worker, progress_due=min(due) if due and worker == "active" else None)
        return {"store": self.id, "at": now, "clock_ok": now >= view["high"], "paused": view["paused"],
                "pause_reason": view["pause_reason"], "ends_at": view["ends_at"], "last_tick": view["last_tick"],
                "diagnosis": list(diagnosis), "stop": choice["stop"], "eligible": choice["order"],
                "skipped": choice["skipped"],
                "tasks": {k: {"state": t["state"], "reason": t["reason"]} for k, t in view["tasks"].items()},
                "attempts": [{k: a[k] for k in ("id", "task", "n", "provider", "state", "reason", "cost", "handle",
                                                "started_at", "progress_due", "hard_due")} for a in atts],
                "budget": {s: {"ceiling": c, "committed": schedule.committed(view["attempts"], s)}
                           for s, c in view["budgets"].items()}}
