"""Map output that a trusted host already has from provider tools to orchestrator observations.

Pure functions. They run no command, read no file or credential and call no model. Each quota reading
is a dict of keyword arguments for Store.observe_quota, and each login reading for Store.observe_auth.
Anything unrecognized becomes "unknown", which never permits a dispatch. Raw input is never returned.
"""
from datetime import datetime

from .schedule import is_int, require

WINDOWS = ("five_hour", "seven_day")
MINUTES = {300: "five_hour", 10080: "seven_day"}
WINDOW_SECONDS = {name: minutes * 60 for minutes, name in MINUTES.items()}
LOW = 80  # percent used. At or above this no new work starts.


def _quota(window, status, observed_at, reset_at=None):
    return {"window": window, "status": status, "observed_at": observed_at, "reset_at": reset_at}


def _valid_reset(window, reset_at, observed_at):
    return is_int(reset_at) and 0 < reset_at - observed_at <= WINDOW_SECONDS[window]


def _used(window, percent, reset_at, observed_at, low):
    """A percentage counts only for a window that was still open when it was observed."""
    known = type(percent) in (int, float) and 0 <= percent < float("inf")
    if not known or not _valid_reset(window, reset_at, observed_at):
        return _quota(window, "unknown", observed_at)
    status = "exhausted" if percent >= 100 else "low" if percent >= low else "available"
    return _quota(window, status, observed_at, reset_at)


def claude_event(event):
    """Map one rate_limit_event record from a run log. Returns a reading, or None if not applicable.

    receivedAtMs is the arrival time stamped by the board. A file time is not a substitute. Running
    on paid overage counts as exhausted: included capacity is spent and paid use is not authorized.
    """
    info = event.get("rate_limit_info") if type(event) is dict and event.get("type") == "rate_limit_event" else None
    if type(info) is not dict or info.get("rateLimitType") not in WINDOWS or not is_int(event.get("receivedAtMs")):
        return None
    window, at, reset = info["rateLimitType"], event["receivedAtMs"] // 1000, info.get("resetsAt")
    if not _valid_reset(window, reset, at):
        reset = None
    status, overage = info.get("status"), info.get("isUsingOverage")
    if status == "rejected" or overage is True:
        return _quota(window, "exhausted", at, reset)
    if reset is None or type(status) is not str or (overage is not False and overage is not None):
        return _quota(window, "unknown", at)
    return _quota(window, {"allowed": "available", "allowed_warning": "low"}.get(status, "unknown"), at, reset)


def claude_statusline(data, responded_at, low=LOW):
    """Map rate_limits from status line input. responded_at is the time of the last API response.

    The status line repaints cached values, so its own run time proves nothing. A missing window is
    unknown: Claude Code drops a window when its reset passes.
    """
    require(is_int(responded_at), "response time required")
    limits = data.get("rate_limits") if type(data) is dict else None
    out = []
    for name in WINDOWS:
        row = limits.get(name) if type(limits) is dict else None
        row = row if type(row) is dict else {}
        out.append(_used(name, row.get("used_percentage"), row.get("resets_at"), responded_at, low))
    return out


def claude_auth(data, observed_at, plan="max"):
    """Map `claude auth status` JSON. Only the expected claude.ai subscription is ok.

    API keys, tokens, gateways, cloud providers or another plan are refused, since they could bill
    differently. loginExpiresAt exists only in newer versions and may be null.
    """
    require(is_int(observed_at), "observation time required")
    out = {"status": "unknown", "observed_at": observed_at, "expires_at": None}
    if type(data) is not dict or type(data.get("loggedIn")) is not bool:
        return out
    if data["loggedIn"] is False:
        return {**out, "status": "expired"}
    if (data.get("authMethod"), data.get("apiProvider"), data.get("subscriptionType")) != (
            "claude.ai", "firstParty", plan):
        return {**out, "status": "refused"}
    if data.get("loginExpiresAt") is not None:
        try:
            end = datetime.fromisoformat(data["loginExpiresAt"])
            require(end.tzinfo is not None and end.timestamp() >= 0, "time zone required")
        except (TypeError, ValueError, OverflowError, OSError):
            return out
        out["expires_at"] = int(end.timestamp())
    return {**out, "status": "expired" if out["expires_at"] is not None and out["expires_at"] <= observed_at else "ok"}


def codex_auth(data, observed_at, plans=("plus", "pro")):
    """Map the app-server account/read result. Only a ChatGPT plan is ok, never an API key or cloud."""
    require(is_int(observed_at), "observation time required")
    out = {"status": "unknown", "observed_at": observed_at, "expires_at": None}
    if type(data) is not dict or "account" not in data:
        return out
    account = data["account"]
    if account is None:
        return {**out, "status": "expired"}
    good = type(account) is dict and account.get("type") == "chatgpt" and account.get("planType") in plans
    return {**out, "status": "ok" if good else "refused"}


def codex_limits(data, observed_at, low=LOW):
    """Map the app-server account/rateLimits/read result, which needs no model call.

    ordinaryUsageAllowed must be true. Its own contract forbids inferring recovery from percentages
    or reset times. Windows are identified by their length, never by position.
    """
    require(is_int(observed_at), "observation time required")
    data = data if type(data) is dict else {}
    snap = data.get("rateLimits") if type(data.get("rateLimits")) is dict else {}
    found = {}
    for key in ("primary", "secondary"):
        row = snap.get(key)
        duration = row.get("windowDurationMins") if type(row) is dict else None
        name = MINUTES.get(duration) if is_int(duration) else None
        if name:
            reading = _used(name, row.get("usedPercent"), row.get("resetsAt"), observed_at, low)
            found[name] = reading if name not in found else _quota(name, "unknown", observed_at)
    out = [found.get(name) or _quota(name, "unknown", observed_at) for name in WINDOWS]
    allowed = data.get("ordinaryUsageAllowed")
    # Older snapshots omit the flag. Only a literal false clears an explicit flag.
    blocked = snap.get("rateLimitReachedType") is not None or snap.get("spendControlReached", False) is not False
    if allowed is True and not blocked:
        return out
    # Refused, but the source names no window. Keep real exhaustion and withhold the rest.
    return [r if r["status"] == "exhausted" else _quota(r["window"], "unknown", observed_at) for r in out]
