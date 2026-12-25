"""Run two local journal checks with completion-driven handoff and no model."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import time

from .orchestrate import Store
from .pulse import summary
from .sentinel import inspect


def check(path, start, now):
    if type(start) is not int or not 0 <= start <= now:
        raise ValueError("invalid trial start")
    data = summary(path, now)
    continuous = min(data["continuous_seconds"], max(0, data["last"] - start))
    return {"last": data["last"], "age": data["age"], "continuous": continuous,
            "coverage_day": continuous >= 86400, "history_gaps": data["gaps"]}


def run(journal, destination, start, clock, paused):
    """Bind a fresh store exclusively to two read-only local diagnostics."""
    created = clock()
    end = created + 60
    folder = Path(destination)
    folder.mkdir(exist_ok=False)
    output = {}
    with Store.create(folder / "run.sqlite", store="local-monitor", owner="host",
                      now=created, ends_at=end, tick_seconds=30) as db:
        db.configure(created, "host", "local", windows=["local"], auth_age=60, quota_age=60)
        db.set_budget(created, "host", "*", 2)
        db.observe_auth(created, "local", "ok", created, end)
        db.observe_quota(created, "local", "local", "available", created)
        for name, deps in (("coverage", []), ("health", ["coverage"])):
            spec = dict(id=name, priority=1, depends_on=deps, actor="reader", provider="local",
                        callback="read", resources=["journal"], cost=1, deadline=end,
                        min_seconds=1, max_seconds=20, progress_seconds=15,
                        max_attempts=1, review=False, payload={})
            db.grant(created, "host", name, db.add(created, spec), end)

        def allowed(info):
            return paused() is False and info["spec"]["id"] in ("coverage", "health")

        def read(info):
            if not allowed(info) or clock() >= info["hard_due"]:
                return {"accepted": False, "handle": None}
            name = info["spec"]["id"]
            data = check(journal, start, clock()) if name == "coverage" else inspect(journal, clock())
            payload = json.dumps(data, sort_keys=True).encode()
            if not allowed(info) or clock() >= info["hard_due"]:
                return {"accepted": False, "handle": None}
            with (folder / (name + ".json")).open("xb") as target:
                target.write(payload)
            output[name] = data
            db.complete(clock(), info["dispatch"], "ok", sha256(payload).hexdigest())
            return {"accepted": True, "handle": name}

        first = db.pulse(clock, {"read": read}, allowed, limit=1)
        if first["due"] != "completion":
            raise RuntimeError("coverage incomplete, inspect the retained journal")
        follow = db.pulse(clock, {"read": read}, allowed, limit=1)
        states = db.status(clock())["tasks"]
        if follow["trigger"] != "completion" or any(t["state"] != "done" for t in states.values()):
            raise RuntimeError("handoff incomplete, inspect the retained journal")
        return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--pause", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.journal, args.destination, args.start, lambda: int(time.time()),
                         args.pause.exists), indent=2))
