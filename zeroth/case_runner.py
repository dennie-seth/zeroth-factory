"""Pure harness that runs data-only cases against a trusted, manually safety-reviewed callable.

The harness does no I/O, starts no subprocesses, executes no text and calls no models.
The host must isolate the process and bound its run time.
"""
import copy
import hashlib
import hmac
import json
import math
import re

MAX_CHARS = 1_000_000
MAX_DEPTH, MAX_NODES, MAX_STR, MAX_INT = 64, 100_000, 65_536, 2**63
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_HEX = re.compile(r"[0-9a-f]{64}")
_KEYS = frozenset({"id", "input", "expected", "covers"})


class CaseError(ValueError):
    """Rejected cases or digest. args[0] is a stable reason code."""


def _check(x, depth, budget):
    budget[0] -= 1
    if budget[0] < 0:
        raise CaseError("too_large")
    if depth > MAX_DEPTH:
        raise CaseError("too_deep")
    t = type(x)
    if x is None or t is bool:
        return
    if t is int:
        if abs(x) > MAX_INT:
            raise CaseError("too_large")
    elif t is float:
        if not math.isfinite(x):
            raise CaseError("invalid_json")
    elif t is str:
        if re.search(r"[\ud800-\udfff]", x):
            raise CaseError("invalid_json")
        budget[1] -= len(x)
        if len(x) > MAX_STR or budget[1] < 0:
            raise CaseError("too_large")
    elif t is list:
        for v in x:
            _check(v, depth + 1, budget)
    elif t is dict:
        for k, v in x.items():
            if type(k) is not str:
                raise CaseError("invalid_json")
            _check(k, depth + 1, budget)
            _check(v, depth + 1, budget)
    else:
        raise CaseError("invalid_json")


def _validate(cases):
    if type(cases) is not list:
        raise CaseError("cases_not_list")
    if not cases:
        raise CaseError("cases_empty")
    _check(cases, 0, [MAX_NODES, MAX_CHARS])
    seen = set()
    for c in cases:
        if type(c) is not dict or set(c) != _KEYS:
            raise CaseError("case_shape")
        if type(c["id"]) is not str or not _ID.fullmatch(c["id"]):
            raise CaseError("bad_id")
        if c["id"] in seen:
            raise CaseError("duplicate_id")
        seen.add(c["id"])
        cov = c["covers"]
        if (type(cov) is not list or not cov or any(type(o) is not str or not _ID.fullmatch(o) for o in cov)
                or len(set(cov)) != len(cov)):
            raise CaseError("bad_covers")


def case_digest(cases):
    """Validate cases, then return the SHA-256 hex digest of their canonical JSON (key order kept)."""
    _validate(cases)
    text = json.dumps(cases, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _eq(a, b, ordered):
    """Strict equality. b must be validated data. a may be unvalidated (possibly mutated input)."""
    t = type(a)
    if t is not type(b):
        return False
    if t is dict:
        if len(a) != len(b) or any(type(k) is not str for k in a):
            return False
        if ordered and list(a) != list(b):
            return False
        return all(k in a and _eq(a[k], v, ordered) for k, v in b.items())
    if t is list:
        return len(a) == len(b) and all(_eq(x, y, ordered) for x, y in zip(a, b))
    if t is float:
        return a == b and math.copysign(1.0, a) == math.copysign(1.0, b)
    return a == b


def _call(fn, inp, expected):
    arg, out, reasons = copy.deepcopy(inp), None, set()
    try:
        out = fn(arg)
    except Exception:
        reasons.add("exception")
    if not _eq(arg, inp, True):
        reasons.add("input_mutated")
    if "exception" not in reasons:
        try:
            _check(out, 0, [MAX_NODES, MAX_CHARS])
            if not _eq(out, expected, False):
                reasons.add("mismatch")
            text = json.dumps(out, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
            return hashlib.sha256(text.encode("ascii")).digest(), reasons
        except CaseError:
            reasons.add("output_invalid")
    return None, reasons


def _report(ok, digest, error, results, obligations):
    body = {"pass": ok, "digest": digest, "error": error, "results": results, "obligations": obligations}
    return json.dumps(body, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def run_cases(fn, cases, *, expected_digest):
    """Run every case twice and return a deterministic JSON report string. Fails closed."""
    try:
        if not callable(fn):
            raise CaseError("fn_not_callable")
        if type(expected_digest) is not str or not _HEX.fullmatch(expected_digest):
            raise CaseError("bad_digest_format")
        digest = case_digest(cases)
        if not hmac.compare_digest(digest, expected_digest):
            raise CaseError("digest_mismatch")
        snap = json.loads(json.dumps(cases, ensure_ascii=True, allow_nan=False))
    except CaseError as e:
        return _report(False, None, e.args[0], [], {})
    runs = [[_call(fn, c["input"], c["expected"]) for c in snap] for _ in range(2)]
    results, obligations = [], {}
    for i, c in enumerate(snap):
        (o1, r1), (o2, r2) = runs[0][i], runs[1][i]
        reasons = r1 | r2
        if o1 is not None and o2 is not None and o1 != o2:
            reasons.add("nondeterministic")
        ok = not reasons
        results.append({"id": c["id"], "pass": ok, "reasons": sorted(reasons) or ["ok"]})
        for ob in c["covers"]:
            obligations[ob] = obligations.get(ob, True) and ok
    return _report(all(r["pass"] for r in results), digest, None, results, obligations)
