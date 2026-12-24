import json
import tempfile
import unittest
from pathlib import Path

from zeroth import gate as gmod
from zeroth import supervise, team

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


class Supervise(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db, self.ev = Path(tmp.name) / "g.db", Path(tmp.name) / "ev"
        self.ev.mkdir()
        gmod.Gate.create(self.db, team.plan(TASK, CAT), TASK, CAT).close()
        self.calls, self.views, self.live = [], [], []

    def review(self, v):
        self.calls.append(v["step"])
        self.views.append(v)
        return {"approve": True, "checked": v["digest"]}

    def impl(self, v):
        self.calls.append(v["step"])
        return {"artifact": ART, "met": list(v["stage"]["dod"])}

    def go(self, **cb):
        g = gmod.Gate.open(self.db)  # a fresh handle each time simulates a restart
        try:
            args = {"preflight": lambda i: self.live.pop(0) if self.live else True,
                    "review_plan": self.review, "implement": self.impl,
                    "review_final": self.review, **cb}
            return supervise.advance(g, self.ev, TASK, CAT, (), **args)
        finally:
            g.close()

    def test_happy_path_across_restarts(self):
        self.assertEqual([self.go()["result"] for _ in range(3)], ["ok", "ok", "ok"])
        last = self.go()
        self.assertEqual((last["result"], last["gate"]["state"]), ("done", "done"))
        self.assertEqual(self.calls, ["plan_review", "implement:s1", "final_review"])
        recs = self.views[-1]["records"]
        self.assertEqual([r["step"] for r in recs], ["plan_review", "implement:s1"])
        self.assertEqual(recs[1]["actual"]["artifact"], ART)
        ev = json.loads((self.ev / "01.json").read_bytes())
        self.assertEqual(ev["expected"], ev["actual"]["met"])
        self.assertEqual(last["gate"]["steps"][1]["evidence"], team.digest(ev))

    def test_unmet_dod_fails_and_callback_mutation_is_ignored(self):
        self.go()

        def lazy(v):
            v["stage"]["dod"].clear()  # mutating its own copy must not change the expectation
            return {"artifact": ART, "met": ["docs"]}
        s = self.go(implement=lazy)
        self.assertEqual((s["result"], s["gate"]["state"]), ("failed", "failed"))
        ev = json.loads((self.ev / "01.json").read_bytes())
        self.assertEqual((ev["expected"], ev["actual"]["met"]), (["docs", "tests pass"], ["docs"]))
        self.assertEqual(self.go()["result"], "failed")

    def test_stale_approval_is_unknown_and_blocks(self):
        s = self.go(review_plan=lambda v: {"approve": True, "checked": "c" * 64})
        self.assertEqual((s["result"], s["reason"]), ("unknown", "stale or unbound approval"))
        self.assertEqual(s["gate"]["steps"][0]["status"], "unknown")
        self.assertEqual(self.go()["result"], "blocked")
        self.assertEqual(self.calls, [])

    def test_non_boolean_is_malformed_and_false_is_definitive_rejection(self):
        s = self.go(review_plan=lambda v: {"approve": 1, "checked": v["digest"]})
        self.assertEqual((s["result"], s["reason"]), ("unknown", "malformed review"))
        self.setUp()
        s = self.go(review_plan=lambda v: {"approve": False, "checked": v["digest"]})
        self.assertEqual((s["result"], s["gate"]["state"]), ("rejected", "rejected"))

    def test_pause_and_unavailability_hold_without_work(self):
        g = gmod.Gate.open(self.db)
        g.pause()
        self.assertEqual(self.go()["result"], "blocked")
        g.resume()
        self.live = [True, False]  # available at reserve, gone right before the work
        s = self.go()
        self.assertEqual((s["result"], s["gate"]["steps"][0]["status"]), ("held", "reserved"))
        self.assertTrue((self.ev / "00.reservation.json").exists())
        g.pause()
        self.assertEqual(self.go()["result"], "held")
        g.resume()
        g.close()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.go()["result"], "ok")
        self.assertEqual(self.calls, ["plan_review"])

    def test_callback_exception_preserves_unknown_without_retry(self):
        self.go()

        def boom(v):
            self.calls.append("boom")
            raise RuntimeError("synthetic crash")
        s = self.go(implement=boom)
        self.assertEqual((s["result"], s["reason"]), ("unknown", "callback raised RuntimeError"))
        self.assertEqual(s["gate"]["steps"][1]["status"], "unknown")
        self.assertEqual(self.go(implement=boom)["result"], "blocked")
        self.assertEqual(self.calls, ["plan_review", "boom"])

    def test_evidence_drift_blocks_resume(self):
        self.go()
        p = self.ev / "00.json"
        p.write_bytes(p.read_bytes().replace(b'"approve":true', b'"approve":false'))
        s = self.go()
        self.assertEqual(s["result"], "blocked")
        self.assertIn("drift", s["reason"])
        p.unlink()
        self.assertEqual(self.go()["result"], "blocked")
        self.assertEqual(self.calls, ["plan_review"])

    def test_duplicates_never_run_callbacks(self):
        g = gmod.Gate.open(self.db)
        g.reserve("plan_review", g.steps[0][1], g.plan_id, None, TASK, CAT, (), lambda i: True)
        g.close()
        s = self.go()
        self.assertEqual(s["result"], "blocked")
        self.assertIn("foreign", s["reason"])
        self.setUp()
        self.live = [True, False]
        self.go()
        pend = json.loads((self.ev / "00.reservation.json").read_bytes())
        g = gmod.Gate.open(self.db)
        base = {"v": 1, "plan_id": g.plan_id, "seq": 0, "step": "plan_review",
                "actor": g.steps[0][1], "reservation": pend["reservation"], "prior": None}
        g.close()
        (self.ev / "00.started.json").write_bytes(supervise._canon(base))  # crash mid-callback
        s = self.go()
        self.assertEqual((s["result"], s["reason"]), ("blocked", "started; reconcile independently"))
        self.assertEqual(self.calls, [])

    def test_no_second_settlement_while_callback_active(self):
        def overlap(v):
            self.assertEqual(self.go()["result"], "blocked")
            self.assertFalse((self.ev/"00.json").exists())
            return self.review(v)
        self.assertEqual(self.go(review_plan=overlap)["result"], "ok")
        self.assertEqual(self.calls, ["plan_review"])

    def test_changed_reservation_does_not_call_worker(self):
        self.live = [True, False]
        self.go()
        (self.ev/"00.reservation.json").write_bytes(
            supervise._canon(dict(step="plan_review", reservation="a"*64)))
        self.assertEqual(self.go()["result"], "blocked")
        self.assertFalse(self.calls)

    def test_completed_run_rechecks_evidence(self):
        for _ in range(3):
            self.go()
        (self.ev/"02.json").write_bytes(b"{}")
        self.assertEqual(self.go()["result"], "blocked")

    def test_preflight_failure_before_reservation(self):
        def unavailable(_):
            raise TimeoutError()
        s = self.go(preflight=unavailable)
        self.assertEqual(s["result"], "blocked")
        self.assertEqual(s["gate"]["committed"], 0)
        self.assertFalse(self.calls)

    def test_trusted_inputs_are_revalidated(self):
        g = gmod.Gate.open(self.db)
        self.addCleanup(g.close)
        cbs = [lambda v: True] * 4
        with self.assertRaises(ValueError):
            supervise.advance(g, self.ev, {**TASK, "goal": "edited"}, CAT, (), *cbs)
        with self.assertRaises(ValueError):
            supervise.advance(g, self.ev / "missing", TASK, CAT, (), *cbs)


if __name__ == "__main__":
    unittest.main()
