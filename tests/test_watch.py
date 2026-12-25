import tempfile
import unittest
from pathlib import Path

from zeroth.watch import board, queue, record, transition


def snapshot(active=False, runs=False, **options):
    rows = [dict(id=f"T-{n:04}", status="backlog", agent="infra", depends_on=[],
                 requires_approval=False, priority="P2") for n in range(10)]
    rows[0].update(status="in-progress" if active else "ready")
    rows[1].update(status="ready", depends_on=["T-9999"])
    rows[2].update(requires_approval=True)
    rows[3].update(agent="dispatch")
    poller = dict(enabled=True, running=True, activeRun=active, intervalMs=100000,
                  lastTickAt="1970-01-01T00:00:10Z", nextTickAt="1970-01-01T00:01:50Z")
    return board(rows, poller, now=90, ends_at=100, observed_at=options.pop("at", 89),
                 active_runs=runs, exclude={"T-0004"}, **options)


class Watch(unittest.TestCase):
    def test_pool(self):
        s = snapshot()
        self.assertEqual(s["vet"], ["T-0005", "T-0006", "T-0007", "T-0008"])
        self.assertEqual(s["blocked"], {"T-0001": "dependency"})
        self.assertEqual(s["reasons"], ["quota-unknown"])

    def test_liveness(self):
        self.assertIn("reconcile-worker", snapshot(runs=True)["reasons"])
        self.assertIn("progress-overdue", snapshot(True, True, progress_due=90)["reasons"])
        self.assertEqual(snapshot(at=30)["vet"], [])

    def test_ack_is_attempt_specific(self):
        job = dict(id="sync", actor="a", revision="r", attempt=0, state="ready")
        status = dict(clock_ok=True, paused=False, jobs=[job])
        ack = {("sync", "a", "r", 0)}
        self.assertEqual(queue(status, ack)["jobs"]["sync"], "acknowledged-reconcile")
        job.update(attempt=1)
        self.assertEqual(queue(status, ack)["jobs"]["sync"], "ready")
        status.update(paused=True)
        self.assertEqual(queue(status, ack)["reasons"], ["stopped"])

    def test_receipt_once_and_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "watch.db"
            sample = dict(at=1, board=snapshot(True, True), queue={}, receipts=[])
            record(path, sample)
            sample.update(at=2, board=snapshot(), receipts=["job"])
            delta = record(path, sample)
            self.assertEqual(delta["ended"], ["T-0000"])
            self.assertEqual(delta["completed"], ["job"])
            with self.assertRaises(ValueError):
                record(path, sample)
            sample.update(at=3)
            self.assertFalse(record(path, sample)["changed"])

    def test_idle_needs_two_confirmed_samples(self):
        old = dict(at=1, board=snapshot(quota="available"), queue={}, receipts=[])
        self.assertEqual(transition(old, dict(old, at=901))["idle_sample_seconds"], 900)
        for new in (dict(old, at=1300), dict(old, at=901, board=snapshot())):
            self.assertIsNone(transition(old, new)["idle_sample_seconds"])
