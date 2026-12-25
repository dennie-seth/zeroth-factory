"""Synthetic receipt tests. No game artifacts, live queues or provider calls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from zeroth.delivery import Delivery, digest, encode
from zeroth.recovery import finalize_retained


def job(root):
    return Delivery(root, "synthetic", "maker", "a"*40, "b"*64)


def validate(files):
    if files != {"sample.txt": b"sample"}:
        raise ValueError("bad sample")


def approve(output):
    checks = {"output": output, "passed": True}
    return checks, dict(output=output, checks=digest(encode(checks)), actor="peer", verdict="APPROVE")


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.task = job(self.root)
        self.task.prepare()
        self.task.step("claim")

    def produce(self):
        return self.task.produce(1, lambda: {"sample.txt": b"sample"}, validate, lambda: None)

    def test_process_exit_then_restore_without_worker(self):
        # The parent retains the digest through a separate pipe.
        program = """
from zeroth.delivery import Delivery
from pathlib import Path
import os, sys
task = Delivery(Path(sys.argv[1]), "synthetic", "maker", "a"*40, "b"*64)
def make():
    with (task.root / "calls").open("ab") as f:
        f.write(b"1")
    return {"sample.txt": b"sample"}
print(task.produce(1, make, lambda _: None, lambda: None), flush=True)
os._exit(73)
"""
        child = subprocess.run([sys.executable, "-B", "-c", program, str(self.root)],
                               cwd=Path(__file__).resolve().parents[1],
                               capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, 73, child.stderr)
        pin = child.stdout.strip()
        restored = job(self.root)
        self.assertEqual(restored.step("status")["jobs"][0]["state"], "running")
        restored.inspect(1, pin, validate)
        self.assertEqual(restored.complete(1, pin, validate, *approve(pin))["state"], "done")
        self.assertEqual((self.root / "calls").read_bytes(), b"1")

    def test_process_exit_after_acceptance_before_done(self):
        pin = self.produce()
        checks, review = approve(pin)
        expected = digest(encode(dict(checks=checks, review=review)))
        # Stop the child at the real queue boundary. The parent retains both pins.
        program = """
import os, sys
from pathlib import Path
from zeroth.delivery import Delivery
class Interrupted(Delivery):
    def step(self, action, *args, **kwargs):
        if action == "done":
            os._exit(74)
        return super().step(action, *args, **kwargs)
import json
task = Interrupted(Path(sys.argv[1]), "synthetic", "maker", "a"*40, "b"*64)
task.complete(1, sys.argv[2], lambda _: None, *json.load(sys.stdin))
"""
        child = subprocess.run([sys.executable, "-B", "-c", program, str(self.root), pin],
                               cwd=Path(__file__).resolve().parents[1], input=encode([checks, review]),
                               capture_output=True, timeout=15)
        self.assertEqual(child.returncode, 74, child.stderr)
        self.assertEqual(self.task.step("status")["jobs"][0]["state"], "running")
        for _ in range(2):
            done = finalize_retained(job(self.root), 1, pin, expected, "peer", validate)
            self.assertEqual(done["state"], "done")
        self.assertEqual(sum(e["action"] == "done" for e in self.task.step("history")), 1)

    def test_missing_receipt_and_exact_restoration(self):
        pin = self.produce()
        receipt = self.root / "output.json"
        saved = receipt.read_bytes()
        receipt.unlink()
        with self.assertRaises(FileNotFoundError):
            self.task.complete(1, pin, validate, *approve(pin))
        with self.assertRaises(FileExistsError):
            self.produce()
        self.assertFalse((self.root / "acceptance.json").exists())
        receipt.write_bytes(saved + b" ")
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            self.task.inspect(1, pin, validate)
        receipt.write_bytes(saved)
        self.task.inspect(1, pin, validate)
        self.assertEqual(self.task.complete(1, pin, validate, *approve(pin))["state"], "done")

    def test_stale_checks_do_not_complete(self):
        pin = self.produce()
        checks, verdict = approve(pin)
        for patch in ({"output": "other"}, {"passed": False}, {"unexpected": True}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.task.complete(1, pin, validate, checks | patch, verdict)
        self.assertFalse((self.root / "acceptance.json").exists())
        self.assertEqual(self.task.step("status")["jobs"][0]["state"], "running")

    def test_contended_reservation_allows_one_producer(self):
        barrier = Barrier(2)
        calls = []
        def worker():
            calls.append(1)
            return {"sample.txt": b"sample"}

        def compete(_):
            try:
                return self.task.produce(1, worker, validate, lambda: None)
            except FileExistsError:
                return None

        def start(n):
            barrier.wait(timeout=5)
            return compete(n)

        with ThreadPoolExecutor(max_workers=2) as pool:
            pins = list(pool.map(start, range(2)))
        self.assertEqual(calls, [1])
        self.assertEqual(pins.count(None), 1)
        self.task.inspect(1, next(p for p in pins if p), validate)

    def test_interrupted_finalization_requires_manual_reconciliation(self):
        pin = self.produce()
        # Model the gap after receipt creation and before the queue commit.
        checks, review = approve(pin)
        evidence = self.root / "acceptance.json"
        evidence.write_bytes(encode(dict(checks=checks, review=review)))
        with self.assertRaises(FileExistsError):
            self.task.complete(1, pin, validate, checks, review)
        self.assertEqual(self.task.step("status")["jobs"][0]["state"], "running")
        self.assertEqual(self.task.step("hold", 1, "manual reconciliation")["state"], "held")
