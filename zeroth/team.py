"""Zeroth Team Builder, first slice. This module only proposes a plan. It is pure data, deterministic, and does no I/O.

Public API: plan(task, catalog, failures=()), revalidate(proposed, task, catalog, failures=()),
task_digest(task), digest(obj). All errors raise ValueError. Messages starting with "blocked:" mean the
input was valid but no plan may be proposed.
"""
import hashlib
import json
import re

MAX_STR, MAX_LIST, MAX_STAGES, MAX_CATALOG, MAX_FAILURES, MAX_INT = 512, 32, 32, 64, 256, 10**9
HEX40, HEX64 = re.compile(r"[0-9a-f]{40}"), re.compile(r"[0-9a-f]{64}")
ROLES = {"reviewer": "read", "implementer": "write"}  # role -> mandatory access level
TASK_KEYS = {"project", "id", "revision", "goal", "stages", "allowed_caps", "budget_remaining",
             "attempt_cap", "escalation_threshold", "base_tier"}
STAGE_KEYS = {"id", "dod", "caps"}
ENTRY_KEYS = {"id", "actor", "role", "model", "tier", "cost", "caps", "access"}
FAIL_KEYS = {"attempt_id", "task_digest", "stage_id", "error_class", "artifact_hash", "tier"}


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(x):
    return hashlib.sha256(_canon(x).encode()).hexdigest()


def _obj(v, keys, what):
    if type(v) is not dict or set(v) != keys:
        raise ValueError(f"{what}: must be object with exactly fields {sorted(keys)}")
    return v


def _str(v, what, pat=None):
    if type(v) is not str or not v.strip() or v != v.strip() or len(v) > MAX_STR or (pat and not pat.fullmatch(v)):
        raise ValueError(f"{what}: invalid string")
    return v


def _int(v, what, lo=0):
    if type(v) is not int or not lo <= v <= MAX_INT:  # type() check rejects bool
        raise ValueError(f"{what}: invalid integer")
    return v


def _list(v, what, n=MAX_LIST, empty=False):
    if type(v) is tuple:
        v = list(v)
    if type(v) is not list or len(v) > n or (not empty and not v):
        raise ValueError(f"{what}: invalid or oversized list")
    return v


def _strs(v, what, empty=False):
    out = [_str(s, what) for s in _list(v, what, empty=empty)]
    if len(set(out)) != len(out):
        raise ValueError(f"{what}: duplicates")
    return out


def _task(t):
    _obj(t, TASK_KEYS, "task")
    allowed = set(_strs(t["allowed_caps"], "allowed_caps"))
    stages, seen = [], set()
    for s in _list(t["stages"], "stages", MAX_STAGES):
        _obj(s, STAGE_KEYS, "stage")
        sid = _str(s["id"], "stage.id")
        if sid in seen:
            raise ValueError(f"duplicate stage id {sid}")
        seen.add(sid)
        caps = _strs(s["caps"], "stage.caps")
        if not set(caps) <= allowed:
            raise ValueError(f"stage {sid}: capability not allowed")
        stages.append({"id": sid, "dod": _strs(s["dod"], "stage.dod"), "caps": sorted(caps)})
    if allowed - set().union(*(s["caps"] for s in stages)):
        raise ValueError("excess grant: allowed_caps not required by any stage")
    cap = _int(t["attempt_cap"], "attempt_cap", 1)
    thr = _int(t["escalation_threshold"], "escalation_threshold", 1)
    if thr > cap:
        raise ValueError("impossible: escalation_threshold exceeds attempt_cap")
    return {"project": _str(t["project"], "project"), "id": _str(t["id"], "id"),
            "revision": _str(t["revision"], "revision", HEX40), "goal": _str(t["goal"], "goal"),
            "stages": stages, "allowed_caps": sorted(allowed), "attempt_cap": cap,
            "budget_remaining": _int(t["budget_remaining"], "budget_remaining"),
            "escalation_threshold": thr, "base_tier": _int(t["base_tier"], "base_tier")}


def task_digest(task):
    """Bind the assignment, leaving live capacity to the plan and external ledger."""
    stable = _task(task)
    del stable["budget_remaining"]
    return digest(stable)


def _catalog(c, allowed):
    out, ids = [], set()
    for e in _list(c, "catalog", MAX_CATALOG):
        _obj(e, ENTRY_KEYS, "catalog entry")
        eid = _str(e["id"], "entry.id")
        if eid in ids:
            raise ValueError(f"duplicate catalog id {eid}")
        ids.add(eid)
        if type(e["role"]) is not str or e["role"] not in ROLES:
            raise ValueError(f"{eid}: unknown role")
        if e["access"] != ROLES[e["role"]]:
            raise ValueError(f"{eid}: {e['role']} access must be {ROLES[e['role']]}")
        caps = _strs(e["caps"], "entry.caps", empty=True)
        if e["role"] == "reviewer" and caps:
            raise ValueError("reviewers cannot receive implementation capabilities")
        if not set(caps) <= allowed:
            raise ValueError(f"{eid}: excess capability grant")
        out.append({"id": eid, "actor": _str(e["actor"], "actor"), "role": e["role"],
                    "model": _str(e["model"], "model"), "tier": _int(e["tier"], "tier"),
                    "cost": _int(e["cost"], "cost"), "caps": sorted(caps), "access": e["access"]})
    return sorted(out, key=lambda x: x["id"])


def _failures(fs, tdig, stage_ids):
    by_id = {}
    for f in _list(fs, "failures", MAX_FAILURES, empty=True):
        _obj(f, FAIL_KEYS, "failure")
        n = {"attempt_id": _str(f["attempt_id"], "attempt_id"),
             "task_digest": _str(f["task_digest"], "task_digest", HEX64),
             "stage_id": _str(f["stage_id"], "stage_id"),
             "error_class": _str(f["error_class"], "error_class"),
             "artifact_hash": _str(f["artifact_hash"], "artifact_hash", HEX64),
             "tier": _int(f["tier"], "tier")}
        if n["task_digest"] != tdig:
            raise ValueError(f"stale failure receipt {n['attempt_id']}")
        if n["stage_id"] not in stage_ids:
            raise ValueError(f"failure {n['attempt_id']}: unknown stage")
        if by_id.setdefault(n["attempt_id"], n) != n:
            raise ValueError(f"conflicting attempt id {n['attempt_id']}")
    return sorted(by_id.values(), key=lambda x: x["attempt_id"])


def plan(task, catalog, failures=()):
    t = _task(task)
    tdig = task_digest(t)
    cat = _catalog(catalog, set(t["allowed_caps"]))
    fails = _failures(failures, tdig, {s["id"] for s in t["stages"]})
    if len(fails) >= t["attempt_cap"]:
        raise ValueError("blocked: attempt cap exhausted")
    cur = max([t["base_tier"]] + [f["tier"] for f in fails])
    fps = {(f["stage_id"], f["error_class"], f["artifact_hash"]) for f in fails if f["tier"] == cur}
    needed = set().union(*(s["caps"] for s in t["stages"]))
    impls = [e for e in cat if e["role"] == "implementer" and needed <= set(e["caps"])]
    # A claimed failure on a stronger tier cannot itself authorize the upgrade.
    tiers = sorted({e["tier"] for e in impls if e["tier"] >= t["base_tier"]})
    if not tiers or tiers[0] != t["base_tier"] or any(f["tier"] not in tiers for f in fails):
        raise ValueError("blocked: invalid or unavailable failure tier")
    for tier in tiers:
        if tier >= cur:
            break
        prior = {(f["stage_id"], f["error_class"], f["artifact_hash"])
                 for f in fails if f["tier"] == tier}
        if len(prior) < t["escalation_threshold"]:
            raise ValueError("blocked: missing escalation evidence")
    need = cur
    if len(fps) >= t["escalation_threshold"]:
        higher = sorted({e["tier"] for e in impls if e["tier"] > cur})
        if not higher:
            raise ValueError("blocked: no eligible higher tier; human escalation required")
        need = higher[0]
    revs = [e for e in cat if e["role"] == "reviewer"]
    n, best = len(t["stages"]), None
    for i in (e for e in impls if e["tier"] == need):
        for p in revs:
            if p["actor"] == i["actor"]:
                continue
            for f in revs:
                if f["actor"] in (i["actor"], p["actor"]):
                    continue
                key = (p["cost"] + i["cost"] * n + f["cost"], p["id"], i["id"], f["id"])
                if key[0] <= t["budget_remaining"] and (best is None or key < best[0]):
                    best = (key, p, i, f)
    if best is None:
        raise ValueError("blocked: no feasible three-actor team within tier and budget")
    key, p, i, f = best
    body = {"version": 1, "task_digest": tdig, "catalog_digest": digest(cat),
            "failures_digest": digest(fails), "project": t["project"], "task_id": t["id"],
            "revision": t["revision"], "goal": t["goal"], "stages": t["stages"],
            "allocation": {"plan_review": p, "final_review": f,
                           "implement": {**i, "stages": [s["id"] for s in t["stages"]]}},
            "required_tier": need, "escalated": need != cur, "total_cost": key[0],
            "budget_remaining": t["budget_remaining"], "attempts_used": len(fails),
            "unique_failures_at_tier": len(fps)}
    return {**body, "plan_id": digest(body)}


def revalidate(proposed, task, catalog, failures=()):
    fresh = plan(task, catalog, failures)
    try:
        same = type(proposed) is dict and _canon(proposed) == _canon(fresh)
    except (TypeError, ValueError):
        same = False
    if not same:
        raise ValueError("plan edited or stale against trusted inputs")
    return fresh
