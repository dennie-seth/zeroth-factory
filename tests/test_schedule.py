"""Pure policy checks with explicit time and synthetic snapshots."""
import copy
import random
import unittest

from zeroth import schedule


def spec(tid="a", **kw):
    return {"id": tid, "priority": 1, "depends_on": [], "actor": "worker", "provider": "p", "callback": "run",
            "resources": [], "cost": 10, "deadline": None, "min_seconds": 10, "max_seconds": 1000,
            "progress_seconds": 100, "max_attempts": 2, "review": False, "payload": {}, **kw}


def view(*specs, now=1000, **kw):
    tasks = {s["id"]: {"seq": n, "spec": schedule.validate(s), "digest": schedule.digest(s), "state": "ready",
                       "not_before": 0} for n, s in enumerate(specs)}
    out = {"paused": False, "ends_at": 10**6, "max_active": 1, "tasks": tasks, "attempts": [], "external": [],
           "grants": {k: {"digest": t["digest"], "revoked": 0, "expires_at": 10**6} for k, t in tasks.items()},
           "providers": {"p": {"windows": ["w"], "auth_age": 100, "quota_age": 100, "lanes": 1}},
           "auth": {"p": {"status": "ok", "observed_at": now, "expires_at": None}},
           "quota": {("p", "w"): quota("available", now)}, "budgets": {"*": 1000}}
    out.update(kw)
    return out


def quota(status, at, spent=None, reset=None):
    return {"status": status, "observed_at": at, "exhausted_at": spent, "reset_at": reset}


def attempt(task="z", state="running", **kw):
    return {"task": task, "state": state, "provider": "p", "cost": 10, "charged": None, **kw}


class SpecTests(unittest.TestCase):
    def test_every_field_is_explicit_and_typed(self):
        good = spec()
        self.assertEqual(schedule.validate(good), good)
        for key in good:
            with self.assertRaises(ValueError):
                schedule.validate({k: v for k, v in good.items() if k != key})
        bad = [("id", "a b"), ("priority", True), ("priority", 10), ("cost", 0), ("cost", 1.0), ("deadline", 0),
               ("depends_on", ["a"]), ("depends_on", ["b", "b"]), ("depends_on", ("b",)), ("review", 1),
               ("min_seconds", 1001), ("max_attempts", 0), ("payload", []), ("payload", {"x": float("nan")}),
               ("payload", {1: 2}), ("payload", {"x": "y" * 20000}), ("payload", {"x": (1,)}), ("actor", "")]
        for key, value in bad:
            with self.subTest(key=key, value=str(value)[:20]), self.assertRaises(ValueError):
                schedule.validate(spec(**{key: value}))
        with self.assertRaises(ValueError):
            schedule.validate({**good, "command": "rm"})

    def test_payload_is_copied(self):
        s = spec(payload={"x": [1]})
        out = schedule.validate(s)
        s["payload"]["x"].append(2)
        self.assertEqual(out["payload"], {"x": [1]})


class CapacityTests(unittest.TestCase):
    def test_quota_truth_table(self):
        q = schedule.quota_reason
        for row, now, want in [
            (None, 100, "quota-unknown"),
            (quota("available", 100), 199, None),
            (quota("available", 100), 200, "quota-stale"),
            (quota("available", 101), 100, "quota-unknown"),            # from the future
            (quota("low", 100), 100, "quota-low"),
            (quota("unknown", 100), 100, "quota-unknown"),
            (quota("exhausted", 100, 100, 500), 499, "quota-waiting"),
            (quota("exhausted", 100, 100, 500), 500, "quota-verify-reset"),
            (quota("available", 499, 100, 500), 500, "quota-verify-reset"),  # seen before the reset
            (quota("available", 500, 100, 500), 500, None),
            (quota("available", 500, 100, 500), 600, "quota-stale"),
            (quota("available", 200, 100, 500), 300, "quota-waiting"),       # never shortened
            (quota("exhausted", 100, 100), 10**6, "quota-verify-reset"),     # no reset ever reported
            (quota("available", 100, 100), 100, "quota-verify-reset"),
            (quota("available", 101, 100), 101, None),
        ]:
            with self.subTest(row=row, now=now):
                self.assertEqual(q(row, 100, now), want)

    def test_auth_truth_table(self):
        row = lambda s, at, exp=None: {"status": s, "observed_at": at, "expires_at": exp}  # noqa: E731
        for value, now, want in [(None, 5, "auth-unknown"), (row("ok", 5), 104, None), (row("ok", 5), 105, "auth-stale"),
                                 (row("ok", 6), 5, "auth-unknown"), (row("ok", 5, 50), 50, "auth-expired"),
                                 (row("refused", 5), 5, "auth-refused"), (row("odd", 5), 5, "auth-unknown")]:
            self.assertEqual(schedule.auth_reason(value, 100, now), want)

    def test_external_work_and_uncertain_attempts_hold_the_lane(self):
        ext = {"source": "board", "provider": "p", "state": "idle", "observed_at": 1000, "max_age": 60}
        self.assertEqual(schedule.capacity(view(external=[ext]), "p", 1000), [])
        self.assertEqual(schedule.capacity(view(external=[{**ext, "state": "active"}]), "p", 1000), ["lane-busy"])
        self.assertEqual(schedule.capacity(view(external=[ext]), "p", 1060), ["external-unknown:board"])
        for state in schedule.LIVE + schedule.UNCERTAIN:
            self.assertIn("lane-busy", schedule.capacity(view(attempts=[attempt(state=state)]), "p", 1000))
        self.assertEqual(schedule.capacity(view(), "other", 1000), ["provider-unknown"])


class ChoiceTests(unittest.TestCase):
    def test_order_is_priority_then_deadline_then_arrival(self):
        v = view(spec("late"), spec("soon", deadline=5000), spec("top", priority=0), spec("last", priority=2))
        self.assertEqual(schedule.choose(v, 1000, {"run"})["order"], ["top", "soon", "late", "last"])

    def test_each_gate_reports_its_own_reason(self):
        def why(v, tid="a", now=1000):
            c = schedule.choose(v, now, {"run"})
            self.assertNotIn(tid, c["order"])
            return c["skipped"][tid]
        self.assertEqual(why(view(spec(callback="shell"))), ["callback-unknown"])
        self.assertEqual(why(view(spec(), grants={})), ["unauthorized"])
        v = view(spec())
        v["grants"]["a"]["digest"] = "0" * 64
        self.assertEqual(why(v), ["unauthorized"])
        v = view(spec())
        v["grants"]["a"]["expires_at"] = 1000
        self.assertEqual(why(v), ["authorization-expired", "insufficient-time:grant"])
        self.assertEqual(why(view(spec(), budgets={})), ["budget-missing"])
        self.assertEqual(why(view(spec(), budgets={"*": 9})), ["budget-exceeded:*"])
        self.assertEqual(why(view(spec(), budgets={"*": 99, "p": 9})), ["budget-exceeded:p"])
        self.assertEqual(why(view(spec(deadline=1010))), ["insufficient-time:deadline"])
        self.assertEqual(schedule.choose(view(spec(deadline=1011)), 1000, {"run"})["order"], ["a"])
        self.assertEqual(why(view(spec(depends_on=["x"]))), ["dependency-missing"])

    def test_minimum_duration_must_fit_every_boundary(self):
        for name in ("deadline", "grant", "auth", "window"):
            for end, fits in ((1010, False), (1011, True)):  # min_seconds is 10 and every end is exclusive
                with self.subTest(name=name, end=end):
                    v = view(spec(deadline=end if name == "deadline" else None))
                    if name == "grant":
                        v["grants"]["a"]["expires_at"] = end
                    if name == "auth":
                        v["auth"]["p"]["expires_at"] = end
                    if name == "window":
                        v["ends_at"] = end
                    c = schedule.choose(v, 1000, {"run"})
                    self.assertEqual(c["order"], ["a"] if fits else [])
                    self.assertEqual(c["skipped"], {} if fits else {"a": ["insufficient-time:" + name]})

    def test_dependencies_need_done_and_cycles_are_found(self):
        v = view(spec("a", depends_on=["b"]), spec("b"))
        self.assertEqual(schedule.choose(v, 1000, {"run"})["order"], ["b"])
        for state, want in [("review", "dependency-waiting"), ("active", "dependency-waiting"),
                            ("held", "dependency-failed"), ("cancelled", "dependency-failed")]:
            v["tasks"]["b"]["state"] = state
            self.assertEqual(schedule.choose(v, 1000, {"run"})["skipped"]["a"], [want])
        v["tasks"]["b"]["state"] = "done"
        self.assertEqual(schedule.choose(v, 1000, {"run"})["order"], ["a"])
        v = view(spec("a", depends_on=["b"]), spec("b", depends_on=["a"]), spec("c", depends_on=["a"]), spec("d"))
        c = schedule.choose(v, 1000, {"run"})
        self.assertEqual(c["order"], ["d"])
        self.assertEqual({r for w in c["skipped"].values() for r in w}, {"dependency-cycle"})

    def test_stops_and_resources(self):
        self.assertEqual(schedule.choose(view(spec(), paused=True), 1000, {"run"})["stop"], "paused")
        self.assertEqual(schedule.choose(view(spec()), 10**6, {"run"})["stop"], "window-ended")
        v = view(spec("a", resources=["repo"]), spec("b", resources=["repo"]), max_active=2)
        v["providers"]["p"]["lanes"] = 2
        v["tasks"]["b"]["state"] = "active"
        v["attempts"] = [attempt("b", "lost")]
        self.assertEqual(schedule.choose(v, 1000, {"run"})["skipped"]["a"], ["resource-busy"])

    def test_unresolved_work_keeps_its_full_reservation(self):
        rows = [attempt(state="unknown", cost=7), attempt(state="settled", cost=9, charged=4),
                attempt(state="released", cost=100), attempt(state="running", cost=1, provider="q")]
        self.assertEqual((schedule.committed(rows, "*"), schedule.committed(rows, "p")), (12, 11))

    def test_same_snapshot_same_answer_and_never_past_a_gate(self):
        rng = random.Random(7)
        for _ in range(300):
            specs = [spec(f"t{n}", priority=rng.randrange(3), cost=rng.randrange(1, 40),
                          deadline=rng.choice([None, 900, 1005, 2000]),
                          depends_on=[f"t{m}" for m in range(5) if m != n and rng.random() < .15]) for n in range(5)]
            v = view(*specs, budgets={"*": rng.randrange(60)}, paused=rng.random() < .1)
            v["quota"]["p", "w"] = quota(rng.choice(schedule.QUOTA), rng.choice([850, 950, 1000, 1001]),
                                         rng.choice([None, 900]), rng.choice([None, 950, 1500]))
            for t in v["tasks"].values():
                t["state"] = rng.choice(["ready", "ready", "done", "held"])
            before = copy.deepcopy(v)
            first = schedule.choose(v, 1000, {"run"})
            self.assertEqual(v, before)
            shuffled = {**v, "tasks": dict(rng.sample(list(v["tasks"].items()), 5))}
            self.assertEqual(schedule.choose(shuffled, 1000, {"run"})["order"], first["order"])
            for tid in first["order"]:
                t = v["tasks"][tid]
                self.assertTrue(t["state"] == "ready" and not v["paused"])
                self.assertTrue(all(v["tasks"][d]["state"] == "done" for d in t["spec"]["depends_on"]))
                self.assertLessEqual(t["spec"]["cost"], v["budgets"]["*"])
                self.assertEqual(v["quota"]["p", "w"]["status"], "available")


if __name__ == "__main__":
    unittest.main()
