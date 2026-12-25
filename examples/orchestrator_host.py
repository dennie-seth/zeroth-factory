"""Offline host example with a simulated clock, provider readings and workers. Run it from the root.

python -m examples.orchestrator_host

It shows the order of host calls. A real host replaces the clock, the readings, launch and lookup, and
keeps the same structure. Nothing here starts a process, contacts a provider or leaves files behind.
"""
import hashlib
import json
import tempfile
from pathlib import Path

from zeroth import signals
from zeroth.orchestrate import Store

START = 1_800_000_000


def task(tid, **changes):
    return {"id": tid, "priority": 1, "depends_on": [], "actor": "worker", "provider": "codex",
            "callback": "demo", "resources": ["repo"], "cost": 5, "deadline": None, "min_seconds": 60,
            "max_seconds": 1800, "progress_seconds": 600, "max_attempts": 2, "review": False,
            "payload": {}, **changes}


def readings(store, now, used):
    """Synthetic app-server results. A real host reads them without a model call."""
    account = {"account": {"type": "chatgpt", "planType": "pro", "email": None}}
    window = lambda minutes: {"usedPercent": used, "windowDurationMins": minutes, "resetsAt": now + 3600}  # noqa: E731
    limits = {"ordinaryUsageAllowed": used < 100, "rateLimits": {"primary": window(300), "secondary": window(10080)}}
    store.observe_auth(now, "codex", **signals.codex_auth(account, now))
    for reading in signals.codex_limits(limits, now):
        store.observe_quota(now, "codex", **reading)


def main():
    now, launched, sent = [START], {}, []

    def launch(info):  # deduplicate on the dispatch id, start, return at once
        launched.setdefault(info["dispatch"], info["spec"]["id"])
        return {"accepted": True, "handle": "sim-" + info["dispatch"][:12]}

    def notify(notice):  # store durably under notice["key"] before returning True
        sent.append(notice["kind"])
        return True

    with tempfile.TemporaryDirectory() as temp:
        with Store.create(Path(temp) / "demo.sqlite", store="demo", owner="owner", now=START,
                          ends_at=START + 36000) as store:
            store.configure(START, "owner", "codex", windows=["five_hour", "seven_day"], auth_age=900, quota_age=900)
            store.set_budget(START, "owner", "*", 20)
            for spec in (task("build"), task("check", depends_on=["build"])):
                store.grant(START, "owner", spec["id"], store.add(START, spec), START + 36000)
            store.recover(START)  # host startup
            store.reconcile(START, lambda info: {"state": "unknown"})
            for used in (100, 40, 45, 50):
                readings(store, now[0], used)
                store.pulse(lambda: now[0], {"demo": launch}, lambda info: True, notify)
                for _ in range(2):  # both simulated workers finish before the next hourly reading
                    active = store.status(now[0])["attempts"]
                    if not active:
                        break
                    att, = active
                    now[0] += 60
                    evidence = hashlib.sha256(att["id"].encode()).hexdigest()
                    store.complete(now[0], att["id"], "ok", evidence, actual=3)
                    readings(store, now[0], used)
                    store.pulse(lambda: now[0], {"demo": launch}, lambda info: True, notify)
                now[0] += 3600
            final = store.status(now[0])
            result = {"launched": list(launched.values()), "notices": sent, "budget": final["budget"]["*"],
                      "tasks": {k: t["state"] for k, t in final["tasks"].items()}}
    print(json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    main()
