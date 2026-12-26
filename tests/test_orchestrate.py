"""Store, dispatch and recovery checks with disposable databases, fake launchers and explicit time."""
import contextlib
import io
import runpy
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from zeroth.orchestrate import LAUNCH_GRACE, RENOTIFY, Store

E = [f"{n:064x}" for n in range(20)]


def spec(tid="a", **kw):
    return {"id": tid, "priority": 1, "depends_on": [], "actor": "worker", "provider": "p", "callback": "run",
            "resources": [], "cost": 10, "deadline": None, "min_seconds": 10, "max_seconds": 1000,
            "progress_seconds": 300, "max_attempts": 2, "review": False, "payload": {}, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "o.sqlite"
        self.now, self.calls, self.sent, self.live = 1000, [], [], True
        self.answer = lambda info: {"accepted": True, "handle": "h-" + info["dispatch"][:8]}
        self.s = Store.create(self.path, store="test", owner="owner", now=self.now, ends_at=10**6)
        self.s.configure(self.now, "owner", "p", windows=["w"], auth_age=10**6, quota_age=10**6)
        self.s.set_budget(self.now, "owner", "*", 1000)
        self.capacity()

    def tearDown(self):
        self.s.close()
        self.tmp.cleanup()

    def capacity(self):
        self.s.observe_auth(self.now, "p", "ok", self.now)
        self.s.observe_quota(self.now, "p", "w", "available", self.now)

    def add(self, tid="a", **kw):
        sha = self.s.add(self.now, spec(tid, **kw))
        self.s.grant(self.now, "owner", tid, sha, 10**6)
        return sha

    def launch(self, info):
        self.calls.append(info)
        return self.answer(info)

    def tick(self, now=None, **kw):
        self.now = self.now if now is None else now
        return self.s.tick(lambda: self.now, {"run": self.launch}, kw.pop("preflight", lambda i: self.live),
                           kw.pop("notify", None))

    def state(self, tid="a"):
        return self.s.status(self.now)["tasks"][tid]

    def kinds(self):
        return {(n["kind"], n["subject"]) for n in self.s.notices()}

    def reopen(self):
        self.s.close()
        self.s = Store.open(self.path)


class StoreTests(Base):
    def test_create_and_open_fail_closed(self):
        with self.assertRaises(ValueError):
            Store.create(self.path, store="x", owner="o", now=1, ends_at=2)
        missing = self.path.with_name("missing")
        with self.assertRaises(ValueError):
            Store.open(missing)
        self.assertFalse(missing.exists())
        missing.write_bytes(b"")
        with self.assertRaises(ValueError):
            Store.open(missing)
        self.s.close()
        db = sqlite3.connect(self.path)
        db.execute("DROP TRIGGER event_kept")
        db.close()
        with self.assertRaises(ValueError):
            Store.open(self.path)
        self.s = Store.create(self.path.with_name("other"), store="x", owner="o", now=1, ends_at=2)

    def test_clock_rollback_changes_nothing(self):
        self.add()
        with self.assertRaises(ValueError):
            self.tick(999)
        self.assertEqual((self.calls, self.state()["state"]), ([], "ready"))
        self.assertFalse(self.s.status(999)["clock_ok"])

    def test_history_and_specs_are_immutable(self):
        self.add()
        for sql in ("UPDATE event SET kind='x'", "DELETE FROM event", "UPDATE task SET spec='{}'", "DELETE FROM task"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.s._db.execute(sql)
        self.assertEqual(self.s.add(self.now, spec()), self.s.add(self.now, spec()))
        with self.assertRaises(ValueError):
            self.s.add(self.now, spec(cost=11))

    def test_owner_only_controls(self):
        sha = self.add()
        for call in (lambda: self.s.resume(1000, "worker"), lambda: self.s.set_budget(1000, "worker", "*", 9999),
                     lambda: self.s.grant(1000, "worker", "a", sha, 2000), lambda: self.s.requeue(1000, "x", "a", E[1]),
                     lambda: self.s.configure(1000, "x", "p", windows=["w"], auth_age=1, quota_age=1),
                     lambda: self.s.cancel(1000, "x", "a", "no"), lambda: self.s.clear_conflict(1000, "x", E[0], E[0])):
            with self.assertRaises(PermissionError):
                call()

    def test_readonly_monitor_cannot_write(self):
        self.add()
        with Store.open(self.path, readonly=True) as monitor:
            self.assertEqual(monitor.status(1000, {"run"})["eligible"], ["a"])
            self.assertTrue(monitor.events())
            with self.assertRaises(sqlite3.OperationalError):
                monitor.pause(1000, "x", "y")


class DispatchTests(Base):
    def test_one_launch_then_idempotent_completion_unblocks_dependents(self):
        self.add("a")
        self.add("b", depends_on=["a"])
        first = self.tick()["dispatched"]
        self.assertEqual((first["task"], first["state"], len(self.calls)), ("a", "running", 1))
        self.assertIsNone(self.tick(1001)["dispatched"])
        done = self.s.complete(1002, first["dispatch"], "ok", E[1], actual=4)
        self.assertEqual(done, {"applied": True, "reason": None})
        self.reopen()
        self.assertEqual(self.s.complete(1003, first["dispatch"], "ok", E[1], actual=4)["reason"], "duplicate")
        self.assertEqual(sum(e["kind"] == "completed" for e in self.s.events()), 1)
        self.assertEqual(self.tick(1004)["dispatched"]["task"], "b")
        self.assertEqual(self.s.status(1004)["budget"]["*"]["committed"], 14)

    def test_dispatch_info_is_stable_data(self):
        self.add(payload={"card": "T-1"})
        self.tick()
        info = self.calls[0]
        self.assertEqual(info["spec"]["payload"], {"card": "T-1"})
        self.assertEqual(set(info), {"dispatch", "digest", "attempt", "store", "spec", "hard_due"})

    def test_no_grant_no_budget_no_quota_no_launch(self):
        self.s.add(1000, spec())
        self.assertEqual(self.tick()["skipped"]["a"], ["unauthorized"])
        self.assertIn(("authorization-needed", "a"), self.kinds())
        self.add()
        self.s.revoke(1000, "anyone", "a")
        self.assertEqual(self.tick()["skipped"]["a"], ["unauthorized"])
        self.add()
        self.s.set_budget(1000, "owner", "*", 9)
        self.assertEqual(self.tick()["skipped"]["a"], ["budget-exceeded:*"])
        self.s.set_budget(1000, "owner", "*", 1000)
        self.s.observe_auth(1001, "p", "refused", 1001)
        self.assertEqual(self.tick(1001)["skipped"]["a"], ["auth-refused"])
        self.assertEqual(self.calls, [])

    def test_preflight_must_return_exactly_true_and_backs_off(self):
        self.add("a")
        self.add("b", priority=2)
        for bad in (lambda i: 1, lambda i: None, lambda i: 1 / 0):
            self.assertIsNone(self.tick(self.now + 4000, preflight=bad)["dispatched"])
        self.assertEqual(self.s.status(self.now)["budget"]["*"]["committed"], 0)
        self.assertIn(("launch-refused", "a"), self.kinds())
        out = self.tick(self.now + 4000, preflight=lambda i: i["spec"]["id"] == "b")
        self.assertEqual((out["refused"], out["dispatched"]["task"]), ({"a": "preflight-refused"}, "b"))

    def test_changes_during_preflight_stop_the_launch(self):
        def expect(reason, change):
            with Store.open(self.path) as other:
                def preflight(_):
                    change(other)
                    return True
                self.assertEqual(self.tick(self.now + 4000, preflight=preflight)["refused"], {"a": reason})
        self.add()
        expect("paused", lambda o: o.pause(self.now, "guard", "stop"))
        self.s.resume(self.now, "owner")
        expect("unauthorized", lambda o: o.revoke(self.now, "guard", "a"))
        self.add()
        expect("budget-exceeded:*", lambda o: o.set_budget(self.now, "owner", "*", 1))
        self.s.set_budget(self.now, "owner", "*", 100)
        expect("quota-verify-reset:w", lambda o: o.observe_quota(self.now, "p", "w", "exhausted", self.now))
        self.assertEqual(self.calls, [])

    def test_window_can_close_while_preflight_runs(self):
        self.add(deadline=2000)
        times = iter([1500, 1500, 1995, 1995])
        out = self.s.tick(lambda: next(times), {"run": self.launch}, lambda i: True)
        self.assertEqual((out["refused"], self.calls), ({"a": "insufficient-time:deadline"}, []))

    def test_two_schedulers_launch_once(self):
        self.add()
        gate, results = threading.Barrier(2), []

        def run():
            with Store.open(self.path) as s:
                def preflight(_):
                    return True
                gate.wait()
                results.append(s.tick(lambda: 1000, {"run": self.launch}, preflight)["dispatched"])
        threads = [threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in threads]
        [t.join(30) for t in threads]
        self.assertEqual((len(self.calls), sum(r is not None for r in results)), (1, 1))

    def test_uncertain_launch_is_never_repeated(self):
        for answer in (lambda i: 1 / 0, lambda i: None, lambda i: {"accepted": True, "handle": None},
                       lambda i: {"accepted": False, "handle": "h"}, lambda i: {"accepted": 1, "handle": "h"}):
            with self.subTest(answer=answer):
                self.tearDown()
                self.setUp()
                self.add()
                self.answer = answer
                self.assertEqual(self.tick()["dispatched"]["state"], "unknown")
                for n in range(1, 50):
                    self.assertIsNone(self.tick(1000 + n * 5000)["dispatched"])
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(self.s.status(self.now)["budget"]["*"]["committed"], 10)
                self.assertIn("reconcile-worker", self.s.status(self.now)["diagnosis"])

    def test_declined_launch_refunds_and_waits(self):
        self.add()
        self.answer = lambda i: {"accepted": False, "handle": None}
        self.assertEqual(self.tick()["dispatched"]["state"], "declined")
        self.assertEqual(self.tick(1059)["skipped"]["a"], ["backoff"])
        self.answer = lambda i: {"accepted": True, "handle": "h"}
        self.assertEqual(self.tick(1060)["dispatched"]["state"], "running")
        self.assertNotEqual(self.calls[0]["dispatch"], self.calls[1]["dispatch"])

    def test_launcher_may_complete_before_returning(self):
        self.add()

        def quick(info):
            self.s.complete(1000, info["dispatch"], "ok", E[1])
            return {"accepted": True, "handle": "h"}
        self.answer = quick
        self.assertEqual(self.tick()["dispatched"]["state"], "settled")
        self.assertEqual(self.state()["state"], "done")


class OutcomeTests(Base):
    def start(self, **kw):
        self.add(**kw)
        return self.tick()["dispatched"]["dispatch"]

    def fail(self, did, artifact=E[1], name="build"):  # noqa: A003
        self.s.complete(self.now, did, "failed", E[5], failure={"class": name, "artifact": artifact})

    def test_review_needs_an_independent_exact_verdict(self):
        did = self.start(review=True)
        self.add("b", depends_on=["a"])
        self.s.complete(1000, did, "ok", E[1])
        self.assertEqual(self.tick()["skipped"]["b"], ["dependency-waiting"])
        with self.assertRaises(ValueError):
            self.s.accept(1000, "worker", "a", did, E[1], True)
        with self.assertRaises(ValueError):
            self.s.accept(1000, "reviewer", "a", did, E[2], True)
        self.s.accept(1000, "reviewer", "a", did, E[1], True)
        self.assertEqual(self.tick()["dispatched"]["task"], "b")

    def check_retry_verdict(self, evidence):
        first = self.start(review=True)
        self.add("b", depends_on=["a"])
        self.s.complete(self.now, first, "ok", E[1])
        self.s.accept(self.now, "reviewer", "a", first, E[1], False)
        self.s.requeue(self.now, "owner", "a", E[3])
        current = self.tick()["dispatched"]["dispatch"]
        self.s.complete(self.now, current, "ok", evidence)
        self.reopen()
        for approve in (True, False):
            with self.assertRaises(ValueError):
                self.s.accept(self.now, "reviewer", "a", first, E[1], approve)
        self.assertEqual(self.state()["state"], "review")
        self.assertEqual(self.tick()["skipped"]["b"], ["dependency-waiting"])
        self.s.accept(self.now, "reviewer", "a", current, evidence, True)
        verdicts = [e["data"]["dispatch"] for e in self.s.events() if e["kind"] == "task-done"]
        self.assertEqual(verdicts, [current])
        self.assertEqual(self.tick()["dispatched"]["task"], "b")

    def test_retry_rejects_old_verdict_with_identical_evidence(self):
        self.check_retry_verdict(E[1])

    def test_retry_rejects_old_verdict_with_changed_evidence(self):
        self.check_retry_verdict(E[2])

    def test_retry_verdict_waits_for_earlier_conflict_on_same_task(self):
        first = self.start(review=True)
        self.s.complete(self.now, first, "ok", E[1])
        self.s.accept(self.now, "reviewer", "a", first, E[1], False)
        self.s.requeue(self.now, "owner", "a", E[2])
        current = self.tick()["dispatched"]["dispatch"]
        self.s.complete(self.now, current, "ok", E[3])
        self.assertEqual(self.s.complete(self.now, first, "ok", E[4])["reason"], "conflict")
        self.reopen()
        for approve in (True, False):
            with self.assertRaises(ValueError):
                self.s.accept(self.now, "reviewer", "a", current, E[3], approve)
        self.assertEqual(self.state()["state"], "review")

        self.add("b", review=True)
        other = self.tick()["dispatched"]["dispatch"]
        self.s.complete(self.now, other, "ok", E[5])
        self.s.accept(self.now, "reviewer", "b", other, E[5], True)
        self.assertEqual(self.state("b")["state"], "done")
        self.s.clear_conflict(self.now, "owner", first, E[6])
        self.s.accept(self.now, "reviewer", "a", current, E[3], True)
        self.assertEqual(self.state()["state"], "done")

    def test_repeated_failure_and_attempt_cap_hold_the_task(self):
        did = self.start(max_attempts=3)
        self.fail(did)
        did = self.tick()["dispatched"]["dispatch"]
        self.fail(did)
        self.assertEqual(self.state(), {"state": "held", "reason": "repeated-failure"})
        self.s.requeue(1000, "owner", "a", E[9])
        self.fail(self.tick()["dispatched"]["dispatch"], E[3])
        self.assertEqual(self.state()["reason"], "attempts-exhausted")
        with self.assertRaises(ValueError):
            self.s.requeue(1000, "owner", "a", E[9])

    def test_conflicting_completion_is_kept_and_blocks(self):
        did = self.start(review=True)
        self.s.complete(1000, did, "ok", E[1])
        self.assertEqual(self.s.complete(1000, did, "ok", E[2])["reason"], "conflict")
        self.tick()
        self.assertIn(("completion-conflict", did), self.kinds())
        with self.assertRaises(ValueError):
            self.s.accept(1000, "reviewer", "a", did, E[1], True)
        self.s.clear_conflict(1000, "owner", did, E[3])
        self.s.accept(1000, "reviewer", "a", did, E[1], True)

    def test_deferral_waits_for_a_reading_after_the_reset(self):
        did = self.start()
        self.s.complete(1000, did, "deferred", E[1], window="w", reset_at=2000)
        self.assertEqual(self.tick(1999)["skipped"]["a"], ["quota-waiting:w"])
        self.assertNotIn(("capacity-check", "p"), self.kinds())
        self.assertEqual(self.tick(2000)["skipped"]["a"], ["quota-verify-reset:w"])
        self.assertIn(("capacity-check", "p"), self.kinds())
        self.s.observe_quota(2001, "p", "w", "available", 1999)  # late delivery of an old reading
        self.assertIsNone(self.tick(2001)["dispatched"])
        self.s.observe_quota(2002, "p", "w", "available", 2002)
        self.assertEqual(self.tick(2002)["dispatched"]["state"], "running")

    def test_replayed_exhaustion_does_not_capture_next_rollover(self):
        self.add()
        self.s.observe_quota(1500, "p", "w", "available", 1500, 1800)
        self.s.observe_quota(1501, "p", "w", "exhausted", 1100, 1400)
        self.reopen()
        self.assertEqual(self.tick(1502)["dispatched"]["state"], "running")

    def test_late_active_exhaustion_requires_fresh_reading_at_its_own_reset(self):
        self.add()
        self.s.observe_quota(1500, "p", "w", "available", 1500, 1800)
        self.s.observe_quota(1501, "p", "w", "exhausted", 1100, 1700)
        self.assertEqual(self.tick(1502)["skipped"]["a"], ["quota-waiting:w"])
        self.assertEqual(self.tick(1700)["skipped"]["a"], ["quota-verify-reset:w"])
        self.s.observe_quota(1700, "p", "w", "available", 1700, 1800)
        self.assertEqual(self.tick()["dispatched"]["state"], "running")

    def test_replay_preserves_positive_reading_expiry(self):
        self.add()
        self.s.observe_quota(1500, "p", "w", "available", 1500, 1800)
        self.s.observe_quota(1501, "p", "w", "exhausted", 1100, 1500)
        self.assertEqual(self.tick(1800)["skipped"]["a"], ["quota-verify-reset:w"])

    def test_reset_is_never_shortened_and_must_be_credible(self):
        q = lambda *a: self.s.observe_quota(self.now, "p", "w", *a)  # noqa: E731
        self.add()
        q("exhausted", 1000, 5000)
        q("exhausted", 1000, 3000)
        self.assertEqual(self.tick(4000)["skipped"]["a"], ["quota-waiting:w"])
        q("exhausted", 4000, 10**9)  # implausible reset is ignored, exhaustion is not
        self.assertEqual(self.tick(5001)["skipped"]["a"], ["quota-verify-reset:w"])
        q("available", 5001)
        self.assertEqual(self.tick()["dispatched"]["state"], "running")

    def test_only_new_evidence_renews_progress(self):
        did = self.start()
        self.assertTrue(self.s.progress(1100, did, 1, E[1]))
        self.assertFalse(self.s.progress(1200, did, 2, E[1]))
        self.assertFalse(self.s.progress(1200, did, 1, E[2]))
        self.s.observe_process(1300, did, True)
        self.tick(1399)
        self.assertEqual(self.s.status(1399)["attempts"][0]["state"], "running")
        self.tick(1400)
        self.assertEqual(self.s.status(1400)["attempts"][0]["state"], "stalled")
        self.assertTrue(self.s.progress(1450, did, 3, E[3]))
        self.assertEqual(self.s.status(1450)["attempts"][0]["state"], "running")
        self.assertFalse(self.s.progress(2000, did, 4, E[4]))  # total runtime is still bounded
        self.tick(2000)
        self.assertEqual(self.s.status(2000)["attempts"][0]["reason"], "time-limit")

    def test_dead_process_is_lost_but_its_completion_still_counts(self):
        did = self.start()
        self.s.observe_process(1000, did, False)
        self.assertIsNone(self.tick(1000)["dispatched"])
        self.assertIn(("reconcile", "a"), self.kinds())
        self.s.complete(1001, did, "ok", E[1])
        self.tick(1001)
        self.assertNotIn(("reconcile", "a"), self.kinds())

    def test_queued_deadline_expires(self):
        self.s.pause(1000, "owner", "wait")
        self.add(deadline=1100)
        self.tick(1100)
        self.assertEqual(self.state(), {"state": "expired", "reason": "deadline-passed"})
        self.assertIn(("task-expired", "a"), self.kinds())


class BoundaryTests(Base):
    """A run may never outlast the task deadline, its grant, the login or the host window."""

    def limited(self, name, end):
        self.s.add(1000, spec(deadline=end if name == "deadline" else None))
        sha = self.s.add(1000, spec(deadline=end if name == "deadline" else None))
        self.s.grant(1000, "owner", "a", sha, end if name == "grant" else 10**6)
        if name == "auth":
            self.s.observe_auth(1001, "p", "ok", 1001, end)
        if name == "window":
            self.s._db.execute("UPDATE meta SET ends_at=?", (end,))

    def test_hard_due_is_capped_by_each_boundary(self):
        for name in ("deadline", "grant", "auth", "window"):
            with self.subTest(name=name):
                self.tearDown()
                self.setUp()
                self.limited(name, 1100)
                self.tick(1001)
                att = self.s.status(1001)["attempts"][0]
                self.assertEqual((att["hard_due"], att["progress_due"]), (1100, 1100))
                self.assertEqual(self.calls[0]["hard_due"], 1100)
                self.assertTrue(self.s.progress(1050, att["id"], 1, E[1]))
                self.assertEqual(self.s.status(1050)["attempts"][0]["progress_due"], 1100)
                self.tick(1100)
                self.assertEqual(self.s.status(1100)["attempts"][0]["reason"], "time-limit")

    def test_minimum_duration_is_refused_at_each_boundary(self):
        for name in ("deadline", "grant", "auth", "window"):
            for end, launched in ((1011, 0), (1012, 1)):
                with self.subTest(name=name, end=end):
                    self.tearDown()
                    self.setUp()
                    self.limited(name, end)
                    self.tick(1001)
                    self.assertEqual(len(self.calls), launched)

    def test_shorter_authority_survives_renewal_before_recovery(self):
        for state in ("stalled", "unknown"):
            for gate in ("grant", "auth", "revoke"):
                with self.subTest(state=state, gate=gate):
                    self.tearDown()
                    self.setUp()
                    sha = self.add()
                    if state == "unknown":
                        self.answer = lambda info: None
                    self.tick()
                    if state == "stalled":
                        self.tick(1300)
                    t = self.now + 1
                    did = self.calls[0]["dispatch"]
                    self.assertEqual(self.s.status(t)["attempts"][0]["state"], state)
                    if gate == "grant":
                        self.s.grant(t, "owner", "a", sha, t + 5)
                    elif gate == "auth":
                        self.s.observe_auth(t, "p", "ok", t, t + 5)
                    else:
                        self.s.revoke(t, "guard", "a")
                    # A refresh before the next tick cannot extend the old attempt.
                    self.s.grant(t + 1, "owner", "a", sha, 9000)
                    self.s.observe_auth(t + 1, "p", "ok", t + 1, 9000)
                    self.reopen()
                    if state == "stalled":
                        self.assertFalse(self.s.progress(t + 5, did, 1, E[1]))
                    else:
                        self.s.reconcile(t + 5, lambda _: {"state": "running", "handle": "h", "evidence": E[1]})
                    row = self.s.status(t + 5)["attempts"][0]
                    self.assertEqual(row["hard_due"], t if gate == "revoke" else t + 5)
                    self.assertEqual(row["state"], state)
                    self.assertEqual(len(self.calls), 1)

    def test_authority_that_shrinks_later_shortens_the_run(self):
        sha = self.add()
        did = self.tick()["dispatched"]["dispatch"]
        self.s.grant(1001, "owner", "a", sha, 1200)
        self.tick(1001)
        self.assertEqual(self.s.status(1001)["attempts"][0]["hard_due"], 1200)
        self.s.grant(1002, "owner", "a", sha, 5000)
        self.tick(1002)
        self.assertEqual(self.s.status(1002)["attempts"][0]["hard_due"], 1200)
        self.s.revoke(1003, "guard", "a")
        self.assertFalse(self.s.progress(1003, did, 1, E[1]))
        self.tick(1003)
        self.assertEqual(self.s.status(1003)["attempts"][0]["state"], "stalled")


class ReceiptTests(Base):
    """A launch receipt counts only while its launch is still pending."""

    def slow(self, during, receipt=None, after=1001):
        self.add()

        def answer(info):
            with Store.open(self.path) as other:
                during(other, info["dispatch"])
            self.now = after
            return receipt or {"accepted": True, "handle": "h"}
        self.answer = answer
        return self.tick()["dispatched"]

    def test_late_receipt_does_not_revive(self):
        for receipt in ({"accepted": True, "handle": "h"}, {"accepted": False, "handle": None}):
            with self.subTest(receipt=receipt):
                self.tearDown()
                self.setUp()
                out = self.slow(lambda o, d: None, receipt, 1000 + LAUNCH_GRACE)
                self.assertEqual((out["state"], out["reason"]), ("unknown", "late-receipt"))
                self.assertIsNone(self.tick(self.now + 5000)["dispatched"])
                self.assertEqual((len(self.calls), self.state()["state"]), (1, "active"))

    def test_receipt_after_another_scheduler_marked_it_unknown(self):
        out = self.slow(lambda o, d: o.recover(1001), after=1002)
        self.assertEqual((out["state"], out["reason"]), ("unknown", "interrupted-launch"))
        # The late handle is retained as evidence that something was launched.
        did = out["dispatch"]
        self.assertEqual(self.s.reconcile(1003, lambda i: {"state": "unissued", "evidence": E[1]}),
                         {did: "contradicts-receipt"})
        self.assertEqual(self.s.reconcile(1003, lambda i: {"state": "running", "evidence": E[1], "handle": "h"}),
                         {did: "running"})

    def test_receipt_after_process_loss_and_reconcile_cannot_revive_lost(self):
        out = self.slow(lambda o, d: o.observe_process(1001, d, False))
        self.assertEqual(out["state"], "lost")
        self.s.reconcile(1002, lambda i: {"state": "running", "evidence": E[1], "handle": "h"})
        self.assertEqual(self.s.status(1002)["attempts"][0]["state"], "lost")
        with self.assertRaises(ValueError):
            self.s.progress(1002, out["dispatch"], 1, E[1])

    def test_receipt_after_the_hard_limit(self):
        self.s.set_budget(1000, "owner", "*", 1000)
        sha = self.s.add(1000, spec(deadline=1050))
        self.s.grant(1000, "owner", "a", sha, 10**6)

        def answer(_):
            self.now = 1050
            return {"accepted": True, "handle": "h"}
        self.answer = answer
        self.assertEqual(self.tick()["dispatched"]["reason"], "late-receipt")


class PulseTests(Base):
    def pulse(self, now, **kw):
        self.now = now
        return self.s.pulse(lambda: self.now, {"run": self.launch}, lambda i: True, **kw)

    def test_completion_triggers_and_the_period_is_the_fallback(self):
        self.add("a")
        self.add("b")
        self.assertEqual(self.pulse(1000)["trigger"], "periodic")  # first ever call
        self.assertEqual(self.pulse(1001)["ticks"], [])
        self.s.complete(1002, self.calls[0]["dispatch"], "ok", E[1])
        self.assertEqual(self.s.due(1002), "completion")
        out = self.pulse(1002)
        self.assertEqual((out["trigger"], out["due"], len(self.calls)), ("completion", None, 2))
        self.assertIsNone(self.s.due(1301))
        self.assertEqual(self.s.due(1302), "periodic")

    def test_lost_trigger_survives_a_restart(self):
        self.add("a")
        self.add("b")
        self.pulse(1000)
        self.s.complete(1001, self.calls[0]["dispatch"], "ok", E[1])
        self.reopen()  # the host died before it could pulse
        self.assertEqual(self.pulse(1002)["trigger"], "completion")
        self.assertEqual(len(self.calls), 2)

    def test_duplicate_completion_does_not_trigger(self):
        self.add("a")
        self.pulse(1000)
        self.s.complete(1001, self.calls[0]["dispatch"], "ok", E[1])
        self.pulse(1001)
        self.s.complete(1002, self.calls[0]["dispatch"], "ok", E[1])
        self.assertIsNone(self.s.due(1002))

    def test_instant_completions_stay_bounded_and_remain_due(self):
        for n in range(6):
            self.add(f"t{n}")

        def quick(info):
            self.s.complete(self.now, info["dispatch"], "ok", E[1])
            return {"accepted": True, "handle": "h"}
        self.answer = quick
        out = self.pulse(1000, limit=3)
        self.assertEqual((len(out["ticks"]), len(self.calls), out["due"]), (3, 3, "completion"))
        self.pulse(1000, limit=10)
        self.assertEqual((len(self.calls), self.s.due(1000)), (6, None))


class RecoveryTests(Base):
    def crash(self, at):
        """Interrupt one tick with an exception that the module must not swallow."""
        class Crash(BaseException):
            pass

        def boom(*_):
            raise Crash
        self.add()
        with self.assertRaises(Crash):
            if at == "preflight":
                self.tick(preflight=boom)
            else:
                self.answer = boom
                self.tick()
        self.answer = lambda i: {"accepted": True, "handle": "h"}
        self.reopen()

    def test_crash_before_start_is_released(self):
        self.crash("preflight")
        self.s.recover(1001)
        self.assertEqual(self.s.status(1001)["budget"]["*"]["committed"], 0)
        self.assertEqual(self.tick(1100)["dispatched"]["state"], "running")
        self.assertEqual(len(self.calls), 1)

    def test_without_recover_the_sweep_waits_for_the_grace_period(self):
        self.crash("launch")
        self.assertEqual(self.tick(1000 + LAUNCH_GRACE - 1)["stop"], "slots-busy")
        self.tick(1000 + LAUNCH_GRACE)
        self.assertEqual(self.s.status(self.now)["attempts"][0]["reason"], "no-launch-receipt")
        self.assertEqual(len(self.calls), 1)

    def test_reconcile_answers(self):
        cases = [({"state": "unknown"}, "unknown", "active"), (None, "unknown", "active"),
                 ({"state": "unissued"}, "unknown", "active"),  # no evidence
                 ({"state": "unissued", "evidence": E[1]}, "unissued", "ready"),
                 ({"state": "running", "evidence": E[1], "handle": "h"}, "running", "active"),
                 ({"state": "dead", "evidence": E[1]}, "dead", "ready"),
                 ({"state": "completed", "result": {"outcome": "ok", "evidence": E[1]}}, "completed", "done"),
                 ({"state": "completed", "result": {"nonsense": 1}}, "lookup-error:TypeError", "active")]
        for found, want, state in cases:
            with self.subTest(found=found):
                self.tearDown()
                self.setUp()
                self.crash("launch")
                self.s.recover(1001)
                did = self.calls[0]["dispatch"]
                self.assertEqual(self.s.reconcile(1002, lambda i: found), {did: want})
                self.assertEqual(self.state()["state"], state)

    def test_reconcile_cannot_contradict_a_receipt_or_renew_a_stall(self):
        self.add()
        did = self.tick()["dispatched"]["dispatch"]
        self.tick(1300)
        for state in ("unissued", "running"):
            out = self.s.reconcile(1301, lambda i: {"state": state, "evidence": E[1], "handle": i["handle"]})
            self.assertIn(out[did], ("contradicts-receipt", "unknown"))
        self.assertEqual(self.s.status(1301)["attempts"][0]["state"], "stalled")

    def test_late_completion_of_an_unissued_attempt_holds_the_task(self):
        self.crash("launch")
        self.s.recover(1001)
        did = self.calls[0]["dispatch"]
        self.s.reconcile(1002, lambda i: {"state": "unissued", "evidence": E[1]})
        self.assertEqual(self.s.complete(1003, did, "ok", E[2])["reason"], "conflict")
        self.assertEqual(self.state(), {"state": "held", "reason": "conflicting-completion"})

    def test_pause_survives_restart_and_keeps_settling(self):
        self.add("a")
        self.add("b")
        did = self.tick()["dispatched"]["dispatch"]
        self.s.pause(1000, "watchdog", "disk full")
        self.reopen()
        self.s.recover(1001)
        self.assertEqual(self.tick(1001)["stop"], "paused")
        self.s.complete(1002, did, "ok", E[1])
        self.assertIsNone(self.tick(1003)["dispatched"])
        self.s.resume(1004, "owner")
        self.assertEqual(self.tick(1004)["dispatched"]["task"], "b")


class ExampleTests(unittest.TestCase):
    def test_host_example_waits_for_capacity_then_runs_in_order(self):
        with contextlib.redirect_stdout(io.StringIO()):
            out = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples" / "orchestrator_host.py"))["main"]()
        self.assertEqual(out["launched"], ["build", "check"])
        self.assertEqual(out["tasks"], {"build": "done", "check": "done"})
        self.assertEqual(out["budget"], {"ceiling": 20, "committed": 6})
        self.assertIn("planning-needed", out["notices"])
        self.assertNotIn("reconcile", out["notices"])


class NoticeTests(Base):
    def take(self, note):
        self.sent.append((note["kind"], note["subject"], note["key"]))
        return True

    def test_empty_pool_asks_once_and_again_only_after_it_refills(self):
        for n in range(5):
            self.tick(1000 + n, notify=self.take)
        self.assertEqual([s[:2] for s in self.sent], [("planning-needed", "pool")])
        self.add()
        self.add("b")
        self.tick(1010, notify=self.take)
        self.assertNotIn(("planning-needed", "pool"), self.kinds())
        did = self.s.status(self.now)["attempts"][0]["id"]
        self.s.complete(1011, did, "ok", E[1])
        out = self.tick(1000 + RENOTIFY, notify=self.take)
        self.assertEqual(out["dispatched"]["task"], "b")
        self.assertEqual(len({s[2] for s in self.sent}), 2)

    def test_flapping_is_quiet_but_a_lasting_condition_returns(self):
        self.tick(1000, notify=self.take)
        self.s.add(1001, spec())
        self.tick(1001)
        self.s.cancel(1002, "owner", "a", "no")
        self.tick(1002, notify=self.take)
        self.assertEqual(sum(s[0] == "planning-needed" for s in self.sent), 1)
        self.tick(1000 + RENOTIFY, notify=self.take)
        self.assertEqual(sum(s[0] == "planning-needed" for s in self.sent), 2)

    def test_failed_delivery_repeats_the_same_key(self):
        keys = []

        def flaky(note):
            keys.append(note["key"])
            if len(keys) == 1:
                raise OSError
            return len(keys) == 3
        for n in range(4):
            self.tick(1000 + n, notify=flaky)
        self.assertEqual((len(keys), len(set(keys))), (3, 1))

    def test_no_planning_request_while_paused_or_after_the_window(self):
        self.s.pause(1000, "owner", "stop")
        self.tick(1000, notify=self.take)
        self.s.resume(1001, "owner")
        self.tick(10**6, notify=self.take)
        self.assertEqual(self.sent, [])

    def test_a_second_lost_attempt_is_news(self):
        self.add(max_attempts=3)
        for n in range(2):
            did = self.tick(1000 + 10 * n, notify=self.take)["dispatched"]["dispatch"]
            self.s.observe_process(self.now, did, False)
            self.tick(notify=self.take)
            self.tick(notify=self.take)
            self.s.complete(self.now, did, "failed", E[n], failure={"class": "x", "artifact": E[n]})
        self.assertEqual(sum(s[0] == "reconcile" for s in self.sent), 2)


if __name__ == "__main__":
    unittest.main()
