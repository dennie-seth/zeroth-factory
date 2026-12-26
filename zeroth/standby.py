"""Offline planning for one supervised worker. Signals never grant permission."""


def refill(catalog, jobs, minimum=3, target=5):
    """Offer only unseen entries from a previously reviewed, finite catalog."""
    if not 0 < minimum <= target or len(set(catalog)) != len(catalog):
        raise ValueError("invalid pool")
    ready = sum(jobs.get(key) == "ready" for key in catalog)
    if ready >= minimum:
        return []
    return [key for key in catalog if key not in jobs][:target - ready]


def classify(*, fresh, activity, pending, eligible, capacity, blocker=None):
    """Separate missing activity from independently confirmed idle time.

    Set blocker only when the host confirms that all pending work is held
    or requires an owner decision. An unverified eligibility flag alone
    cannot establish that the entire queue is blocked.
    """
    if fresh is not True or type(activity) is not bool:
        return "unknown"
    if activity:
        return "active"
    if pending is not True:
        return "unknown"
    if blocker is not None:
        if blocker not in ("all-held", "owner-decision") or eligible is not False:
            return "unknown"
        return "blocked"
    if capacity == "waiting":
        return "blocked"
    if capacity == "available" and eligible is True:
        return "confirmed-idle"
    return "possible-idle"


def advance(previous, now, state, *, tolerance=390):
    """Accumulate only adjacent samples and emit each threshold once per episode."""
    if type(now) is not int or now < 0 or type(tolerance) is not int or tolerance < 1:
        raise ValueError("invalid time")
    idle = ("confirmed-idle", "possible-idle")
    if state not in (*idle, "active", "unknown", "blocked"):
        raise ValueError("invalid observation")
    prior = previous or dict(at=now, state="unknown", since=now)
    gap = now - prior["at"]
    if gap < 0 or prior["since"] > prior["at"]:
        raise ValueError("clock reversal")
    if previous and not gap:
        return previous, []
    continuous = gap <= tolerance and state in idle and prior["state"] in idle
    since = prior["since"] if continuous else now
    events = [label for delay, label in ((900, "diagnose"), (1800, "recover"), (3600, "alert"))
              if prior["at"] < since + delay <= now]
    interval = state if gap <= tolerance and prior["state"] == state else "unknown"
    return dict(at=now, since=since, state=state, interval=interval, seconds=gap), events
