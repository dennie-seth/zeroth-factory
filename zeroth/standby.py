"""Offline planning for one supervised worker. Signals never grant permission."""

from bisect import bisect_left, bisect_right
from datetime import datetime, time, timedelta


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


def phase_seconds(observations, *, start, end, first_claim=None, exhausted_at=None,
                  tolerance=390):
    """Split ordered (timestamp, state) samples by verified batch boundaries.

    Supply the first claim and confirmed catalog exhaustion from independent
    receipts for one finite batch. Omit an unobserved boundary. A final
    delivery alone cannot establish exhaustion. Boundaries can lie outside
    the reporting window. Each half-open phase records observed states,
    ambiguous transitions (unknown) and gaps in observation (missing).
    These are wall-clock seconds, never provider utilization or permission.
    """
    times = [start, end, tolerance] + [t for t in (first_claim, exhausted_at) if t is not None]
    if any(type(t) is not int or t < 0 for t in times) or start >= end or not tolerance:
        raise ValueError("invalid window")
    if exhausted_at is not None and (first_claim is None or exhausted_at < first_claim):
        raise ValueError("invalid batch order")

    def clip(t):
        return end if t is None else max(start, min(end, t))

    claim, empty = clip(first_claim), clip(exhausted_at)
    phases = (("before_claim", start, claim), ("batch", claim, empty),
              ("exhausted", empty, end))
    result = {name: {"missing": right - left} for name, left, right in phases}
    previous = None
    for at, state in observations:
        if previous and at == previous["at"]:
            raise ValueError("duplicate observation")
        previous, _ = advance(previous, at, state, tolerance=tolerance)
        gap = previous["seconds"]
        if not gap or gap > tolerance:
            continue
        for name, left, right in phases:
            seconds = min(right, at) - max(left, at - gap)
            if seconds > 0:
                bucket = result[name]
                label = previous["interval"]
                bucket["missing"] -= seconds
                bucket[label] = bucket.get(label, 0) + seconds
    return result


def _day_bounds(cursor, zone, until_hour):
    if zone is None or type(until_hour) is not int or not 1 <= until_hour <= 23:
        raise ValueError("invalid quiet hours")
    date = datetime.fromtimestamp(cursor, zone).date()
    morning = datetime.combine(date, time(until_hour), zone)
    midnight = datetime.combine(date + timedelta(days=1), time.min, zone)
    for boundary in (morning, midnight):
        if (boundary.utcoffset() is None or
                boundary.utcoffset() != boundary.replace(fold=1).utcoffset()):
            raise ValueError("ambiguous or missing local boundary")
    return int(morning.timestamp()), int(midnight.timestamp())


def review_window(*, now, not_before, expires, checkpoint_seconds, zone, until_hour):
    """Return (earliest recheck, start checkpoint by) in Unix seconds or None.

    Use None for an unknown reset, now if no wait applies, or a verified
    lower bound. Reserve time to save progress before expiry or midnight.
    A window only suggests when to recheck grants, claims, pause and quota.
    It never schedules or authorizes a launch.
    """
    if (any(type(t) is not int or t < 0 for t in (now, expires, checkpoint_seconds))
            or not checkpoint_seconds):
        raise ValueError("invalid timing")
    if not_before is None:
        return None
    if type(not_before) is not int or not_before < 0:
        raise ValueError("invalid wait")
    cursor = max(now, not_before)
    while cursor < expires:
        morning, midnight = _day_bounds(cursor, zone, until_hour)
        earliest = max(cursor, morning)
        checkpoint = min(midnight, expires) - checkpoint_seconds
        if earliest < checkpoint:
            return earliest, checkpoint
        cursor = midnight
    return None


def quiet_coverage(observations, *, start, end, effective_at, zone, until_hour,
                   first_claim=None, exhausted_at=None, tolerance=390):
    """Report all seconds and the subset in planned local morning downtime.

    Pass a trusted timezone with unambiguous midnight and end hour. Times
    are Unix seconds. An observation during downtime remains visible in
    both reports. Never add the subset to the total. No scheduling effects.
    """
    if (type(effective_at) is not int or effective_at < 0 or zone is None
            or type(until_hour) is not int or not 1 <= until_hour <= 23):
        raise ValueError("invalid quiet hours")
    samples = list(observations)
    options = dict(first_claim=first_claim, exhausted_at=exhausted_at, tolerance=tolerance)
    total = phase_seconds(samples, start=start, end=end, **options)
    timestamps = [at for at, _ in samples]
    quiet = {name: {"missing": 0} for name in total}
    cursor = max(start, effective_at)
    while cursor < end:
        morning, midnight = _day_bounds(cursor, zone, until_hour)
        right = min(end, morning)
        if cursor < right:
            # Keep the samples bracketing both edges for partial intervals.
            lo = max(0, bisect_right(timestamps, cursor) - 1)
            hi = bisect_left(timestamps, right) + 1
            part = phase_seconds(samples[lo:hi], start=cursor, end=right, **options)
            for name, values in part.items():
                for label, seconds in values.items():
                    quiet[name][label] = quiet[name].get(label, 0) + seconds
        cursor = midnight
    return {"total": total, "quiet": quiet}
