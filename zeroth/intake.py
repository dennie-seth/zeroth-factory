"""Planning-only idea intake and prospective alpha acceptance contract.

Pure functions with no I/O, stores, network or commands. A draft is a plan only.
It is not authority, a build, an actual game, a phase transition, an approval or a preview.
"""
from __future__ import annotations

import hashlib, hmac, json, math, re
from dataclasses import dataclass


class IntakeError(ValueError):
    """The brief, the recheck or the handoff was rejected."""


_ID = re.compile(r"[a-z0-9][a-z0-9._:-]{0,63}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_REV = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_MAX_T = 2**53
FIELDS = frozenset({"project_id", "source_revision", "charter_digest", "mechanic", "experience",
                    "action", "consequence", "controls", "author", "plan_reviewer",
                    "final_reviewer", "lead", "capacity", "expires_at", "interventions"})
_CONSEQ = frozenset({"metric", "unit", "before", "after"})
_CAP = frozenset({"max_sessions", "max_hours"})
_ACK = frozenset({"kind", "project_id", "actor", "draft_digest", "handoff_id", "at"})
_CONTRACT = json.dumps({
    "planning_only": True, "grants": [], "status": "prospective_alpha_acceptance_unverified",
    "excluded": ["authority", "build", "actual_game", "phase_transition", "approval", "preview"],
    "required_evidence": ["independent_plan_review", "independent_final_review", "healthy_run",
                          "seeded_fault_and_recovery", "project_isolation",
                          "before_after_measurement", "control_comparison"],
    "human_testing": "unknown",
    "owner_only_decisions": ["charter", "core_concept", "quality_floor", "spending_ceilings",
                             "grants", "publication", "authority_expansion"],
    "missing_evidence": "holds_milestone"})


def _fail(msg: str):
    raise IntakeError(msg)


def _keys(obj, want, where):
    if type(obj) is not dict or set(obj) != want:
        _fail(f"{where}: object with exactly {sorted(want)} required")


def _text(v, where, limit=500):
    if type(v) is not str or not v or v != v.strip() or len(v) > limit or not v.isprintable():
        _fail(f"{where}: non-empty trimmed printable text required")


def _match(rx, v, where):
    if type(v) is not str or not rx.fullmatch(v):
        _fail(f"{where}: invalid format")


def _int(v, where, lo, hi):
    if type(v) is not int or not lo <= v <= hi:
        _fail(f"{where}: integer in [{lo}, {hi}] required")


def _num(v, where):
    if not ((type(v) is float and math.isfinite(v)) or (type(v) is int and abs(v) <= 10**15)):
        _fail(f"{where}: finite non-boolean number required")


def _texts(v, where, min_n):
    if type(v) is not list or not min_n <= len(v) <= 20:
        _fail(f"{where}: list of {min_n}..20 entries required")
    for i, s in enumerate(v):
        _text(s, f"{where}[{i}]")
    if len(set(v)) != len(v):
        _fail(f"{where}: duplicate entries")


def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            _fail(f"duplicate field {k!r}")
        out[k] = v
    return out


def _const(name):
    _fail(f"non-finite number {name}")


def _parse(text, limit=20000):
    if type(text) is not str or len(text) > limit:
        _fail("brief must be JSON text of bounded length")
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_const)
    except IntakeError:
        raise
    except (ValueError, RecursionError) as e:
        _fail(f"malformed JSON ({type(e).__name__})")


def _validate(b):
    _keys(b, FIELDS, "brief")
    for k in ("project_id", "author", "plan_reviewer", "final_reviewer", "lead"):
        _match(_ID, b[k], k)
    _match(_REV, b["source_revision"], "source_revision")
    _match(_HEX64, b["charter_digest"], "charter_digest")
    for k in ("mechanic", "experience", "action"):
        _text(b[k], k)
    c = b["consequence"]
    _keys(c, _CONSEQ, "consequence")
    _text(c["metric"], "consequence.metric")
    _text(c["unit"], "consequence.unit", 40)
    _num(c["before"], "consequence.before")
    _num(c["after"], "consequence.after")
    if c["before"] == c["after"]:
        _fail("consequence: before and after must differ")
    _texts(b["controls"], "controls", 1)
    _texts(b["interventions"], "interventions", 0)
    if len({b["author"], b["plan_reviewer"], b["final_reviewer"]}) != 3:
        _fail("author, plan_reviewer and final_reviewer must be distinct")
    if b["lead"].startswith("worker"):
        _fail("lead must be a persistent identity, not a temporary worker")
    _keys(b["capacity"], _CAP, "capacity")
    _int(b["capacity"]["max_sessions"], "capacity.max_sessions", 1, 1000)
    _int(b["capacity"]["max_hours"], "capacity.max_hours", 1, 1000)
    _int(b["expires_at"], "expires_at", 1, _MAX_T)


def _canon(b):
    return json.dumps(b, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _sha(s):
    payload = _canon({"version": 1, "brief": s, "contract": contract()})
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Draft:
    project_id: str
    digest: str
    canonical: str


def contract() -> dict:
    """Return a fresh copy of the planning-only prospective alpha acceptance contract."""
    return json.loads(_CONTRACT)


def draft(brief: str) -> Draft:
    """Validate strict JSON brief text and bind it to a canonical SHA-256 digest."""
    b = _parse(brief)
    _validate(b)
    canon = _canon(b)
    return Draft(b["project_id"], _sha(canon), canon)


def revalidate(d, *, trusted_digest, project_id, charter_digest, source_revision, now, paused):
    """Recheck a draft against trusted external state before any use."""
    if type(d) is not Draft:
        _fail("draft required")
    _match(_HEX64, trusted_digest, "trusted_digest")
    if paused is not False:
        _fail("paused or unknown pause state")
    _int(now, "now", 0, _MAX_T)
    b = _parse(d.canonical, 240000)
    _validate(b)
    canon = _canon(b)
    if d.project_id != b["project_id"]:
        _fail("draft project mismatch")
    if canon != d.canonical or d.digest != trusted_digest or not hmac.compare_digest(_sha(canon), trusted_digest):
        _fail("digest mismatch")
    if (b["project_id"], b["charter_digest"], b["source_revision"]) != (project_id, charter_digest, source_revision):
        _fail("foreign project or stale charter/revision")
    if now >= b["expires_at"]:
        _fail("expired")
    return {"brief": b, "digest": trusted_digest, "contract": contract()}


def check_lead_handoff(ack, *, project_id, lead, draft_digest, handoff_id, sent_at, now, deadline) -> bool:
    """Accept only a lead acknowledgment. A worker receipt never counts."""
    _match(_ID, project_id, "project_id")
    _match(_ID, lead, "lead")
    _match(_HEX64, draft_digest, "draft_digest")
    _int(deadline, "deadline", 0, _MAX_T)
    _match(_ID, handoff_id, "handoff_id")
    _int(sent_at, "sent_at", 0, _MAX_T)
    _int(now, "now", 0, _MAX_T)
    if lead.startswith("worker"):
        _fail("expected lead must be persistent")
    _keys(ack, _ACK, "ack")
    if ack["kind"] != "lead_ack":
        _fail("not a lead acknowledgment (worker receipts do not count)")
    _int(ack["at"], "ack.at", 0, _MAX_T)
    if ack["project_id"] != project_id or ack["actor"] != lead or ack["draft_digest"] != draft_digest:
        _fail("acknowledgment does not match project, lead or draft")
    if ack["handoff_id"] != handoff_id or not sent_at <= ack["at"] <= now:
        _fail("stale or future acknowledgment")
    if ack["at"] > deadline:
        _fail("acknowledgment after deadline")
    return True
