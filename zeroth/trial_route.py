"""Experimental, isolated host selector for OPTIONAL specialist review.

No authority and no production integration. Pure, deterministic, stdlib only,
with no I/O. It never bypasses mandatory reviews or changes eligibility. It only
answers whether the optional specialist review must run.

select(arm, evidence, expected_ids) -> Decision(arm, require_specialist, reasons)
  arm "A": the default fixed full review. It always requires the specialist.
  arm "B": skips only when ALL of these hold exactly (identity True, no truthiness):
    expected_ids: externally pinned, nonempty, unique, non-empty str IDs
    evidence["checks"]: Mapping whose keys == expected_ids and every value `is True`
    evidence["review"]: {"complete": True, "verdicts": ("NO CONCERN",)}
    evidence["host"]:   {"authentic": True, "semantically_complete": True,
                         "unambiguous": True, "adverse_findings": 0 (int, not bool)}
  The host verifies authenticity and semantic completeness itself. This module only
  reads the host's attestation. Supply all standalone verdicts and mark the review
  incomplete unless the last nonblank line is the verdict. Any other arm, any malformed input or any error
  fails closed, so the specialist is required.
rehearse(evidence, expected_ids) -> Rehearsal running baseline A, then B, then rollback A.
"""
from collections.abc import Mapping
from dataclasses import dataclass

ARM_A, ARM_B, VERDICT = "A", "B", "NO CONCERN"
HOST_FLAGS = ("authentic", "semantically_complete", "unambiguous")


@dataclass(frozen=True)
class Decision:
    arm: str
    require_specialist: bool
    reasons: tuple


@dataclass(frozen=True)
class Rehearsal:
    baseline: Decision
    trial: Decision
    rollback: Decision
    rollback_identical: bool


def _pinned(expected_ids):
    if not isinstance(expected_ids, (tuple, list, set, frozenset)):
        return None
    ids = tuple(expected_ids)
    if not ids or not all(type(i) is str and i.strip() for i in ids) or len(set(ids)) != len(ids):
        return None
    return frozenset(ids)


def _reasons(evidence, pinned):
    if pinned is None:
        return ["EXPECTED_IDS_INVALID"]
    if not isinstance(evidence, Mapping):
        return ["EVIDENCE_MALFORMED"]
    r = []
    if set(evidence) - {"checks", "review", "host"}:
        r.append("UNEXPECTED_FIELDS")
    checks = evidence.get("checks")
    if not isinstance(checks, Mapping) or not checks:
        r.append("CHECKS_MISSING")
    else:
        if not all(type(k) is str for k in checks) or frozenset(checks) != pinned:
            r.append("CHECK_IDS_MISMATCH")
        if any(v is False for v in checks.values()):
            r.append("PUBLIC_CHECK_FAILED")
        if any(v is not True and v is not False for v in checks.values()):
            r.append("CHECK_VALUE_MALFORMED")
    review = evidence.get("review")
    if not isinstance(review, Mapping):
        r.append("REVIEW_MISSING")
    else:
        if set(review) - {"complete", "verdicts"}:
            r.append("UNEXPECTED_FIELDS")
        if review.get("complete") is not True:
            r.append("REVIEW_INCOMPLETE")
        v = review.get("verdicts")
        if not (isinstance(v, (tuple, list)) and len(v) == 1
                and type(v[0]) is str and v[0] == VERDICT):
            r.append("REVIEW_VERDICT_NOT_UNIQUE_NO_CONCERN")
    host = evidence.get("host")
    if not isinstance(host, Mapping):
        r.append("HOST_ATTESTATION_MISSING")
    else:
        if set(host) - {*HOST_FLAGS, "adverse_findings"}:
            r.append("UNEXPECTED_FIELDS")
        r.extend("HOST_NOT_" + f.upper() for f in HOST_FLAGS if host.get(f) is not True)
        n = host.get("adverse_findings")
        if type(n) is not int:
            r.append("HOST_FINDINGS_MALFORMED")
        elif n != 0:
            r.append("HOST_ADVERSE_FINDINGS")
    return r


def select(arm=ARM_A, evidence=None, expected_ids=()):
    if type(arm) is not str or arm not in (ARM_A, ARM_B):
        return Decision("INVALID", True, ("INVALID_ARM",))
    if arm == ARM_A:
        return Decision(ARM_A, True, ("ARM_A_FIXED_FULL_REVIEW",))
    try:
        reasons = _reasons(evidence, _pinned(expected_ids))
    except Exception:
        reasons = ["EVIDENCE_EVALUATION_ERROR"]
    if reasons:
        return Decision(ARM_B, True, tuple(reasons))
    return Decision(ARM_B, False, ("B_EXACT_EVIDENCE_SKIP",))


def rehearse(evidence, expected_ids):
    base = select(ARM_A, evidence, expected_ids)
    trial = select(ARM_B, evidence, expected_ids)
    back = select(ARM_A, evidence, expected_ids)
    return Rehearsal(base, trial, back, base == back and back.require_specialist is True)
