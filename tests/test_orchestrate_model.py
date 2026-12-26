"""A seeded model host that crashes, loses receipts and repeats messages. Same seeds, same run."""
import random
import tempfile
import unittest
from pathlib import Path

from zeroth import schedule
from zeroth.orchestrate import Store

E = [f"{n:064x}" for n in range(9)]


def spec(tid="a", **kw):
    return {"id": tid, "priority": 1, "depends_on": [], "actor": "worker", "provider": "p", "callback": "run",
            "resources": [], "cost": 10, "deadline": None, "min_seconds": 10, "max_seconds": 1000,
            "progress_seconds": 300, "max_attempts": 5, "review": False, "payload": {}, **kw}


def build(path, *specs, budget=1000):
    s = Store.create(path, store="t", owner="o", now=1000, ends_at=10**6, low_water=2)
    s.configure(1000, "o", "p", windows=["w"], auth_age=10**6, quota_age=10**6)
    s.set_budget(1000, "o", "*", budget)
    s.observe_auth(1000, "p", "ok", 1000)
    s.observe_quota(1000, "p", "w", "available", 1000)
    for item in specs:
        s.grant(1000, "o", item["id"], s.add(1000, item), 10**6)
    return s


class Crash(BaseException):
    pass


class ModelTests(unittest.TestCase):
    """A host that crashes, loses receipts and repeats messages at random must keep every invariant."""

    def run_seed(self, seed):
        rng, world, now = random.Random(seed), {}, [1000]
        specs = [spec(f"t{n}", cost=rng.randrange(5, 30), review=rng.random() < .3,
                      depends_on=[f"t{m}" for m in range(n) if rng.random() < .3]) for n in range(5)]
        owner = {s["id"]: s for s in specs}

        def launch(info):
            self.assertNotIn(info["dispatch"], world)
            live = [w for w in world.values() if w["live"]]
            self.assertEqual(live, [], "two workers in one lane")
            self.assertFalse(any(w["task"] == info["spec"]["id"] and w["ok"] for w in world.values()))
            if rng.random() < .1:
                raise Crash
            world[info["dispatch"]] = {"task": info["spec"]["id"], "live": True, "ok": False, "sent": None}
            if rng.random() < .15:
                raise Crash
            return None if rng.random() < .1 else {"accepted": True, "handle": "h"}

        # Dispatch converts callback exceptions into unknown outcomes. Surface
        # test failures outside that boundary, even if the host later crashes.
        launch_errors = []

        def checked_launch(info):
            try:
                return launch(info)
            except Exception as error:
                launch_errors.append(error)
                raise

        def lookup(info):
            work = world.get(info["id"])
            if rng.random() < .3:
                return {"state": "unknown"}
            if work is None:
                return {"state": "unissued", "evidence": E[2]}
            if work["sent"]:
                return {"state": "completed", "result": work["sent"]}
            if work["live"]:
                return {"state": "running", "evidence": E[2], "handle": "h"}
            return {"state": "dead", "evidence": schedule.digest(info["id"])}

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "o")
            s = build(path, *specs, budget=400)
            try:
                for _ in range(120):
                    s._db.execute("PRAGMA synchronous=OFF")
                    now[0] += rng.randrange(1, 200)
                    for did, work in world.items():
                        if work["live"] and rng.random() < .4:
                            work.update(live=False)
                            if rng.random() < .85:
                                work["ok"] = rng.random() < .8
                                work["sent"] = ({"outcome": "ok", "evidence": E[1]} if work["ok"] else
                                                {"outcome": "failed", "evidence": E[3], "failure": {
                                                    "class": "x", "artifact": schedule.digest(did)}})
                        if work["sent"] and rng.random() < .5:  # lost, late and repeated deliveries
                            s.complete(now[0], did, **work["sent"])
                    s.reconcile(now[0], lookup)
                    for att in s._db.execute(
                            "SELECT attempt.id,task,evidence FROM attempt JOIN task ON task.id=attempt.task"
                            " WHERE task.state='review' AND outcome='ok'").fetchall():
                        s.accept(now[0], "reviewer", att["task"], att["id"], att["evidence"], True)
                    try:
                        s.pulse(lambda: now[0], {"run": checked_launch}, lambda i: rng.random() < .9)
                    except Crash:
                        s.close()
                        s = Store.open(path)
                        s.recover(now[0])
                    if launch_errors:
                        raise launch_errors[0]
                    status = s.status(now[0])
                    self.assertLessEqual(status["budget"]["*"]["committed"], 400)
                    self.assertLessEqual(len(status["attempts"]), 1)
                    for tid, task in status["tasks"].items():
                        if task["state"] in ("active", "review", "done"):
                            self.assertTrue(all(status["tasks"][d]["state"] == "done" for d in owner[tid]["depends_on"]))
                log = s.events(limit=5000)
                self.assertFalse(any(e["kind"] == "completion-conflict" for e in log))
                completed = [e["data"]["dispatch"] for e in log if e["kind"] == "completed"]
                self.assertEqual(len(completed), len(set(completed)))
                return sum(t["state"] == "done" for t in status["tasks"].values())
            finally:
                s.close()

    def test_random_faults(self):
        done = 0
        for seed in range(12):
            with self.subTest(seed=seed):
                done += self.run_seed(seed)
        self.assertGreater(done, 24)  # the schedule must also make progress, not merely stay safe


if __name__ == "__main__":
    unittest.main()
