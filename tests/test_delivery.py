from pathlib import Path
import tempfile
import unittest
from zeroth.delivery import Delivery, digest, encode


def validate(files):
    if files != {"data.json": b"{}"}:
        raise ValueError("bad data")


class TestDelivery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.task = Delivery(self.root, "demo", "maker", "a"*40, "b"*64)
        self.task.prepare()
        self.task.step("claim")
        self.calls = 0

    def produce(self):
        def worker():
            self.calls += 1
            return {"data.json": b"{}"}
        return self.task.produce(1, worker, validate, lambda: None)

    def test_resume_once(self):
        pin = self.produce()
        with self.assertRaises(FileExistsError):
            self.produce()
        self.assertEqual(self.calls, 1)
        self.task.inspect(1, pin, validate)
        checks = {"output": pin, "passed": True}
        review = dict(actor="peer", verdict="APPROVE", output=pin, checks=digest(encode(checks)))
        for change in (dict(actor="maker"), dict(verdict="HOLD"), dict(output="x"), dict(checks="x")):
            with self.assertRaises(ValueError):
                self.task.complete(1, pin, validate, checks, review | change)
        result = self.task.complete(1, pin, validate, checks, review)
        self.assertEqual(result["state"], "done")

    def assert_unrecoverable_rejected(self, extra, actor):
        pin = self.produce()
        checks = dict(output=pin, passed=True, **extra)
        review = dict(actor=actor, verdict="APPROVE", output=pin, checks=digest(encode(checks)))
        with self.assertRaises(ValueError):
            self.task.complete(1, pin, validate, checks, review)
        self.assertFalse((self.root / "acceptance.json").exists())
        self.assertEqual(self.task.step("status")["jobs"][0]["state"], "running")

    def test_reject_unknown_check_before_writing(self):
        self.assert_unrecoverable_rejected({"lint": True}, "peer")

    def test_reject_invalid_reviewer_before_writing(self):
        self.assert_unrecoverable_rejected({}, "Alice")

    def test_pause_and_stale_attempt(self):
        with self.assertRaises(ValueError):
            self.task.produce(2, self.fail, validate, lambda: None)
        self.task.step("pause")
        with self.assertRaises(ValueError):
            self.produce()
        self.assertEqual(self.calls, 0)

    def test_tamper(self):
        pin = self.produce()
        with self.assertRaises(ValueError):
            self.task.inspect(1, "x", validate)
        (self.root/"build"/"data.json").write_bytes(b"null")
        with self.assertRaises(ValueError):
            self.task.inspect(1, pin, validate)

    def test_uncertain_outcome(self):
        with self.assertRaises(TimeoutError):
            self.task.produce(1, lambda: (_ for _ in ()).throw(TimeoutError()), validate, lambda: None)
        with self.assertRaises(FileExistsError):
            self.produce()
        self.assertEqual(self.calls, 0)
        self.assertFalse((self.root/"acceptance.json").exists())
