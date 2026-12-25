"""Pure scheduling policy for the orchestrator. No I/O, clock, provider or model calls.

The caller supplies a complete snapshot and an integer epoch. The same input always gives the same
order and the same reasons. Missing, stale, future or contradictory observations never count as
capacity. A result here is a lead for orchestrate.Store, which rechecks it in a transaction.
"""
import hashlib
import json
import re

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
HEX64 = re.compile(r"[0-9a-f]{64}")
MAX_INT, MAX_LIST, MAX_PAYLOAD = 2**53, 64, 16384
SPEC = frozenset({"id", "priority", "depends_on", "actor", "provider", "callback", "resources", "cost",
                  "deadline", "min_seconds", "max_seconds", "progress_seconds", "max_attempts",
                  "review", "payload"})
QUOTA = ("available", "low", "exhausted", "unknown")
AUTH = ("ok", "expired", "refused", "unknown")
# Attempt states. A slot is work believed to be live. A lane also covers unresolved outcomes.
LIVE = ("reserved", "started", "running")
UNCERTAIN = ("stalled", "lost", "unknown")


def canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(canon(value).encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def is_int(value, low=0, high=MAX_INT):
    return type(value) is int and low <= value <= high  # type() rejects bool


def is_id(value):
    return type(value) is str and ID.fullmatch(value) is not None


def is_hex(value):
    return type(value) is str and HEX64.fullmatch(value) is not None


def _ids(value, what):
    require(type(value) is list and len(value) <= MAX_LIST and all(map(is_id, value))
            and len(set(value)) == len(value), f"{what}: list of unique ids required")
    return sorted(value)


def validate(spec):
    """Return a normalized copy of a task spec, or raise ValueError. Every field is explicit."""
    require(type(spec) is dict and set(spec) == SPEC, f"spec needs exactly {sorted(SPEC)}")
    for key in ("id", "actor", "provider", "callback"):
        require(is_id(spec[key]), f"{key}: invalid id")
    require(is_int(spec["priority"], 0, 9), "priority: 0 (first) to 9 required")
    require(is_int(spec["cost"], 1), "cost: positive units required")
    require(spec["deadline"] is None or is_int(spec["deadline"], 1), "deadline: epoch or null required")
    for key in ("min_seconds", "max_seconds", "progress_seconds"):
        require(is_int(spec[key], 1, 7 * 86400), f"{key}: seconds required")
    require(spec["min_seconds"] <= spec["max_seconds"], "min_seconds exceeds max_seconds")
    require(is_int(spec["max_attempts"], 1, 10), "max_attempts: 1 to 10 required")
    require(type(spec["review"]) is bool, "review: true or false required")
    require(type(spec["payload"]) is dict, "payload: object required")
    try:
        text = canon(spec["payload"])
    except (TypeError, ValueError, RecursionError):
        raise ValueError("payload: plain finite JSON required") from None
    require(len(text) <= MAX_PAYLOAD and json.loads(text) == spec["payload"], "payload: too large or not JSON")
    out = {**spec, "payload": json.loads(text), "depends_on": _ids(spec["depends_on"], "depends_on"),
           "resources": _ids(spec["resources"], "resources")}
    require(spec["id"] not in out["depends_on"], "task depends on itself")
    return out


def auth_reason(row, max_age, now):
    """None only for a fresh, unexpired, positive observation."""
    if row is None or row["observed_at"] > now or row["status"] not in AUTH or row["status"] == "unknown":
        return "auth-unknown"
    if row["status"] != "ok":
        return "auth-" + row["status"]
    if row["expires_at"] is not None and now >= row["expires_at"]:
        return "auth-expired"
    return "auth-stale" if now - row["observed_at"] >= max_age else None


def quota_reason(row, max_age, now):
    """None only for a fresh positive reading that postdates every known exhaustion and reset.

    The arrival of a reset time is not evidence of capacity. It turns quota-waiting into
    quota-verify-reset, which only an observation made at or after the reset can clear.
    """
    if row is None:
        return "quota-unknown"
    reset, spent = row["reset_at"], row["exhausted_at"]
    if spent is None and reset is not None and row["observed_at"] < reset <= now:
        return "quota-verify-reset"
    if spent is not None and reset is not None and now < reset:
        return "quota-waiting"
    if spent is not None and not (row["status"] in ("available", "low")
                                  and row["observed_at"] >= max(reset or 0, spent + 1)):
        return "quota-verify-reset"
    if row["observed_at"] > now or row["status"] not in ("available", "low"):
        return "quota-unknown"
    if now - row["observed_at"] >= max_age:
        return "quota-stale"
    return "quota-low" if row["status"] == "low" else None


def capacity(view, name, now):
    """All independent reasons why a provider cannot take new work."""
    cfg = view["providers"].get(name)
    if cfg is None:
        return ["provider-unknown"]
    out = [auth_reason(view["auth"].get(name), cfg["auth_age"], now)]
    out += [r and f"{r}:{w}" for w in cfg["windows"]
            for r in [quota_reason(view["quota"].get((name, w)), cfg["quota_age"], now)]]
    busy = sum(a["provider"] == name and a["state"] in LIVE + UNCERTAIN for a in view["attempts"])
    for ext in sorted(view["external"], key=lambda e: e["source"]):
        if ext["provider"] == name:
            fresh = 0 <= now - ext["observed_at"] < ext["max_age"]
            if not fresh or ext["state"] not in ("active", "idle"):
                out.append("external-unknown:" + ext["source"])
            elif ext["state"] == "active":
                busy += 1
    if busy >= cfg["lanes"]:
        out.append("lane-busy")
    return [r for r in out if r]


def cycles(tasks):
    """Ids on, or downstream of, a dependency cycle among known tasks."""
    left = {k: {d for d in t["spec"]["depends_on"] if d in tasks} for k, t in tasks.items()}
    while True:
        free = {k for k, deps in left.items() if not deps}
        if not free:
            return set(left)
        left = {k: deps - free for k, deps in left.items() if k not in free}


def dependencies(tasks, spec, looped):
    if spec["id"] in looped:
        return "dependency-cycle"
    states = [tasks[d]["state"] if d in tasks else None for d in spec["depends_on"]]
    if None in states:
        return "dependency-missing"
    if any(s in ("held", "expired", "cancelled") for s in states):
        return "dependency-failed"
    return None if all(s == "done" for s in states) else "dependency-waiting"


def authorization(grant, task, now):
    if grant is None or grant["revoked"] or grant["digest"] != task["digest"]:
        return "unauthorized"
    return "authorization-expired" if now >= grant["expires_at"] else None


def committed(attempts, scope):
    """Settled charges plus every unresolved reservation in full."""
    return sum(a["charged"] if a["state"] == "settled" else a["cost"] for a in attempts
               if a["state"] != "released" and scope in ("*", a["provider"]))


def budget(view, spec):
    if "*" not in view["budgets"]:
        return "budget-missing"
    for scope in ("*", spec["provider"]):
        ceiling = view["budgets"].get(scope)
        if ceiling is not None and committed(view["attempts"], scope) + spec["cost"] > ceiling:
            return "budget-exceeded:" + scope
    return None


def limits(view, task):
    """Every known exclusive end of authority or time for this task, by name."""
    grant, auth = view["grants"].get(task["spec"]["id"]), view["auth"].get(task["spec"]["provider"])
    ends = {"window": view["ends_at"], "deadline": task["spec"]["deadline"],
            "grant": grant and grant["expires_at"], "auth": auth and auth["expires_at"]}
    return {k: v for k, v in ends.items() if v is not None}


def disputed(view, key):
    """A later contradictory receipt taints the task and its downstream work."""
    conflicts = {a["task"] for a in view["attempts"] if a.get("conflict")}
    pending, seen = [key], set()
    while conflicts and pending:
        current = pending.pop()
        if current in conflicts:
            return True
        if current in view["tasks"] and current not in seen:
            seen.add(current)
            pending.extend(view["tasks"][current]["spec"]["depends_on"])
    return False


def reasons(view, task, now, callbacks, looped):
    """Every reason that this ready task cannot start now. An empty list means eligible."""
    spec = task["spec"]
    held = {r for a in view["attempts"] if a["state"] in LIVE + UNCERTAIN
            for r in view["tasks"][a["task"]]["spec"]["resources"]}
    out = [None if spec["callback"] in callbacks else "callback-unknown",
           "completion-conflict" if disputed(view, spec["id"]) else None,
           dependencies(view["tasks"], spec, looped),
           authorization(view["grants"].get(spec["id"]), task, now),
           "backoff" if now < task["not_before"] else None,
           *(f"insufficient-time:{k}" for k, end in sorted(limits(view, task).items())
             if now + spec["min_seconds"] >= end),
           "resource-busy" if held & set(spec["resources"]) else None,
           budget(view, spec), *capacity(view, spec["provider"], now)]
    return [r for r in out if r]


def stopped(view, now):
    if view["paused"]:
        return "paused"
    if now >= view["ends_at"]:
        return "window-ended"
    live = sum(a["state"] in LIVE + ("stalled", "unknown") for a in view["attempts"])
    return "slots-busy" if live >= view["max_active"] else None


def choose(view, now, callbacks):
    """Return {"order": eligible ids, "skipped": {ready id: reasons}, "stop": reason or None}."""
    looped = cycles(view["tasks"])
    ready = sorted((t for t in view["tasks"].values() if t["state"] == "ready"),
                   key=lambda t: (t["spec"]["priority"], t["spec"]["deadline"] or MAX_INT, t["seq"]))
    why = {t["spec"]["id"]: reasons(view, t, now, callbacks, looped) for t in ready}
    stop = stopped(view, now)
    return {"order": [] if stop else [k for k, r in why.items() if not r],
            "skipped": {k: r for k, r in why.items() if r}, "stop": stop}
