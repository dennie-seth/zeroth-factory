import unittest

from zeroth.continuity import diagnose


def sample(**changes):
    fields = dict(now=100, observed_at=99, max_age=10, paused=False, ends_at=200,
                  scheduler_due=110, ready=2, eligible=1, backlog=31,
                  quota="available", worker="idle")
    return diagnose(**(fields | changes))


class Continuity(unittest.TestCase):
    def test_running_scheduler_and_backlog_can_still_mean_no_work(self):
        self.assertEqual(sample(eligible=0, quota="unknown"),
                         ("quota-unknown", "ready-ineligible", "needs-vetting"))
        self.assertEqual(sample(ready=0, eligible=0), ("needs-vetting",))
        self.assertEqual(sample(ready=0, eligible=0, backlog=0), ("empty-queue",))

    def test_idle_requires_confirmed_capacity_and_candidate(self):
        self.assertEqual(sample(), ("eligible-work-idle",))
        self.assertEqual(sample(worker="unknown"), ("reconcile-worker",))
        self.assertEqual(sample(quota="waiting"), ("quota-waiting",))
        self.assertEqual(sample(scheduler_due=100), ("scheduler-overdue",))

    def test_scheduler_ticks_do_not_substitute_for_progress(self):
        self.assertEqual(sample(worker="active", progress_due=101), ())
        self.assertEqual(sample(worker="active"), ("progress-unknown",))
        self.assertEqual(sample(worker="active", progress_due=100), ("progress-overdue",))
        self.assertEqual(sample(worker="active", progress_due=95, scheduler_due=90),
                         ("progress-overdue", "scheduler-overdue"))

    def test_stop_does_not_erase_unresolved_work(self):
        self.assertEqual(sample(paused=True, scheduler_due=99), ("paused",))
        self.assertEqual(sample(ends_at=100, worker="unknown"),
                         ("window-ended", "reconcile-worker"))
        self.assertEqual(sample(paused=True, worker="active", progress_due=100),
                         ("paused", "progress-overdue"))

    def test_stale_or_future_snapshot_cannot_support_idle_finding(self):
        for observed in (90, 101):
            self.assertEqual(sample(observed_at=observed), ("observation-unreliable",))

    def test_bad_inputs(self):
        for change in (dict(ready=True), dict(eligible=3), dict(max_age=0), dict(paused=1),
                       dict(progress_due=90), dict(quota="ok"), dict(worker="done"),
                       dict(worker="active", progress_due=False), dict(backlog=-1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                sample(**change)
