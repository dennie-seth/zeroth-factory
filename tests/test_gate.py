import os
import sqlite3
import tempfile
import threading
import unittest

from zeroth import team
from zeroth.gate import Gate

EV = "e" * 64


def OK(info):
    return True


def task(budget=100, rev="a" * 40):
    return {"project": "p", "id": "t1", "revision": rev, "goal": "ship",
            "stages": [{"id": s, "dod": ["tests pass"], "caps": ["edit"]} for s in ("s1", "s2")],
            "allowed_caps": ["edit"], "budget_remaining": budget, "attempt_cap": 3,
            "escalation_threshold": 2, "base_tier": 1}


def entry(eid, actor, role, cost):
    return {"id": eid, "actor": actor, "role": role, "model": "m", "tier": 1, "cost": cost,
            "caps": ["edit"] if role == "implementer" else [], "access": team.ROLES[role]}


CAT = [entry("r1", "alice", "reviewer", 5), entry("r2", "bob", "reviewer", 6),
       entry("i1", "carol", "implementer", 10)]


class GateTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir, self.path = d.name, os.path.join(d.name, "gate.db")
        self.task = task()
        self.plan = team.plan(self.task, CAT)
        self.g = Gate.create(self.path, self.plan, self.task, CAT)
        self.addCleanup(self.g.close)

    def actor(self, step):
        return {s: a for s, a, _ in self.g.steps}[step]

    def res(self, step, prior=None, g=None, t=None, pre=OK):
        g = g or self.g
        return g.reserve(step, self.actor(step), g.plan_id, prior, t or self.task, CAT, (), pre)

    def rec(self, step, r, outcome="ok", decision=None, g=None):
        g = g or self.g
        return g.record(step, self.actor(step), g.plan_id, r, outcome, EV, decision)

    def step(self, step, prior=None, decision=None):
        return self.rec(step, self.res(step, prior), decision=decision)

    def test_happy_path(self):
        self.assertEqual([s for s, _, _ in self.g.steps],
                         ["plan_review", "implement:s1", "implement:s2", "final_review"])
        r = self.step("plan_review", decision="approve")
        r = self.step("implement:s2", self.step("implement:s1", r))
        r = self.step("final_review", r, "approve")
        st = self.g.status()
        self.assertEqual((st["state"], st["committed"]), ("done", self.plan["total_cost"]))
        with self.assertRaisesRegex(ValueError, "done"):
            self.res("final_review", r)

    def test_wrong_approval_and_receipts(self):
        with self.assertRaisesRegex(ValueError, "actor"):
            self.g.reserve("plan_review", "carol", self.g.plan_id, None, self.task, CAT, (), OK)
        with self.assertRaisesRegex(ValueError, "digest"):
            self.g.reserve("plan_review", "alice", "0" * 64, None, self.task, CAT, (), OK)
        with self.assertRaisesRegex(ValueError, "stage id"):
            self.g.reserve("implement:s9", "carol", self.g.plan_id, None, self.task, CAT, (), OK)
        with self.assertRaises(ValueError):
            self.res("implement:s1")
        r = self.res("plan_review")
        for bad in ("", "E" * 64, "x", None):
            with self.assertRaises(ValueError):
                self.g.record("plan_review", "alice", self.g.plan_id, r, "ok", bad, "approve")
        with self.assertRaises(ValueError):
            self.rec("plan_review", r)  # verdict missing
        with self.assertRaisesRegex(ValueError, "altered"):
            self.rec("plan_review", "f" * 64, decision="approve")
        a = self.rec("plan_review", r, decision="approve")
        with self.assertRaisesRegex(ValueError, "prior receipt"):
            self.res("implement:s1", "0" * 64)
        with self.assertRaises(ValueError):
            self.res("implement:s2", a)
        r1 = self.res("implement:s1", a)
        with self.assertRaises(ValueError):
            self.rec("implement:s1", r1, decision="approve")

    def test_reject_ends_run(self):
        r = self.step("plan_review", decision="reject")
        with self.assertRaisesRegex(ValueError, "rejected"):
            self.res("implement:s1", r)

    def test_stale_plans_and_paths(self):
        with self.assertRaisesRegex(ValueError, "exists"):
            Gate.create(self.path, self.plan, self.task, CAT)
        other = os.path.join(self.dir, "b.db")
        with self.assertRaisesRegex(ValueError, "stale"):
            Gate.create(other, dict(self.plan, total_cost=1), self.task, CAT)
        with self.assertRaises(ValueError):
            Gate.open(other)
        self.assertFalse(os.path.exists(other))
        for t in (task(rev="b" * 40), task(budget=99)):
            with self.assertRaisesRegex(ValueError, "stale"):
                self.res("plan_review", t=t)
        fail = [{"attempt_id": "x", "task_digest": team.task_digest(self.task), "stage_id": "s1",
                 "error_class": "E", "artifact_hash": "0" * 64, "tier": 1}]
        with self.assertRaisesRegex(ValueError, "stale"):
            self.g.reserve("plan_review", "alice", self.g.plan_id, None, self.task, CAT, fail, OK)
        for pre in (lambda i: False, lambda i: "yes"):
            with self.assertRaisesRegex(ValueError, "preflight"):
                self.res("plan_review", pre=pre)
        self.assertEqual(self.g.status()["steps"], [])

    def test_repeated_calls(self):
        r = self.res("plan_review")
        with self.assertRaises(ValueError):
            self.res("plan_review")
        self.rec("plan_review", r, decision="approve")
        with self.assertRaisesRegex(ValueError, "already"):
            self.rec("plan_review", r, decision="approve")

    def test_pause_persists_across_restart(self):
        r = self.res("plan_review")
        self.g.pause()
        self.g.close()
        g = Gate.open(self.path)
        self.addCleanup(g.close)
        self.assertTrue(g.status()["paused"])
        a = self.rec("plan_review", r, decision="approve", g=g)
        with self.assertRaisesRegex(ValueError, "paused"):
            self.res("implement:s1", a, g=g)
        g.resume()
        self.res("implement:s1", a, g=g)
        self.assertEqual(len(g.status()["steps"]), 2)

    def test_unknown_blocks_until_settled(self):
        r = self.res("plan_review")
        self.assertIsNone(self.rec("plan_review", r, "unknown"))
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.res("implement:s1")
        self.assertEqual(self.g.status()["committed"], self.plan["allocation"]["plan_review"]["cost"])
        with self.assertRaises(ValueError):
            self.rec("plan_review", r, "unknown")
        with self.assertRaisesRegex(ValueError, "altered"):
            self.rec("plan_review", "0" * 64, decision="approve")
        a = self.rec("plan_review", r, decision="approve")
        self.res("implement:s1", a)

    def test_cross_run_reservation_rejected(self):
        other = Gate.create(os.path.join(self.dir, "other.db"), self.plan, self.task, CAT)
        self.addCleanup(other.close)
        r = self.res("plan_review")
        second = self.res("plan_review", g=other)
        self.assertNotEqual(r, second)
        with self.assertRaisesRegex(ValueError, "altered"):
            self.rec("plan_review", r, decision="approve", g=other)
        self.assertEqual(other.status()["steps"][0]["status"], "reserved")

    def test_unknown_evidence_survives_settlement(self):
        r = self.res("plan_review")
        self.rec("plan_review", r, "unknown")
        receipt = self.g.record("plan_review", self.actor("plan_review"), self.g.plan_id,
                                r, "failed", "d" * 64)
        self.g.close()
        reopened = Gate.open(self.path)
        self.addCleanup(reopened.close)
        status = reopened.status()
        self.assertEqual(status["state"], "failed")
        row = status["steps"][0]
        self.assertEqual(row["receipt"], receipt)
        self.assertEqual(row["unknown_evidence"], EV)
        self.assertEqual(row["evidence"], "d" * 64)
        with self.assertRaisesRegex(ValueError, "failed"):
            self.res("implement:s1", receipt, g=reopened)

    def test_budget_ceiling(self):
        r1 = self.step("implement:s1", self.step("plan_review", decision="approve"))
        db = sqlite3.connect(self.path)
        db.execute("UPDATE meta SET budget=20")  # lowered trusted ceiling; 15 already committed
        db.commit()
        db.close()
        with self.assertRaisesRegex(ValueError, "budget"):
            self.res("implement:s2", r1)

    def test_concurrent_reservations(self):
        barrier, out = threading.Barrier(8), []

        def worker():
            g = Gate.open(self.path)
            try:
                barrier.wait(timeout=10)
                out.append(self.res("plan_review", g=g))
            except (ValueError, sqlite3.OperationalError) as e:
                out.append(e)
            finally:
                g.close()

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(isinstance(x, str) for x in out), 1)
        self.assertEqual(len(self.g.status()["steps"]), 1)


if __name__ == "__main__":
    unittest.main()
