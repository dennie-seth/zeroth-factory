"""Read-only view of a local Assembled board for the orchestrator.

Three fixed GET requests to a loopback address. There is no code path for another method, host, path,
redirect or proxy. Card titles, bodies and comments are never requested. A board card is a planning
lead. It is never authorization and never becomes a task by itself.
"""
import http.client
import json

from . import watch
from .schedule import is_int, require

FIELDS = ("id", "status", "priority", "agent", "depends_on", "requires_approval")
PATHS = {"health": "/api/health", "poller": "/api/poller", "rows": "/api/tasks?fields=" + ",".join(FIELDS)}
MAX_BYTES, MAX_SPAN = 4 << 20, 30
QUIET = ("quota-available", "quota-waiting", "quota-unknown", "window-ended", "paused", "progress-unknown")


def fetch(name, port=4173, timeout=10):
    """GET one of the fixed paths from 127.0.0.1 and return its JSON."""
    require(name in PATHS and is_int(port, 1, 65535), "unknown board resource")
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        link.request("GET", PATHS[name], headers={"Accept": "application/json"})
        reply = link.getresponse()
        body = reply.read(MAX_BYTES + 1)
        require(reply.status == 200 and len(body) <= MAX_BYTES, "board refused or oversized reply")
        return json.loads(body)
    finally:
        link.close()


def sample(clock, get=fetch):
    """Read one snapshot. Its age counts from before the first request."""
    start = clock()
    out = {"observed_at": start, "health": get("health"), "rows": get("rows"), "poller": get("poller")}
    require(0 <= clock() - start <= MAX_SPAN, "board snapshot took too long")
    require(type(out["health"]) is dict and out["health"].get("status") == "ok"
            and type(out["rows"]) is list and type(out["poller"]) is dict, "unexpected board reply")
    out["rows"] = [{k: row[k] for k in FIELDS} for row in out["rows"]]
    return out


def report(snapshot, now, ends_at, quota="unknown", exclude=(), progress_due=None):
    """Classify a snapshot with the public watch.board rules and add the lane state.

    An enabled board launcher with an eligible ready card may start it at any moment, so the shared
    lane counts as active before the run is visible.
    """
    view = watch.board(snapshot["rows"], snapshot["poller"], now=now, observed_at=snapshot["observed_at"],
                       ends_at=ends_at, active_runs=snapshot["health"].get("activeRuns"), exclude=exclude,
                       quota=quota, progress_due=progress_due)
    poller = snapshot["poller"]
    pending = poller["enabled"] and poller["running"] and (view["ready"] or "reserved" in view["blocked"].values())
    unsure = {"observation-unreliable", "reconcile-worker"} & set(view["reasons"])
    lane = "unknown" if unsure else "active" if view["active"] or pending else "idle"
    return {**view, "lane": lane, "observed_at": snapshot["observed_at"],
            "attention": sorted(r for r in view["reasons"] if r not in QUIET)}


def feed(store, now, provider, result, max_age=900, source="board"):
    """Record lane use and conditions. A run that ended makes the next pulse due."""
    return store.observe_external(now, source, provider, result["lane"], result["observed_at"], max_age,
                                  attention=result["attention"])


def poll(store, clock, provider, ends_at, get=fetch, **options):
    """One read and record. Any failure is recorded as an unknown lane instead of the last good state."""
    try:
        result = report(sample(clock, get), clock(), ends_at, **options)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        now = clock()
        result = {"lane": "unknown", "observed_at": now, "attention": ["board-unavailable"], "vet": [], "ready": []}
    feed(store, clock(), provider, result)
    return result
