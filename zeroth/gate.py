"""Zeroth supervised approval gate: one durable SQLite cost ledger bound to one team.plan.

This is not a task queue and not authentication, and it makes no model calls. The trusted host
supplies the trusted task, catalog and failures. It also supplies an external preflight(info)
callable that checks lease, quota, actual revision and identity, and that callable must return True.

Steps run strictly in order: "plan_review", "implement:<stage id>"..., "final_review".
Each step is reserve(...), which returns a reservation receipt, then record(...), which returns a
step receipt. That step receipt is the prior_receipt for the next reserve.
Policy refusals raise ValueError. Storage failures propagate. Nothing is retried.

API: Gate.create(path, proposed, task, catalog, failures=()), Gate.open(path), g.plan_id, g.steps,
g.reserve(step, actor, plan_id, prior_receipt, task, catalog, failures, preflight),
g.record(step, actor, plan_id, reservation, outcome, evidence_hash, decision=None),
g.pause(), g.resume(), g.status(), g.close().
"""
import contextlib
import json
import os
import secrets
import sqlite3
from pathlib import Path

from zeroth import team

SCHEMA = (
    "CREATE TABLE meta(id INTEGER PRIMARY KEY CHECK(id=1), plan TEXT NOT NULL,"
    " budget INTEGER NOT NULL, paused INTEGER NOT NULL, state TEXT NOT NULL)",
    "CREATE TABLE steps(seq INTEGER PRIMARY KEY, step TEXT NOT NULL UNIQUE, actor TEXT NOT NULL,"
    " cost INTEGER NOT NULL, status TEXT NOT NULL, reservation TEXT NOT NULL, decision TEXT,"
    " evidence TEXT, receipt TEXT, unknown_evidence TEXT)",
)
REVIEWS = ("plan_review", "final_review")
OUTCOMES = ("ok", "failed", "unknown")


def _connect(path):
    # mode=rw never creates a file. isolation_level=None means only explicit transactions are used.
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True, timeout=5,
                           isolation_level=None)


@contextlib.contextmanager
def _tx(db, begin="BEGIN IMMEDIATE"):
    db.execute(begin)
    try:
        yield db
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _steps(p):
    a = p["allocation"]
    out = [("plan_review", a["plan_review"]["actor"], a["plan_review"]["cost"])]
    out += [("implement:" + s, a["implement"]["actor"], a["implement"]["cost"])
            for s in a["implement"]["stages"]]
    return tuple(out + [("final_review", a["final_review"]["actor"], a["final_review"]["cost"])])


class Gate:
    def __init__(self, db):
        """Internal. Use Gate.create or Gate.open."""
        self._db = db
        try:
            plan = json.loads(db.execute("SELECT plan FROM meta").fetchone()[0])
            ok = team.digest({k: v for k, v in plan.items() if k != "plan_id"}) == plan["plan_id"]
        except (sqlite3.DatabaseError, TypeError, KeyError, AttributeError, ValueError) as e:
            db.close()
            raise ValueError(f"not a gate ledger: {e}") from None
        if not ok:
            db.close()
            raise ValueError("ledger plan does not match its digest")
        self.plan, self.plan_id, self.steps = plan, plan["plan_id"], _steps(plan)

    @classmethod
    def create(cls, path, proposed, task, catalog, failures=()):
        """Bind a new ledger to a revalidated plan and the exact trusted budget. Refuses existing paths."""
        p = team.revalidate(proposed, task, catalog, failures)
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            raise ValueError("ledger path already exists") from None
        db = _connect(path)
        with _tx(db):
            for stmt in SCHEMA:
                db.execute(stmt)
            db.execute("INSERT INTO meta VALUES(1,?,?,0,'open')",
                       (json.dumps(p, sort_keys=True), task["budget_remaining"]))
        return cls(db)

    @classmethod
    def open(cls, path):
        """Reopen an existing ledger. A missing path is an error and is never created."""
        if not os.path.isfile(path):
            raise ValueError("no gate ledger at path")
        return cls(_connect(path))

    def _expect(self, step, actor, plan_id):
        if plan_id != self.plan_id:
            raise ValueError("wrong plan digest")
        for i, (name, who, cost) in enumerate(self.steps):
            if name == step:
                if actor != who:
                    raise ValueError("wrong actor for step")
                return i, cost
        raise ValueError("unknown stage id")

    def reserve(self, step, actor, plan_id, prior_receipt, task, catalog, failures, preflight):
        """Reserve the cost of the next step and return the reservation receipt.

        prior_receipt is None for plan_review. Otherwise it is the previous step's receipt, and the
        first implementation stage requires the plan_review approval receipt.
        """
        team.revalidate(self.plan, task, catalog, failures)
        idx, cost = self._expect(step, actor, plan_id)
        info = {"step": step, "actor": actor, "plan_id": plan_id,
                "revision": self.plan["revision"], "cost": cost}
        if preflight(info) is not True:
            raise ValueError("preflight refused")
        with _tx(self._db) as db:
            paused, state, budget = db.execute("SELECT paused,state,budget FROM meta").fetchone()
            if budget != self.plan["budget_remaining"]:
                raise ValueError("budget changed since plan approval")
            if paused:
                raise ValueError("paused")
            if state != "open":
                raise ValueError(f"run {state}")
            rows = db.execute("SELECT status,receipt,decision,cost FROM steps ORDER BY seq").fetchall()
            if any(r[0] != "charged" for r in rows):
                raise ValueError("blocked: unresolved reservation")
            if len(rows) != idx:
                raise ValueError("out of order or duplicate reservation")
            if prior_receipt != (rows[-1][1] if rows else None):
                raise ValueError("wrong or altered prior receipt")
            if idx == 1 and rows[0][2] != "approve":
                raise ValueError("plan review not approved")
            if sum(r[3] for r in rows) + cost > budget:
                raise ValueError("budget ceiling exceeded")
            res = team.digest({"plan_id": plan_id, "step": step, "actor": actor, "cost": cost,
                               "seq": idx, "prior": prior_receipt, "nonce": secrets.token_hex(16)})
            db.execute("INSERT INTO steps(seq,step,actor,cost,status,reservation)"
                       " VALUES(?,?,?,?,'reserved',?)", (idx, step, actor, cost, res))
        return res

    def record(self, step, actor, plan_id, reservation, outcome, evidence_hash, decision=None):
        """The trusted host reports the result of a reserved step and gets back the step receipt.

        outcome is one of "ok", "failed" or "unknown". A review step with outcome "ok" needs the
        reviewer's decision, "approve" or "reject". "reject" or "failed" ends the run.
        An "unknown" step stays reserved and blocks progress. Recording it again with "ok" or
        "failed" is the explicit settlement, which charges the reserved cost.
        """
        self._expect(step, actor, plan_id)
        if outcome not in OUTCOMES:
            raise ValueError("invalid outcome")
        if type(evidence_hash) is not str or not team.HEX64.fullmatch(evidence_hash):
            raise ValueError("evidence hash must be 64 lowercase hex")
        if decision not in (("approve", "reject") if outcome == "ok" and step in REVIEWS else (None,)):
            raise ValueError("invalid decision for step")
        with _tx(self._db) as db:
            row = db.execute("SELECT status,reservation FROM steps WHERE step=?", (step,)).fetchone()
            if row is None or row[1] != reservation:
                raise ValueError("unknown or altered reservation receipt")
            if row[0] not in ("reserved", "unknown") or (outcome == row[0] == "unknown"):
                raise ValueError("step already recorded")
            if outcome == "unknown":
                db.execute("UPDATE steps SET status='unknown',unknown_evidence=? WHERE step=?",
                           (evidence_hash, step))
                return None
            receipt = team.digest({"reservation": reservation, "outcome": outcome,
                                   "decision": decision, "evidence": evidence_hash})
            db.execute("UPDATE steps SET status='charged',decision=?,evidence=?,receipt=? WHERE step=?",
                       (decision, evidence_hash, receipt, step))
            end = ("failed" if outcome == "failed" else "rejected" if decision == "reject"
                   else "done" if step == "final_review" else None)
            if end:
                db.execute("UPDATE meta SET state=?", (end,))
        return receipt

    def pending(self, step, reservation):
        """Check that this reservation is still awaiting its first result."""
        with _tx(self._db, "BEGIN") as db:
            row = db.execute("SELECT status,reservation FROM steps WHERE step=?", (step,)).fetchone()
            return row == ("reserved", reservation)

    def pause(self):
        """Persistently refuse new reservations. Recording in-flight steps is still allowed."""
        with _tx(self._db) as db:
            db.execute("UPDATE meta SET paused=1")

    def resume(self):
        with _tx(self._db) as db:
            db.execute("UPDATE meta SET paused=0")

    def status(self):
        with _tx(self._db, "BEGIN") as db:
            paused, state, budget = db.execute("SELECT paused,state,budget FROM meta").fetchone()
            rows = db.execute("SELECT step,status,cost,decision,evidence,receipt,unknown_evidence "
                              "FROM steps ORDER BY seq").fetchall()
        return {"plan_id": self.plan_id, "state": state, "paused": bool(paused), "budget": budget,
                "committed": sum(r[2] for r in rows),
                "steps": [dict(zip(("step", "status", "cost", "decision",
                                    "evidence", "receipt", "unknown_evidence"), r)) for r in rows]}

    def close(self):
        self._db.close()
