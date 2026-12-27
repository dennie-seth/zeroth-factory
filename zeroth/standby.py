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


def advance_cumulative(previous, now, state, *, tolerance=390):
    """Track an independent episode using only this function's prior sample.

    Marks combine possible and confirmed intervals for investigation only.
    They neither establish confirmed idle time nor authorize recovery.
    Episode totals reset on activity, holds or expiry. Use interval and
    seconds for full history coverage, including gaps across resets.
    """
    sample, _ = advance(previous, now, state, tolerance=tolerance)
    if sample is previous:
        return previous, []
    last = previous["last_idle_at"] if previous else None
    before = 0
    if state in ("active", "blocked") or last is None or now - last > tolerance:
        sample.update(since=now, confirmed_seconds=0, possible_seconds=0,
                      unknown_seconds=0, last_idle_at=None)
    else:
        before = previous["confirmed_seconds"] + previous["possible_seconds"]
        sample.update(since=previous["since"], last_idle_at=last)
        for label, key in (("confirmed-idle", "confirmed_seconds"),
                           ("possible-idle", "possible_seconds"),
                           ("unknown", "unknown_seconds")):
            delta = sample["seconds"] if sample["interval"] == label else 0
            sample[key] = previous[key] + delta
    if state in ("confirmed-idle", "possible-idle"):
        sample["last_idle_at"] = now
    total = sample["confirmed_seconds"] + sample["possible_seconds"]
    return sample, [mark for mark in (900, 1800, 3600) if before < mark <= total]
