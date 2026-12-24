"""Stage-zero preflight for paired trials. Pure validation only; nothing is executed."""
from __future__ import annotations

import hashlib
import json
import re

PIN_KEYS = ("protocol", "public_contracts", "sealed_cases", "settings", "selector", "runner", "authority_source")
OBLIGATIONS = ("rehearsal", "repair_review", "unknown_withholds", "unique_verdict", "full_pins", "cited_schedule")
RECORD_KEYS = ("plan_digest", "pins", "approval", "schedule", "budget", "policies", "rehearsal", "controls")
TRUSTED_KEYS = ("record_digest", "now", "cutoff", "schedule_source", "paused", "budget_cap_calls", "max_approval_age",
                "plan_digest", "pins", "reviewers", "retired_plans", "attestations", "workers_assigned")
APPROVAL_KEYS = ("decision", "planner", "reviewer", "plan_digest", "pins_digest", "approved_at")
REHEARSAL = (("A", "fail"), ("B", "pass"), ("A", "fail"))
_HEX = re.compile(r"[0-9a-f]{64}")


class PreflightError(ValueError):
    """Raised by assert_ready when any check fails."""


def canonical_digest(obj) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def approval_digest(approval: dict) -> str:
    return canonical_digest({k: approval[k] for k in APPROVAL_KEYS})


def _int(v, lo=0) -> bool:
    return type(v) is int and v >= lo  # rejects bool


def _hex(v) -> bool:
    return isinstance(v, str) and _HEX.fullmatch(v) is not None


def _name(v) -> bool:
    return isinstance(v, str) and v != "" and v == v.strip()


def _shape(errs, name, v, keys) -> bool:
    if isinstance(v, dict) and set(v) == set(keys):
        return True
    errs.append(f"{name}: expected exact fields {sorted(keys)}")
    return False


def preflight(record, trusted) -> list[str]:
    """Return every failure; an empty list means stage zero may proceed."""
    e: list[str] = []
    if not (_shape(e, "trusted", trusted, TRUSTED_KEYS) and _shape(e, "record", record, RECORD_KEYS)):
        return e
    t, r = trusted, record
    try:
        if not _hex(t["record_digest"]) or canonical_digest(r) != t["record_digest"]:
            e.append("record differs from independently verified host evidence")
    except (TypeError, ValueError, RecursionError, OverflowError):
        return ["record is not canonical JSON data"]
    now = t["now"]
    if not (_int(now) and _int(t["cutoff"]) and _int(t["budget_cap_calls"]) and _int(t["max_approval_age"], 1)):
        return ["trusted: time, cutoff, cap and approval age must be integers"]
    if t["paused"] is not False:
        e.append("host is paused or pause state unknown")
    if not _int(t["workers_assigned"]) or t["workers_assigned"] != 0:
        e.append("workers already assigned or count unknown")
    if now >= t["cutoff"]:
        e.append("schedule cutoff has passed")
    att = t["attestations"]
    if not isinstance(att, dict) or set(att) != set(OBLIGATIONS) or any(v is not True for v in att.values()):
        e.append("host attestations missing for an obligation")
    if _shape(e, "policies", r["policies"], OBLIGATIONS) and any(v is not True for v in r["policies"].values()):
        e.append("policies: every obligation must be required (True)")

    tp = t["pins"]
    pins_ok = isinstance(tp, dict) and set(tp) == set(PIN_KEYS) and all(_hex(v) for v in tp.values())
    if not pins_ok:
        e.append("trusted pins incomplete")
    elif _shape(e, "pins", r["pins"], PIN_KEYS) and r["pins"] != tp:
        e.append("pins differ from trusted: " + ", ".join(k for k in PIN_KEYS if r["pins"][k] != tp[k]))
    pd = r["plan_digest"]
    if not _hex(pd) or pd != t["plan_digest"]:
        e.append("plan digest not pinned by host")
    if not isinstance(t["retired_plans"], list) or not all(map(_hex, t["retired_plans"])) or pd in t["retired_plans"]:
        e.append("plan digest is retired; prior trials stay closed")

    a = r["approval"]
    if _shape(e, "approval", a, APPROVAL_KEYS + ("digest",)):
        if a["decision"] != "approve":
            e.append("explicit approval required")
        p, v = a["planner"], a["reviewer"]
        if not (_name(p) and _name(v)):
            e.append("approval: distinct planner and reviewer required")
        elif p.casefold() == v.casefold():
            e.append("approval: self-approval")
        if not isinstance(t["reviewers"], list) or not all(map(_name, t["reviewers"])) or v not in t["reviewers"]:
            e.append("approval: reviewer is not an independent trusted reviewer")
        if a["plan_digest"] != pd:
            e.append("approval does not cover this plan")
        if not pins_ok or a["pins_digest"] != canonical_digest(tp):
            e.append("approval does not cover trusted pins")
        at = a["approved_at"]
        if not _int(at) or at > now or now - at > t["max_approval_age"]:
            e.append("approval: stale, future or non-integer timestamp")
        try:
            good = a["digest"] == approval_digest(a)
        except (TypeError, ValueError, RecursionError, OverflowError):
            good = False
        if not good:
            e.append("approval digest mismatch")

    s = r["schedule"]
    if _shape(e, "schedule", s, ("source", "cutoff")) and not (
            _name(t["schedule_source"]) and s["source"] == t["schedule_source"]
            and _int(s["cutoff"]) and s["cutoff"] == t["cutoff"]):
        e.append("schedule: must cite host plan source and its binding cutoff")

    b = r["budget"]
    if _shape(e, "budget", b, ("limit_calls", "setup_calls", "worst_case_remaining_calls")):
        if not all(_int(b[k], 1) for k in b):
            e.append("budget: integer call counts required")
        elif b["limit_calls"] > t["budget_cap_calls"] or \
                b["setup_calls"] + b["worst_case_remaining_calls"] > b["limit_calls"]:
            e.append("budget exceeds limit or host cap")

    rh = r["rehearsal"]
    if _shape(e, "rehearsal", rh, ("fixtures", "phases", "setup_calls", "regressions_passed", "regressions_failed")):
        ph = rh["phases"]
        got = None
        if isinstance(ph, list) and all(isinstance(x, dict) and set(x) == {"arm", "outcome", "fixtures"} for x in ph):
            got = [(x["arm"], x["outcome"], x["fixtures"]) for x in ph]
        if not _hex(rh["fixtures"]) or got != [(arm, out, rh["fixtures"]) for arm, out in REHEARSAL]:
            e.append("rehearsal must record A fails, B passes, A fails on the same fixtures")
        if not (_int(rh["regressions_passed"], 1) and _int(rh["regressions_failed"]) and rh["regressions_failed"] == 0):
            e.append("regressions not green")
        bs = b.get("setup_calls") if isinstance(b, dict) else None
        if not (_int(rh["setup_calls"]) and _int(bs) and rh["setup_calls"] <= bs):
            e.append("rehearsal setup calls unrecorded or exceed budgeted setup")

    c = r["controls"]
    if _shape(e, "controls", c, ("1", "2")):
        for class_id in ("1", "2"):
            x = c[class_id]
            if not (isinstance(x, dict) and set(x) == {"primary", "secondary", "completed_at"}
                    and x["primary"] == "pass" and x["secondary"] == "fail"
                    and _int(x["completed_at"]) and x["completed_at"] <= now):
                e.append(f"negative control {class_id} must pass primary and fail secondary before workers")
    return e


def assert_ready(record, trusted) -> None:
    errs = preflight(record, trusted)
    if errs:
        raise PreflightError("; ".join(errs))
