"""Diagnose one supervised work lane from independent host observations.

No polling, retries, authority changes or inference from worker prose.
"""


def diagnose(*, now, observed_at, max_age, paused, ends_at, scheduler_due,
             ready, eligible, backlog, quota, worker, progress_due=None):
    """Return independent reasons for investigation. All deadlines are exclusive."""
    values = (now, observed_at, max_age, ends_at, scheduler_due, ready, eligible, backlog)
    if any(type(n) is not int or n < 0 for n in values) or not max_age or eligible > ready:
        raise ValueError("invalid time or count")
    if type(paused) is not bool or quota not in ("available", "waiting", "unknown"):
        raise ValueError("invalid pause or quota")
    if worker not in ("active", "idle", "unknown"):
        raise ValueError("invalid worker state")
    if progress_due is not None and (type(progress_due) is not int or progress_due < 0
                                     or worker != "active"):
        raise ValueError("invalid progress deadline")
    if observed_at > now or now - observed_at >= max_age:
        return ("observation-unreliable",)

    reasons = []
    if paused:
        reasons.append("paused")
    if now >= ends_at:
        reasons.append("window-ended")
    if worker == "unknown":
        reasons.append("reconcile-worker")
    if worker == "active":
        if progress_due is None:
            reasons.append("progress-unknown")
        elif now >= progress_due:
            reasons.append("progress-overdue")
    if paused or now >= ends_at:
        return tuple(reasons)

    if now >= scheduler_due:
        reasons.append("scheduler-overdue")
    if quota != "available":
        reasons.append("quota-" + quota)
    if worker == "idle":
        if eligible == 0:
            if ready:
                reasons.append("ready-ineligible")
            if backlog:
                reasons.append("needs-vetting")
            if not ready and not backlog:
                reasons.append("empty-queue")
        elif not reasons:
            reasons.append("eligible-work-idle")
    return tuple(reasons)
