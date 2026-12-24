"""Zeroth supervised execution: advance one Gate step through explicit trusted host callbacks.

advance(gate, folder, task, catalog, failures, preflight, review_plan, implement, review_final)
runs at most one step of an existing gate.Gate and returns an inspectable state dict. It makes no
network, shell or dynamic-code calls. folder is the fixed trusted evidence directory for one run.
Every file is created exclusively and never overwritten: NN.reservation.json, NN.started.json and
NN.json (canonical evidence; its sha256 is the evidence hash recorded in the gate ledger).
"""
import copy
import hashlib
import json
import os
from pathlib import Path

from zeroth import team

REVIEWS = ("plan_review", "final_review")


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


def _hex(v):
    return type(v) is str and team.HEX64.fullmatch(v) is not None


def _write(path, obj):
    """Create the file exclusively. Raises FileExistsError instead of overwriting."""
    data = _canon(obj)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return hashlib.sha256(data).hexdigest()


def _read(path):
    if path.is_symlink():
        raise ValueError("linked evidence")
    data = path.read_bytes()
    obj = json.loads(data)
    if type(obj) is not dict or _canon(obj) != data:
        raise ValueError(f"evidence drift: {path.name} is not canonical")
    return obj, hashlib.sha256(data).hexdigest()


def _state(gate, result, step=None, reason=None):
    return {"result": result, "step": step, "reason": reason, "gate": gate.status()}


def _verify(gate, folder, rows):
    """Re-read evidence for every charged step and check it against the ledger's hash chain."""
    recs, prior = [], None
    for seq, row in enumerate(rows):
        if row["status"] != "charged":
            break
        rec, h = _read(folder / f"{seq:02d}.json")
        want = {"plan_id": gate.plan_id, "seq": seq, "step": row["step"], "prior": prior,
                "decision": row["decision"]}
        if h != row["evidence"] or any(rec.get(k) != v for k, v in want.items()):
            raise ValueError(f"evidence drift at {row['step']}")
        if row.get("unknown_evidence") is not None or rec.get("outcome") == "unknown":
            raise ValueError(f"unknown outcome at {row['step']}; host settlement is not supervisor evidence")
        recs.append({**rec, "evidence": h})
        prior = row["receipt"]
    return recs


def _view(gate, step, res, prior, recs):
    body = {"plan_id": gate.plan_id, "step": step, "reservation": res, "prior": prior}
    if step == "plan_review":
        body["plan"] = gate.plan
    elif step == "final_review":
        body["records"] = [{k: r[k] for k in ("step", "expected", "actual", "evidence")}
                           for r in recs]
    else:
        body["stage"] = next(s for s in gate.plan["stages"] if "implement:" + s["id"] == step)
    body = copy.deepcopy(body)
    return {**body, "digest": team.digest(body)}


def _judge(step, view, out):
    """Return (outcome, decision, actual). "unknown" means evidence is missing, malformed or unbound."""
    if isinstance(out, BaseException):
        return "unknown", None, {"error": "callback raised " + type(out).__name__}
    if step in REVIEWS:
        if (type(out) is not dict or set(out) != {"approve", "checked"}
                or type(out["approve"]) is not bool or not _hex(out["checked"])):
            return "unknown", None, {"error": "malformed review"}
        if out["checked"] != view["digest"]:
            return "unknown", None, {"error": "stale or unbound approval"}
        return ("ok", "approve" if out["approve"] else "reject",
                {"approve": out["approve"], "checked": out["checked"]})
    if (type(out) is not dict or set(out) != {"artifact", "met"} or not _hex(out["artifact"])
            or type(out["met"]) not in (list, tuple)):
        return "unknown", None, {"error": "malformed implementation evidence"}
    met, dod = list(out["met"]), view["stage"]["dod"]
    if any(type(m) is not str for m in met) or len(set(met)) != len(met) or not set(met) <= set(dod):
        return "unknown", None, {"error": "unrecognized DoD labels"}
    actual = {"artifact": out["artifact"], "met": sorted(met)}
    return ("ok" if set(met) == set(dod) else "failed"), None, actual


def _settle(gate, path, base, rec):
    """Only the supervisor that invoked the callback may record its outcome."""
    h = _write(path, rec)
    gate.record(base["step"], base["actor"], gate.plan_id, base["reservation"],
                rec["outcome"], h, rec["decision"])
    out = rec["outcome"]
    result = ("rejected" if rec["decision"] == "reject" else "ok") if out == "ok" else out
    actual = rec.get("actual")
    return _state(gate, result, base["step"], actual.get("error") if type(actual) is dict else None)


def advance(gate, folder, task, catalog, failures, preflight, review_plan, implement, review_final):
    """Run at most one step. result is one of: ok, rejected, failed, unknown, held, blocked, done."""
    if not all(map(callable, (preflight, review_plan, implement, review_final))):
        raise ValueError("callbacks must be callable")
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("evidence folder must be an existing real directory")
    task, catalog, failures = copy.deepcopy((task, catalog, failures))
    team.revalidate(gate.plan, task, catalog, failures)
    st = gate.status()
    rows = st["steps"]
    try:
        recs = _verify(gate, folder, rows)
    except (ValueError, OSError) as e:
        return _state(gate, "blocked", reason=str(e))
    if st["state"] != "open":
        if st["state"] == "done" and len(recs) != len(gate.steps):
            return _state(gate, "blocked", reason="incomplete closed run")
        return _state(gate, st["state"], reason="run closed")
    idx = len(recs)
    if idx >= len(gate.steps):
        return _state(gate, "blocked", reason="no step left")
    step, actor, cost = gate.steps[idx]
    prior = rows[idx - 1]["receipt"] if idx else None
    name = lambda kind: folder / f"{idx:02d}{kind}.json"  # noqa: E731
    if idx < len(rows):  # an unsettled reservation already exists
        if rows[idx]["status"] == "unknown":
            return _state(gate, "blocked", step, "unresolved unknown outcome; host must settle")
        try:
            pend, _ = _read(name(".reservation"))
            res = pend.get("reservation")
            if pend != {"step": step, "reservation": res} or not _hex(res) or not gate.pending(step, res):
                raise ValueError("reservation file mismatch")
        except (ValueError, OSError) as e:
            return _state(gate, "blocked", step, f"foreign or unverifiable reservation: {e}")
    else:
        try:
            def available(info):
                try:
                    return preflight(info) is True
                except Exception:
                    return False
            res = gate.reserve(step, actor, gate.plan_id, prior, task, catalog, failures, available)
        except ValueError as e:
            return _state(gate, "blocked", step, str(e))
        _write(name(".reservation"), {"step": step, "reservation": res})
    base = {"v": 1, "plan_id": gate.plan_id, "seq": idx, "step": step, "actor": actor,
            "reservation": res, "prior": prior}
    if name(".started").exists():
        try:
            if _read(name(".started"))[0] != base:
                raise ValueError("started marker mismatch")
            # A second wake cannot tell a crash from a slow in-flight call.
            # Never overwrite its output or approve uncommitted evidence.
            return _state(gate, "blocked", step, "started; reconcile independently")
        except (ValueError, OSError) as e:
            return _state(gate, "blocked", step, str(e))
    if name("").exists():
        return _state(gate, "blocked", step, "unexpected evidence before start")
    info = {"step": step, "actor": actor, "plan_id": gate.plan_id,
            "revision": gate.plan["revision"], "cost": cost}
    try:
        live = not gate.status()["paused"] and preflight(info) is True
    except Exception:
        live = False
    if not live or gate.status()["paused"] or not gate.pending(step, res):
        return _state(gate, "held", step, "paused or unavailable after reservation; reservation kept")
    team.revalidate(gate.plan, task, catalog, failures)
    try:
        _write(name(".started"), base)
    except FileExistsError:
        return _state(gate, "blocked", step, "duplicate: step already started elsewhere")
    view = _view(gate, step, res, prior, recs)
    cb = {"plan_review": review_plan, "final_review": review_final}.get(step, implement)
    try:
        out = cb(copy.deepcopy(view))
    except Exception as e:
        out = e
    outcome, decision, actual = _judge(step, view, out)
    rec = {**base, "view": view["digest"], "expected": view["stage"]["dod"] if "stage" in view else [],
           "actual": actual, "outcome": outcome, "decision": decision}
    return _settle(gate, name(""), base, rec)
