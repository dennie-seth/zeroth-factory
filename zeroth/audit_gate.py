"""Zeroth audit gate: an independent, read-only observer of one supervised gate run.

inspect_run(path, folder, expected_plan_id, due, now) returns a small dict that can be serialized as JSON.

- path is a gate.Gate SQLite ledger. folder is the supervise.advance evidence directory.
- The ledger is never opened through gate.Gate. It is opened with SQLite mode=ro and query_only,
  and it is read inside one transaction, so the audit sees a consistent snapshot of the ledger.
- That snapshot covers only the SQLite ledger. Evidence files are read afterwards, outside the
  transaction. They are transient observations that a concurrent writer may change between reads,
  so recheck before acting on a result.
- Evidence files are only read, never written.
- Missing paths, symlinks, a non-file ledger or a non-directory evidence path give a fixed "missing" code.
  If a top-level probe raises OSError (for example PermissionError), the path counts as inaccessible.
  The result is a fault with a fixed code and the usual deadline value. No OS error details are included.
- expected_plan_id is the trusted external plan digest. due and now are integers from a trusted host clock.

status is one of: delivered, in_progress, held, paused, stalled, unknown, failed, rejected, fault.
"delivered" requires a fully verified chain of reservation, then started marker, then evidence,
then receipt, plus a consistent terminal state.

deadline is one of:
- met: delivered, and observed at now <= due.
- pending: not delivered yet, and now <= due.
- overdue: not delivered, and now > due.
- unverifiable: delivered, but first observed after due. The ledger has no trusted timestamps.

Use a trusted local rollback-journal store and a protected evidence directory.
A stalled call may still be running. Recheck transient faults during writes.
Unknown outcomes settled outside supervise need separate reconciliation.
The observer verifies recorded claims, not identity, nonce provenance or artifact bytes.

issues holds at most MAX_ISSUES short fixed codes. The result never includes file or ledger contents.
"""
import hashlib
import json
import os
import sqlite3
from pathlib import Path

from zeroth import gate, team

MAX_FILE = 1 << 20
MAX_ISSUES = 8
STATES = (None, "open", "done", "failed", "rejected")
KEYS = {"v", "plan_id", "seq", "step", "actor", "reservation", "prior",
        "view", "expected", "actual", "outcome", "decision"}
ERRORS = (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
          RecursionError)


def _hex(v):
    return type(v) is str and team.HEX64.fullmatch(v) is not None


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


def _load(path):
    """Return (object, sha256) for a canonical JSON object file. Otherwise return "missing" or "unreadable"."""
    if not os.path.lexists(path):
        return "missing"
    try:
        if path.is_symlink() or not path.is_file():
            return "unreadable"
        with open(path, "rb") as f:
            data = f.read(MAX_FILE + 1)
        obj = json.loads(data)
        if len(data) > MAX_FILE or type(obj) is not dict or _canon(obj) != data:
            return "unreadable"
    except (OSError, ValueError, RecursionError):
        return "unreadable"
    return obj, hashlib.sha256(data).hexdigest()


def _snapshot(path):
    """Read meta and steps in one read transaction on a read-only connection."""
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5,
                         isolation_level=None)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        meta = db.execute("SELECT plan,budget,paused,state FROM meta").fetchall()
        rows = db.execute("SELECT seq,step,actor,cost,status,reservation,decision,evidence,"
                          "receipt,unknown_evidence FROM steps ORDER BY seq").fetchall()
        db.execute("COMMIT")
    finally:
        db.close()
    return meta, rows


def _judged(step, rec, dod):
    """Re-derive (outcome, decision) from the recorded actual result, as supervise judges it."""
    a = rec["actual"]
    if type(a) is not dict:
        return None
    if set(a) == {"error"}:
        return "unknown", None
    if step in gate.REVIEWS:
        if set(a) != {"approve", "checked"} or type(a["approve"]) is not bool \
                or a["checked"] != rec["view"]:
            return None
        return "ok", "approve" if a["approve"] else "reject"
    met = a.get("met")
    if set(a) != {"artifact", "met"} or not _hex(a["artifact"]) or type(met) is not list \
            or any(type(m) is not str for m in met) or met != sorted(set(met)) \
            or not set(met) <= set(dod):
        return None
    return ("ok" if set(met) == set(dod) else "failed"), None


def _audit(path, folder, want, out):
    """Verify the ledger and the evidence chain. Fill in out and return (issues, current condition)."""
    meta, rows = _snapshot(path)
    (text, budget, paused, state), = meta
    plan = json.loads(text)
    if plan.get("plan_id") != want or \
            team.digest({k: v for k, v in plan.items() if k != "plan_id"}) != want:
        return ["plan digest mismatch"], None
    steps = gate._steps(plan)
    if paused not in (0, 1) or any(type(r[3]) is not int for r in rows):
        return ["invalid metadata or cost"], None
    out.update(state=state, paused=bool(paused), total=len(steps), committed=sum(r[3] for r in rows))
    ok_budget = budget == plan["budget_remaining"] and out["committed"] <= budget
    issues, recs, prior, cur = [] if ok_budget else ["budget drift"], [], None, None
    for i, (seq, step, actor, cost, status, res, dec, ev, rcpt, unk) in enumerate(rows):
        tag = f"{i:02d}"
        if i >= len(steps) or (seq, step, actor, cost) != (i, *steps[i]):
            return issues + [tag + " step order, actor or cost drift"], None
        if status not in ("reserved", "unknown", "charged") or not _hex(res) \
                or (status != "charged" and (i < len(rows) - 1 or (dec, ev, rcpt) != (None, None, None))) \
                or (status != "unknown" and unk is not None):
            return issues + [tag + " invalid ledger row"], None
        base = {"v": 1, "plan_id": want, "seq": i, "step": step, "actor": actor,
                "reservation": res, "prior": prior}
        r, s, e = (_load(folder / f"{tag}{k}.json") for k in (".reservation", ".started", ""))
        if type(r) is str or r[0] != {"step": step, "reservation": res}:
            return issues + [tag + " reservation " + (r if type(r) is str else "drift")], None
        if status == "reserved":
            if s == e == "missing":
                cur = "held"
            elif type(s) is tuple and _canon(s[0]) == _canon(base):
                cur = "stalled"
            else:
                issues.append(tag + " started or evidence drift")
            break
        if type(s) is str or _canon(s[0]) != _canon(base):
            return issues + [tag + " started " + (s if type(s) is str else "drift")], None
        if type(e) is str:
            return issues + [tag + " evidence " + e], None
        rec, h = e
        stage = next((x for x in plan["stages"] if "implement:" + x["id"] == step), None)
        body = {"plan_id": want, "step": step, "reservation": res, "prior": prior}
        if step == "plan_review":
            body["plan"] = plan
        elif step == "final_review":
            body["records"] = [{k: x[k] for k in ("step", "expected", "actual", "evidence")}
                               for x in recs]
        else:
            body["stage"] = stage
        verdict = (rec.get("outcome"), rec.get("decision"))
        if (set(rec) != KEYS or _canon({k: rec[k] for k in base}) != _canon(base)
                or h != (unk if status == "unknown" else ev) or rec["view"] != team.digest(body)
                or rec["expected"] != (stage["dod"] if stage else []) or rec["decision"] != dec
                or _judged(step, rec, rec["expected"]) != verdict
                or (verdict[0] == "unknown") != (status == "unknown")):
            return issues + [tag + " evidence drift"], None
        if status == "unknown":
            cur = "unknown"
            break
        if rcpt != team.digest({"reservation": res, "outcome": verdict[0], "decision": dec,
                                "evidence": h}):
            return issues + [tag + " receipt drift"], None
        if i < len(rows) - 1 and verdict not in (("ok", None), ("ok", "approve")):
            return issues + [tag + " row after terminal step"], None
        recs.append({**rec, "evidence": h})
        prior, out["verified"] = rcpt, i + 1
    n = len(rows)
    if any(os.path.lexists(folder / f"{n:02d}{k}.json") for k in (".reservation", ".started", "")):
        issues.append(f"{n:02d} evidence without ledger row")
    v = (recs[-1]["outcome"], recs[-1]["decision"]) if recs else None
    expect = ("open" if cur or not v else "failed" if v[0] == "failed"
              else "rejected" if v[1] == "reject" else "done" if len(recs) == len(steps) else "open")
    if state != expect:
        issues.append("terminal state drift")
    if expect == "open" and len(recs) < len(steps):
        out["step"] = steps[len(recs)][0]
    return issues, cur


def inspect_run(path, folder, expected_plan_id, due, now):
    """Audit one run without writing anything. Raises ValueError only for invalid trusted arguments."""
    if not _hex(expected_plan_id):
        raise ValueError("expected_plan_id must be 64 lowercase hex")
    if type(due) is not int or type(now) is not int:
        raise ValueError("due and now must be integers from a trusted clock")
    path, folder = Path(path), Path(folder)
    out = {"plan_id": expected_plan_id, "status": "fault", "state": None, "paused": None,
           "step": None, "verified": 0, "total": None, "committed": None, "deadline": None,
           "issues": []}
    try:
        if path.is_symlink() or not path.is_file():
            issues, cur = ["missing ledger"], None
        elif folder.is_symlink() or not folder.is_dir():
            issues, cur = ["missing evidence folder"], None
        else:
            issues, cur = None, None
    except OSError:
        issues, cur = ["inaccessible ledger or evidence folder"], None
    if issues is None:
        try:
            issues, cur = _audit(path, folder, expected_plan_id, out)
        except ERRORS:
            issues, cur = ["unverifiable ledger or evidence"], None
    if out["state"] not in STATES:
        out["state"] = "invalid"
    state = out["state"]
    status = ("fault" if issues else "delivered" if state == "done"
              else state if state in ("failed", "rejected")
              else "paused" if out["paused"] and cur in (None, "held") else cur or "in_progress")
    done = status == "delivered"
    out.update(status=status, issues=issues[:MAX_ISSUES],
               deadline=("met" if done else "pending") if now <= due
               else ("unverifiable" if done else "overdue"))
    return out
