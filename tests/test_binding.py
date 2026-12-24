"""Plan binding guard on real disposable gates with synthetic callbacks only."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from zeroth import availability, binding, team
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
STEPS = ["plan_review", "implement:s1", "final_review"]


class Binding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.store = self.root / "avail.db"
        availability.Availability.create(self.store).close()
        self.reg = str(self.root / "reg.db")
        binding.create(self.reg)

    def mk(self, name, task=TASK):
        ev, db = self.root / name, self.root / (name + ".db")
        ev.mkdir()
        g = gmod.Gate.create(db, team.plan(task, CAT), task, CAT)
        pid = g.plan_id
        g.close()
        calls = []

        def review(v):
            calls.append(v["step"])
            return {"approve": True, "checked": v["digest"]}

        def implement(v):
            calls.append(v["step"])
            return {"artifact": ART, "met": list(v["stage"]["dod"])}
        return {"id": name, "ledger": str(db), "plan_id": pid, "folder": str(ev), "task": task,
                "catalog": CAT, "failures": (), "preflight": lambda i: True, "review_plan": review,
                "implement": implement, "review_final": review}, calls

    def bind(self, item):
        binding.bind(self.reg, item["plan_id"], item["ledger"], item["folder"])

    def wake(self, items, now, reg=None):
        av = availability.Availability.open(self.store)  # reopen every wake
        try:
            return binding.wake(reg or self.reg, av, items, now, PROVIDERS, lambda p: True)
        finally:
            av.close()

    def steps(self, item):
        g = gmod.Gate.open(item["ledger"])
        try:
            return [r["step"] for r in g.status()["steps"]]
        finally:
            g.close()

    def test_only_bound_ledger_gets_callbacks(self):
        a, ca = self.mk("a")
        b, cb = self.mk("b")
        self.assertEqual(a["plan_id"], b["plan_id"])  # the reproduced duplicate-delivery shape
        self.bind(a)
        out = self.wake([a, b], 1)
        self.assertEqual((out["dispatched"], out["skipped"]),
                         (None, [("a", "conflicting plan"), ("b", "conflicting plan")]))
        for n in range(2, 8, 2):
            out = self.wake([b], n)
            self.assertEqual((out["dispatched"], out["skipped"]), (None, [("b", "binding mismatch")]))
            self.assertEqual(self.wake([a], n + 1)["dispatched"], "a")
        self.assertEqual((ca, cb, self.steps(b), os.listdir(b["folder"])), (STEPS, [], [], []))
        self.assertEqual(self.wake([a], 9)["skipped"], [("a", "closed")])

    def test_binding_conflicts(self):
        a, _ = self.mk("a")
        b, _ = self.mk("b")
        u, _ = self.mk("u", {**TASK, "budget_remaining": 99})
        self.bind(a)
        self.bind(a)  # idempotent
        bad = [(a["plan_id"], b["ledger"], b["folder"]), (u["plan_id"], u["ledger"], a["folder"]),
               (u["plan_id"], a["ledger"], u["folder"]), (u["plan_id"], b["ledger"], b["folder"]),
               (u["plan_id"].upper(), u["ledger"], u["folder"]), (u["plan_id"], "u.db", u["folder"]),
               (u["plan_id"], u["ledger"], u["ledger"]), (u["plan_id"], self.reg, u["folder"])]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(ValueError):
                binding.bind(self.reg, *args)
        g = gmod.Gate.open(u["ledger"])
        g.reserve("plan_review", g.steps[0][1], g.plan_id, None, u["task"], CAT, (), lambda i: True)
        g.close()
        with self.assertRaises(ValueError):
            self.bind(u)  # not pristine
        v, _ = self.mk("v", {**TASK, "budget_remaining": 98})
        Path(v["folder"], "stray").write_text("x")
        with self.assertRaises(ValueError):
            self.bind(v)  # existing evidence is never adopted
        db = sqlite3.connect(self.reg)
        self.addCleanup(db.close)
        for stmt in ("UPDATE binding SET folder='x'", "DELETE FROM binding"):
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute(stmt)
        with self.assertRaises(ValueError):
            binding.create(self.reg)

    def test_unrelated_plans_and_reasons(self):
        a, ca = self.mk("a")
        u, cu = self.mk("u", {**TASK, "budget_remaining": 99})
        x, cx = self.mk("x", {**TASK, "budget_remaining": 98})
        self.assertEqual(len({a["plan_id"], u["plan_id"], x["plan_id"]}), 3)
        self.bind(a)
        self.bind(u)
        out = self.wake([{**x, "id": "a"}, a], 1)  # a skipped entry never makes the other id unique
        self.assertEqual((out["dispatched"], out["skipped"]), (None, [("a", "duplicate id")] * 2))
        m = {**x, "id": "m", "gate": object()}
        outs = [self.wake([a, u, x, m], n) for n in range(2, 8)]
        self.assertEqual([o["dispatched"] for o in outs], ["a", "u"] * 3)
        self.assertEqual(outs[2]["skipped"], [("x", "unbound"), ("m", "malformed")])
        self.assertEqual((ca, cu, cx, os.listdir(x["folder"])), (STEPS, STEPS, [], []))

    def test_missing_registry_and_ledger(self):
        a, ca = self.mk("a")
        gone = str(self.root / "none.db")
        with self.assertRaises(ValueError):
            self.wake([a], 1, reg=gone)
        with self.assertRaises(ValueError):
            binding.bind(gone, a["plan_id"], a["ledger"], a["folder"])
        self.assertFalse(os.path.exists(gone))
        self.bind(a)
        os.rename(a["ledger"], a["ledger"] + ".moved")
        self.assertEqual(self.wake([a], 2)["skipped"], [("a", "missing")])
        os.rename(a["ledger"] + ".moved", a["ledger"])
        self.assertEqual(self.wake([a], 3)["dispatched"], "a")
        with self.assertRaises(ValueError):
            self.wake([a], 1)  # clock rollback still propagates
        self.assertEqual(ca, ["plan_review"])

    def test_evidence_folder_mismatch(self):
        a, ca = self.mk("a")
        other = self.root / "other"
        other.mkdir()
        self.bind(a)
        self.assertEqual(self.wake([{**a, "folder": str(other)}], 1)["skipped"], [("a", "binding mismatch")])
        swap = self.root / "swap"
        swap.mkdir()
        os.rmdir(a["folder"])
        swap.rename(a["folder"])
        if os.stat(a["folder"]).st_ino:
            self.assertEqual(self.wake([a], 2)["skipped"], [("a", "identity changed")])
        self.assertEqual((ca, os.listdir(other), os.listdir(a["folder"])), ([], [], []))


if __name__ == "__main__":
    unittest.main()
