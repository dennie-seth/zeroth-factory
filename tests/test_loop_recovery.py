"""Wake fairness and unknown-settlement controls on real gates with disposable local files."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from zeroth import availability, supervise, team
from zeroth import gate as gmod

TASK = {"project": "demo", "id": "t1", "revision": "a" * 40, "goal": "synthetic goal",
        "stages": [{"id": "s1", "dod": ["docs", "tests pass"], "caps": ["write"]}],
        "allowed_caps": ["write"], "budget_remaining": 100, "attempt_cap": 3,
        "escalation_threshold": 2, "base_tier": 1}
CAT = [{"id": "impl", "actor": "A", "role": "implementer", "model": "m1", "tier": 1, "cost": 10,
        "caps": ["write"], "access": "write"},
       {"id": "rev1", "actor": "B", "role": "reviewer", "model": "m2", "tier": 1, "cost": 1,
        "caps": [], "access": "read"},
       {"id": "rev2", "actor": "C", "role": "reviewer", "model": "m3", "tier": 1, "cost": 1,
        "caps": [], "access": "read"}]
ART = "b" * 64
PROVIDERS = {("A", "m1"): "prov", ("B", "m2"): "prov", ("C", "m3"): "prov"}


class LoopRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "avail.db"
        availability.Availability.create(self.store).close()

    def mk(self, name, preflight=None, task=TASK):
        ev = self.root / name
        ev.mkdir()
        g = gmod.Gate.create(self.root / (name + ".db"), team.plan(TASK, CAT), TASK, CAT)
        self.addCleanup(g.close)
        calls = []

        def review(v):
            calls.append(v["step"])
            return {"approve": True, "checked": v["digest"]}

        def implement(v):
            calls.append(v["step"])
            return {"artifact": ART, "met": list(v["stage"]["dod"])}
        return {"id": name, "gate": g, "folder": ev, "task": task, "catalog": CAT, "failures": (),
                "preflight": preflight or (lambda i: True), "review_plan": review,
                "implement": implement, "review_final": review}, calls

    def wake(self, items, now, probe=lambda p: True, store=None):
        av = availability.Availability.open(store or self.store)  # reopen every wake
        try:
            return availability.wake(av, items, now, PROVIDERS, probe)
        finally:
            av.close()

    def test_unknown_settlement_never_reaches_final_review(self):
        for out in ("ok", "failed"):
            with self.subTest(out=out):
                item, calls = self.mk("u" + out)
                item["implement"] = lambda v, c=calls: c.append(v["step"])
                g, ev = item["gate"], item["folder"]
                args = (g, ev, TASK, CAT, (), item["preflight"], item["review_plan"],
                        item["implement"], item["review_final"])
                self.assertEqual(supervise.advance(*args)["result"], "ok")
                self.assertEqual(supervise.advance(*args)["result"], "unknown")
                row = g.status()["steps"][1]
                res = json.loads((ev / "01.reservation.json").read_text())["reservation"]
                g.record(row["step"], "A", g.plan_id, res, out, row["unknown_evidence"])
                files = sorted(p.name for p in ev.iterdir())
                for _ in range(2):
                    r = supervise.advance(*args)
                    self.assertEqual(r["result"], "blocked")
                    self.assertIn("unknown outcome", r["reason"])
                self.assertEqual(calls, ["plan_review", "implement:s1"])
                self.assertEqual(sorted(p.name for p in ev.iterdir()), files)
                self.assertEqual(g.status()["state"], "open" if out == "ok" else "failed")

    def test_stale_item_skipped_before_probe(self):
        a, ca = self.mk("a", task={**TASK, "revision": "c" * 40})
        b, cb = self.mk("b")
        probes = []

        def probe(p):
            probes.append(p)
            return True
        out = self.wake([a], 1, probe)
        self.assertEqual((out["dispatched"], out["skipped"], probes), (None, [("a", "stale")], []))
        for n in (2, 3):
            out = self.wake([a, b], n, probe)
            self.assertEqual((out["dispatched"], out["state"]["result"]), ("b", "ok"))
            self.assertIn(("a", "stale"), out["skipped"])
        self.assertEqual((ca, cb, list(a["folder"].iterdir())), ([], ["plan_review", "implement:s1"], []))

    def test_blocked_and_missing_reservation_do_not_starve(self):
        a, ca = self.mk("a", preflight=lambda i: False)
        m, cm = self.mk("m")
        m["gate"].reserve("plan_review", "B", m["gate"].plan_id, None, TASK, CAT, (), lambda i: True)
        c, cc = self.mk("c")
        outs = [self.wake([a, m, c], n) for n in range(1, 7)]
        self.assertEqual([(o["dispatched"], o["state"]["result"]) for o in outs],
                         [("a", "blocked"), ("m", "blocked"), ("c", "ok")] * 2)
        self.assertEqual((ca, cm, cc), ([], [], ["plan_review", "implement:s1"]))
        self.assertEqual(m["gate"].status()["steps"][0]["status"], "reserved")

    def test_held_item_rotates_without_extra_preflight(self):
        seen = []

        def flaky(i):
            seen.append(i["step"])
            return len(seen) == 1
        a, ca = self.mk("a", preflight=flaky)
        b, cb = self.mk("b")
        outs = [self.wake([a, b], n) for n in range(1, 5)]
        self.assertEqual([(o["dispatched"], o["state"]["result"]) for o in outs],
                         [("a", "held"), ("b", "ok"), ("a", "held"), ("b", "ok")])
        self.assertEqual((ca, cb, len(seen)), ([], ["plan_review", "implement:s1"], 3))

    def test_old_store_bad_and_duplicate_ids(self):
        old = self.root / "old.db"
        db = sqlite3.connect(old)
        db.executescript("CREATE TABLE clock(id INTEGER PRIMARY KEY CHECK(id=1), high INTEGER NOT NULL);"
                         "CREATE TABLE cooldown(provider TEXT PRIMARY KEY, deadline INTEGER NOT NULL);"
                         "INSERT INTO clock VALUES(1,0);")
        db.close()
        a, ca = self.mk("a")
        b, cb = self.mk("b")
        out = self.wake(["junk", {"id": " a"}, a, {**b, "id": "a"}, b], 1, store=old)
        self.assertEqual(out["dispatched"], "b")
        self.assertEqual(out["skipped"], [(None, "unknown"), (" a", "unknown"),
                                          ("a", "duplicate id"), ("a", "duplicate id")])
        self.assertEqual((ca, cb), ([], ["plan_review"]))
        av = availability.Availability.open(old)
        self.addCleanup(av.close)
        self.assertEqual(av.cursor(), "b")
        with self.assertRaises(ValueError):
            av.mark(" bad")


if __name__ == "__main__":
    unittest.main()
