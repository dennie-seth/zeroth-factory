"""Real process-boundary fault controls for supervised work. Stdlib only, spawn start method."""
import multiprocessing
import os
import tempfile
import unittest
from pathlib import Path

from zeroth import audit_gate, availability, binding, supervise, team
from zeroth import gate as gmod

CTX = multiprocessing.get_context("spawn")
WAIT = 30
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


def _callbacks(log, mode="plain", entered=None, release=None):
    live = [True, False] if mode == "held" else []

    def note(v):
        with open(log, "a", encoding="ascii") as f:  # independent append-only invocation count
            f.write(v["step"] + "\n")
        if mode == "exit":
            os._exit(7)
        if mode == "block" and v["step"] == "plan_review":
            entered.set()
            release.wait(WAIT)

    def review(v):
        note(v)
        return {"approve": True, "checked": v["digest"]}

    def implement(v):
        note(v)
        return {"artifact": ART, "met": list(v["stage"]["dod"])}
    return {"preflight": lambda i: live.pop(0) if live else True,
            "review_plan": review, "review_final": review, "implement": implement}


def _wake(db, ev, log, mode, q, entered=None, release=None):
    if mode == "reservation":
        def stop_before_write(path, obj):
            os._exit(10 if path.name == "00.reservation.json" else 11)
        supervise._write = stop_before_write
    if mode == "evidence":  # child-local patch: die after canonical evidence, before gate.record
        orig = supervise._write

        def write(path, obj):
            h = orig(path, obj)
            if Path(path).stem.isdigit():
                os._exit(8)
            return h
        supervise._write = write
    g = gmod.Gate.open(db)
    try:
        r = supervise.advance(g, ev, TASK, CAT, (), **_callbacks(log, mode, entered, release))
    finally:
        g.close()
    q.put((r["result"], r["reason"]))


def _bound_wake(reg, store, paths, log, mode, now):
    item = dict(paths, id="demo", task=TASK, catalog=CAT, failures=(), **_callbacks(log, mode))
    av = availability.Availability.open(store)
    try:
        return binding.wake(reg, av, [item], now, PROVIDERS, lambda _: True)
    finally:
        av.close()


def _defer(path):
    availability.Availability.open(path).defer("prov", 100, 10)
    os._exit(9)  # abrupt exit after commit; the cooldown must still be durable


class SupervisedProcess(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db, self.ev, self.log = self.root / "g.db", self.root / "ev", self.root / "calls.log"
        self.ev.mkdir()
        g = gmod.Gate.create(self.db, team.plan(TASK, CAT), TASK, CAT)
        self.pid = g.plan_id
        g.close()
        self.procs = []
        self.addCleanup(self.reap)

    def reap(self):
        for p in self.procs:
            if p.is_alive():
                p.terminate()
            p.join(WAIT)

    def start(self, target, *args):
        p = CTX.Process(target=target, args=args, daemon=True)
        self.procs.append(p)
        p.start()
        return p

    def finish(self, p, code=0):
        p.join(WAIT)
        self.assertFalse(p.is_alive())
        self.assertEqual(p.exitcode, code)

    def run_wake(self, mode="plain", code=0):
        q = CTX.Queue()
        p = self.start(_wake, self.db, self.ev, self.log, mode, q)
        out = q.get(timeout=WAIT) if code == 0 else None
        self.finish(p, code)
        return out

    def calls(self):
        return self.log.read_text(encoding="ascii").split() if self.log.exists() else []

    def audit(self, now=50):
        return audit_gate.inspect_run(self.db, self.ev, self.pid, 100, now)

    def test_bound_restart_after_callback_exit_never_replays(self):
        reg, store = self.root / "registry.db", self.root / "availability.db"
        binding.create(reg)
        availability.Availability.create(store).close()
        paths = dict(plan_id=self.pid, ledger=os.path.realpath(self.db),
                     folder=os.path.realpath(self.ev))
        binding.bind(reg, **paths)
        self.finish(self.start(_bound_wake, reg, store, paths, self.log, "exit", 1), 7)
        self.assertEqual(self.calls(), ["plan_review"])
        for now in (2, 3):
            binding.bind(reg, **paths)
            result = _bound_wake(reg, store, paths, self.log, "plain", now)
            self.assertIsNone(result["dispatched"])
            self.assertEqual(result["skipped"], [("demo", "started")])
        self.assertEqual(self.calls(), ["plan_review"])

    def test_concurrent_wakes_overlap_and_restart_never_duplicate(self):
        entered, release, q = CTX.Event(), CTX.Event(), CTX.Queue()
        first = self.start(_wake, self.db, self.ev, self.log, "block", q, entered, release)
        self.assertTrue(entered.wait(WAIT))
        result, reason = self.run_wake()  # second wake returns while first is inside its callback
        self.assertEqual(result, "blocked")
        self.assertIn("started", reason)
        self.assertTrue(first.is_alive())
        self.assertEqual(self.audit()["status"], "stalled")
        release.set()
        self.assertEqual(q.get(timeout=WAIT)[0], "ok")
        self.finish(first)
        self.assertEqual([self.run_wake()[0] for _ in range(3)], ["ok", "ok", "done"])
        self.assertEqual(self.calls(), ["plan_review", "implement:s1", "final_review"])
        self.assertEqual(self.audit()["status"], "delivered")

    def test_crash_after_cost_reservation_before_file_holds_budget(self):
        self.run_wake("reservation", code=10)
        before = self.audit()
        self.assertEqual((before["status"], before["committed"]), ("fault", 1))
        self.assertEqual(self.run_wake()[0], "blocked")
        self.assertEqual((self.audit(), self.calls()), (before, []))

    def test_abrupt_exit_inside_callback_stalls_without_replay(self):
        self.run_wake("exit", code=7)
        self.assertEqual(self.audit()["status"], "stalled")
        self.assertEqual([self.run_wake()[0] for _ in range(2)], ["blocked", "blocked"])
        s = self.audit(now=200)
        self.assertEqual((s["status"], s["deadline"]), ("stalled", "overdue"))
        self.assertEqual(self.calls(), ["plan_review"])

    def test_abrupt_exit_after_evidence_before_ledger_is_not_replayed(self):
        self.run_wake("evidence", code=8)
        self.assertTrue((self.ev / "00.json").exists())
        self.assertEqual(self.audit()["status"], "stalled")
        self.assertEqual(self.run_wake()[0], "blocked")
        self.assertEqual(self.audit(now=200)["status"], "stalled")
        self.assertEqual(self.calls(), ["plan_review"])

    def test_audit_statuses_across_processes(self):
        s = self.audit()
        self.assertEqual((s["status"], s["deadline"]), ("in_progress", "pending"))
        self.assertEqual(self.audit(now=200)["deadline"], "overdue")
        self.assertEqual(self.run_wake("held")[0], "held")
        self.assertEqual((self.audit()["status"], self.calls()), ("held", []))
        self.assertEqual([self.run_wake()[0] for _ in range(3)], ["ok", "ok", "ok"])
        self.assertEqual(self.audit()["status"], "delivered")
        (self.ev / "02.json").unlink()
        self.assertEqual(self.audit()["status"], "fault")

    def test_durable_cooldown_pause_and_fresh_wake_after_reset(self):
        store = self.root / "avail.db"
        availability.Availability.create(store).close()
        self.finish(self.start(_defer, store), 9)
        av = availability.Availability.open(store)
        self.addCleanup(av.close)
        g = gmod.Gate.open(self.db)
        self.addCleanup(g.close)
        item = {"id": "r1", "gate": g, "folder": self.ev, "task": TASK, "catalog": CAT,
                "failures": (), **_callbacks(self.log)}

        def probe(p):
            return True
        out = availability.wake(av, [item], 50, PROVIDERS, probe)
        self.assertEqual((out["dispatched"], out["skipped"], self.calls()), (None, [("r1", "waiting")], []))
        out = availability.wake(av, [item], 100, PROVIDERS, probe)
        self.assertEqual((out["dispatched"], out["state"]["result"]), ("r1", "ok"))
        g.pause()
        out = availability.wake(av, [item], 101, PROVIDERS, probe)
        self.assertEqual((out["dispatched"], out["skipped"]), (None, [("r1", "paused")]))
        self.assertEqual(self.calls(), ["plan_review"])
        with self.assertRaises(ValueError):
            av.observe(99)

    def test_stale_revision_and_missing_review_evidence_never_charge(self):
        g = gmod.Gate.open(self.db)
        self.addCleanup(g.close)
        cbs = _callbacks(self.log)
        with self.assertRaises(ValueError):
            supervise.advance(g, self.ev, {**TASK, "revision": "c" * 40}, CAT, (), **cbs)
        self.assertEqual(list(self.ev.iterdir()), [])
        r = supervise.advance(g, self.ev, TASK, CAT, (), **{**cbs, "review_plan": lambda v: None})
        self.assertEqual((r["result"], r["reason"]), ("unknown", "malformed review"))
        self.assertEqual(self.audit()["status"], "unknown")
        self.assertEqual(supervise.advance(g, self.ev, TASK, CAT, (), **cbs)["result"], "blocked")
        self.assertEqual(self.run_wake()[0], "blocked")
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
