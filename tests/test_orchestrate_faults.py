"""Fault injection: real process kills at each commit boundary and storage faults."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from zeroth.orchestrate import LAUNCH_GRACE, Store

E = [f"{n:064x}" for n in range(9)]
ROOT = Path(__file__).resolve().parents[1]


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


# The child launches by exclusively creating one file per dispatch, then dies without cleanup at POINT.
CHILD = textwrap.dedent("""
    import os, sys
    from pathlib import Path
    from zeroth.orchestrate import Store
    path, effects, point = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
    die = lambda *a, **k: os._exit(77)
    s = Store.open(path)
    def launch(info):
        if point == "before-effect": die()
        with open(effects / info["dispatch"], "x") as f: f.write(info["spec"]["id"])
        if point == "after-effect": die()
        return {"accepted": True, "handle": "h"}
    if point == "inside-start":
        real = Store._event
        def event(db, now, kind, *a, **k):
            if kind == "started": die()
            return real(db, now, kind, *a, **k)
        Store._event = staticmethod(event)
    if point == "before-receipt": Store._receipt = die
    preflight = die if point == "preflight" else lambda i: True
    out = s.tick(lambda: 1001, {"run": launch}, preflight, die if point == "notify" else None)
    did = out["dispatched"]["dispatch"]
    if point == "inside-complete": s._move = die
    s.complete(1002, did, "ok", "%064x" % 1)
    die()
""")


class KillTests(unittest.TestCase):
    def kill(self, point):
        """Kill a child at point, recover from its files alone and finish the work."""
        with tempfile.TemporaryDirectory() as temp:
            path, effects = Path(temp, "o"), Path(temp, "effects")
            effects.mkdir()
            build(path, spec("a"), spec("b", depends_on=["a"])).close()
            child = subprocess.run([sys.executable, "-B", "-c", CHILD, str(path), str(effects), point], cwd=ROOT,
                                   env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, timeout=60)
            self.assertEqual(child.returncode, 77, child.stderr)
            with Store.open(path) as s:
                s.recover(1100)

                def lookup(info):
                    if (effects / info["id"]).exists():
                        return {"state": "completed", "result": {"outcome": "ok", "evidence": E[1]}}
                    return {"state": "unissued", "evidence": E[2]}

                def launch(info):
                    with open(effects / info["dispatch"], "x") as f:
                        f.write(info["spec"]["id"])
                    s.complete(now[0], info["dispatch"], "ok", E[1])
                    return {"accepted": True, "handle": "h"}
                now = [1100]
                before = s.status(1100)
                s.reconcile(1100, lookup)
                for step in range(1100, 1100 + 3000, 300):
                    now[0] = step
                    for att in s.status(step)["attempts"]:  # the one launched by the dead host
                        s.complete(step, att["id"], "ok", E[1])
                    s.pulse(lambda: now[0], {"run": launch}, lambda i: True)
                done = s.status(now[0])
                self.assertEqual({t["state"] for t in done["tasks"].values()}, {"done"})
                self.assertEqual(sorted(p.read_text() for p in effects.iterdir()), ["a", "b"])
                self.assertEqual(done["budget"]["*"]["committed"], 20)
                self.assertEqual(sum(e["kind"] == "completed" for e in s.events()), 2)
                return before

    def test_kill_before_the_start_marker_proves_nothing_ran(self):
        for point in ("preflight", "inside-start"):
            with self.subTest(point=point):
                self.assertEqual(self.kill(point)["attempts"], [])

    def test_kill_around_the_launch_is_unknown(self):
        for point in ("before-effect", "after-effect", "before-receipt"):
            with self.subTest(point=point):
                self.assertEqual(self.kill(point)["attempts"][0]["reason"], "interrupted-launch")

    def test_kill_after_the_receipt(self):
        for point, state in (("notify", "active"), ("inside-complete", "active"), ("after-complete", "done")):
            with self.subTest(point=point):
                self.assertEqual(self.kill(point)["tasks"]["a"]["state"], state)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name, "o")
        self.s = build(self.path, spec())
        self.s._db.execute("PRAGMA busy_timeout=0")
        self.other = sqlite3.connect(self.path, isolation_level=None)

    def tearDown(self):
        self.other.close()
        self.s.close()
        self.tmp.cleanup()

    def test_locked_store_launches_nothing(self):
        self.other.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError):
            self.s.tick(lambda: 1001, {"run": lambda i: self.fail("launched")}, lambda i: True)

    def test_unwritable_receipt_becomes_unknown_and_is_not_repeated(self):
        calls = []

        def launch(info):
            calls.append(info["dispatch"])
            self.other.execute("BEGIN IMMEDIATE")
            return {"accepted": True, "handle": "h"}
        with self.assertRaises(sqlite3.OperationalError):
            self.s.tick(lambda: 1001, {"run": launch}, lambda i: True)
        self.other.execute("ROLLBACK")
        self.s.tick(lambda: 1001 + LAUNCH_GRACE, {"run": launch}, lambda i: True)
        self.assertEqual(self.s.status(1200)["attempts"][0]["state"], "unknown")
        self.assertEqual(len(calls), 1)

    def test_truncated_store_is_refused(self):
        self.s.close()
        self.other.close()
        data = self.path.read_bytes()
        self.path.write_bytes(data[:len(data) // 2])
        with self.assertRaises(ValueError):
            Store.open(self.path)


if __name__ == "__main__":
    unittest.main()
