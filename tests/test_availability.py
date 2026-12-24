"""Tests for zeroth.availability using disposable stores, fake gates and explicit fake time."""
import tempfile
import unittest
from pathlib import Path

from zeroth.availability import Availability, wake


class FakeGate:
    def __init__(self, actors, paused=False, state="open", rows=()):
        self.steps = tuple((f"s{i}", a, 1) for i, a in enumerate(actors))
        self.plan = {"allocation": {step: {"actor": a, "model": "m"} for step, a, _ in self.steps}}
        self.paused, self.state, self.rows = paused, state, list(rows)

    def status(self):
        return {"paused": self.paused, "state": self.state, "steps": [dict(r) for r in self.rows]}


class FakeAdvance:
    """Stands in for supervise.advance. It consults preflight twice: at reserve and before start."""
    def __init__(self):
        self.calls = []

    def __call__(self, gate, folder, task, catalog, failures, preflight, rp, im, rf):
        idx = len(gate.rows)
        info = {"step": gate.steps[idx][0], "actor": gate.steps[idx][1], "cost": 1}
        result = "ok" if preflight(info) and preflight(info) else "held"
        self.calls.append((gate, result))
        return {"result": result}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.av = Availability.create(self.root / "avail.db")
        self.adv, self.map = FakeAdvance(), {("claude", "m"): "anthropic", ("gpt", "m"): "openai"}

    def tearDown(self):
        self.av.close()
        self.tmp.cleanup()

    def item(self, iid, actor, **kw):
        (self.root / iid).mkdir()
        ok = lambda *_: True  # noqa: E731
        return {"id": iid, "gate": FakeGate([actor], **kw), "folder": self.root / iid, "task": {},
                "catalog": {}, "failures": (), "preflight": ok, "review_plan": ok, "implement": ok,
                "review_final": ok}

    def wake(self, items, now, probe=lambda p: True):
        return wake(self.av, items, now, self.map, probe, advance=self.adv)


class StoreTests(Base):
    def test_reopen_keeps_deadline_and_open_refuses_missing(self):
        self.assertEqual(self.av.defer("openai", 200, 100), 200)
        self.av.close()
        self.av = Availability.open(self.root / "avail.db")
        self.assertTrue(self.av.waiting("openai", 199))
        self.assertFalse(self.av.waiting("openai", 200))
        with self.assertRaises(ValueError):
            Availability.open(self.root / "missing.db")
        self.assertFalse((self.root / "missing.db").exists())
        with self.assertRaises(ValueError):
            Availability.create(self.root / "avail.db")

    def test_defer_only_explicit_future_ints_and_never_shortens(self):
        for bad in (100, 99, 150.0, True, None, "200"):
            with self.assertRaises(ValueError):
                self.av.defer("openai", bad, 100)
        with self.assertRaises(ValueError):
            self.av.defer("", 200, 100)
        self.assertEqual(self.av.defer("openai", 300, 100), 300)
        self.assertEqual(self.av.defer("openai", 250, 101), 300)
        self.assertTrue(self.av.waiting("openai", 299))

    def test_clock_rollback_refused_across_reopen(self):
        self.av.observe(500)
        self.av.close()
        self.av = Availability.open(self.root / "avail.db")
        for call in (lambda: self.av.observe(499), lambda: self.av.defer("openai", 900, 499),
                     lambda: self.av.waiting("openai", 499), lambda: self.wake([], 499)):
            with self.assertRaises(ValueError):
                call()
        self.av.observe(500)


class WakeTests(Base):
    def test_waiting_provider_does_not_block_unrelated_job(self):
        self.av.defer("openai", 200, 100)
        a, b, c = self.item("a", "gpt"), self.item("b", "claude"), self.item("c", "claude")
        out = self.wake([a, b, c], 150)
        self.assertEqual((out["dispatched"], out["skipped"]), ("b", [("a", "waiting")]))
        self.assertEqual(self.adv.calls, [(b["gate"], "ok")])

    def test_skips_paused_closed_unknown_started_blocked_unmapped(self):
        items = [self.item("p", "claude", paused=True), self.item("x", "claude", state="done"),
                 self.item("u", "claude", rows=[{"status": "unknown"}]), self.item("s", "claude"),
                 self.item("k", "claude"), self.item("m", "llama"), {"id": "junk"}]
        (items[3]["folder"] / "00.started.json").write_text("{}")
        items[4]["blocked"] = True
        out = self.wake(items, 100)
        self.assertIsNone(out["dispatched"])
        self.assertEqual([r for _, r in out["skipped"]], ["paused", "closed", "unknown outcome",
                                                          "started", "blocked", "unmapped", "unknown"])
        self.assertEqual(self.adv.calls, [])

    def test_negative_probe_error_and_nonboolean_fail_closed(self):
        def boom(p):
            raise RuntimeError("probe down")
        it = self.item("a", "claude")
        for probe in (lambda p: False, boom, lambda p: 1, lambda p: "yes", lambda p: None):
            self.assertIsNone(self.wake([it], 100, probe)["dispatched"])
        self.assertEqual(self.adv.calls, [])

    def test_passed_reset_still_requires_probe_then_later_available(self):
        self.av.defer("anthropic", 200, 100)
        it = self.item("a", "claude")
        self.assertEqual(self.wake([it], 199)["skipped"], [("a", "waiting")])
        self.assertEqual(self.wake([it], 200, lambda p: False)["skipped"], [("a", "probe refused")])
        self.assertEqual(self.wake([it], 200)["dispatched"], "a")
        self.assertEqual(len(self.adv.calls), 1)

    def test_at_most_one_advance_per_wake(self):
        self.assertEqual(self.wake([self.item("a", "claude"), self.item("b", "gpt")], 100)["dispatched"], "a")
        self.assertEqual(len(self.adv.calls), 1)

    def test_last_probe_records_wait(self):
        calls = []

        def probe(provider):
            calls.append(provider)
            if len(calls) == 3:
                self.av.defer(provider, 200, 100)
            return True

        result = self.wake([self.item("late", "claude")], 100, probe)
        self.assertEqual(result["state"]["result"], "held")

    def test_actor_alone_cannot_authorize_other_model(self):
        item = self.item("new-model", "claude")
        item["gate"].plan["allocation"]["s0"]["model"] = "other"
        self.assertIsNone(self.wake([item], 100)["dispatched"])

    def test_pause_or_new_cooldown_during_advance_holds(self):
        for effect in ("pause", "defer"):
            it, n = self.item(effect, "claude"), []

            def probe(p, it=it, n=n, effect=effect):
                n.append(p)
                if len(n) == 2 and effect == "pause":
                    it["gate"].paused = True
                elif len(n) == 2:
                    self.av.defer("anthropic", 900, 100)
                return True
            self.assertEqual(self.wake([it], 100, probe)["state"], {"result": "held"})
        self.assertEqual([r for _, r in self.adv.calls], ["held", "held"])


class IntegrationTests(Base):
    def test_actual_gate_and_advance_wait_restart_then_review(self):
        from zeroth.gate import Gate
        from zeroth.team import plan, ROLES
        task = dict(project="test", id="one", revision="a"*40, goal="check",
                    stages=[dict(id="s", dod=["seen"], caps=["edit"])],
                    allowed_caps=["edit"], budget_remaining=3, attempt_cap=1,
                    escalation_threshold=1, base_tier=1)
        actors = (("a", "reviewer"), ("b", "implementer"), ("c", "reviewer"))
        catalog = [dict(id=a, actor=a, role=r, model="m", tier=1, cost=1,
                        caps=["edit"] if a == "b" else [], access=ROLES[r]) for a, r in actors]
        routes = {(a, "m"): a for a, _ in actors}
        calls = []

        def review(view):
            calls.append(view["step"])
            return dict(approve=True, checked=view["digest"])

        def worker(view):
            calls.append(view["step"])
            return dict(artifact="a"*64, met=["seen"])

        path = self.root / "gate.db"
        Gate.create(path, plan(task, catalog), task, catalog).close()

        def tick(now, available=True):
            gate = Gate.open(path)
            try:
                item = dict(id="one", gate=gate, folder=self.root, task=task,
                            catalog=catalog, failures=(), preflight=lambda _: True,
                            review_plan=review, implement=worker, review_final=review)
                return wake(self.av, [item], now, routes, lambda _: available)
            finally:
                gate.close()

        self.assertEqual(tick(100)["state"]["result"], "ok")
        self.av.defer("b", 200, 101)
        self.av.close()
        self.av = Availability.open(self.root / "avail.db")
        self.assertIsNone(tick(199)["dispatched"])
        self.assertIsNone(tick(200, False)["dispatched"])
        self.assertEqual(calls, ["plan_review"])
        self.assertEqual(tick(201)["state"]["result"], "ok")
        self.assertEqual(tick(202)["state"]["gate"]["state"], "done")
        self.assertIsNone(tick(203)["dispatched"])
        self.assertEqual(calls, ["plan_review", "implement:s", "final_review"])


if __name__ == "__main__":
    unittest.main()
