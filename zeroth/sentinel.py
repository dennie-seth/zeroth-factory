"""Independent health assessment for a watchdog database. No provider calls."""
from datetime import datetime
import sqlite3

from .pulse import NO_OBSERVATION, summary


def login_signal(logged_in, expires, now, *, warn=86400):
    """Interpret minimal host-supplied login metadata without persisting an account."""
    if logged_in is False:
        return "login-required"
    if logged_in is not True or type(expires) is not str:
        return "login-unknown"
    try:
        stamp = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return "login-unknown"
        remaining = stamp.timestamp() - now
    except (ValueError, OverflowError, OSError):
        return "login-unknown"
    if remaining <= 0:
        return "login-expired"
    return "login-expiring" if remaining <= warn else "login-current"


def inspect(db, now):
    """Read the original journal on a separate clock tick. Ignore cached health files."""
    try:
        data = summary(db, now)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        return ["monitor-unreadable"]
    alerts = set()
    if data["stale"]:
        alerts.add("monitor-stale")
    if data["interrupted"]:
        alerts.add("monitor-interrupted")
    quiet = {"login-current", "quota-available", "quota-unknown", "quota-waiting",
             "window-ended", "progress-unknown", "ready-ineligible", "needs-vetting",
             "empty-queue", "queue-acknowledged-reconcile", "backup-current"}
    alerts.update(code for code in data["recent_flags"] if code in NO_OBSERVATION or code not in quiet)
    return sorted(alerts)
