"""Retained finalization tests. Synthetic temp queues only, no providers or subprocesses."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import time
import unittest
from unittest import mock

from zeroth.delivery import Delivery, digest, encode
from zeroth.recovery import finalize_retained


EXT = {"candidate": {"ok": True}, "starter": {"ok": False}, "opened": {"ok": False}}


def validate(files):
    if files != {"sample.txt": b"sample"}:
        raise ValueError("bad sample")


def evidence(pin, checks=None, review=None, drop=(), rdrop=()):
    c = dict({"output": pin, "passed": True}, **(checks or {}))
    for key in drop:
        c.pop(key)
    r = dict(dict(output=pin, checks=digest(encode(c)), actor="peer", verdict="APPROVE"),
             **(review or {}))
    for key in rdrop:
        r.pop(key)
    return dict(checks=c, review=r)


class FinalizeRetainedTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.task = Delivery(self.root, "synthetic", "maker", "a"*40, "b"*64)
        self.task.prepare()
        self.task.step("claim")
        self.pin = self.task.produce(1, lambda: {"sample.txt": b"sample"}, validate, lambda: None)
        self.apin = self.write(encode(evidence(self.pin)))

    def write(self, raw):
        (self.root / "acceptance.json").write_bytes(raw)
        return digest(raw)

    def finalize(self, attempt=1, pin=None, apin=None, reviewer="peer", check=validate):
        return finalize_retained(self.task, attempt, self.pin if pin is None else pin,
                                 self.apin if apin is None else apin, reviewer, check)

    def job(self):
        return self.task.step("status")["jobs"][0]

    def dones(self):
        return [e for e in self.task.step("history") if e["action"] == "done"]

    def files(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                if p.is_file() and not p.name.startswith("queue.sqlite")}

    def assertUntouched(self, state="running"):
        self.assertEqual(self.job()["state"], state)
        self.assertEqual(self.dones(), [])

    def test_completes_once_then_reads_back_without_writes(self):
        before = self.files()
        done = self.finalize()
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["checkpoint"], "output " + self.pin + " acceptance " + self.apin)
        self.assertEqual(self.finalize(), done)
        self.assertEqual(len(self.dones()), 1)
        self.assertEqual(self.files(), before)

    def test_reads_back_normal_completion(self):
        (self.root / "acceptance.json").unlink()
        ev = evidence(self.pin)
        self.task.complete(1, self.pin, validate, ev["checks"], ev["review"])
        self.assertEqual(self.finalize()["state"], "done")
        self.assertEqual(len(self.dones()), 1)

    def test_rejects_untrusted_or_partial_pins(self):
        cases = [(self.pin[:12], self.apin), (self.pin.upper(), self.apin),
                 (self.pin, self.apin[:-1]), ("b"*64, self.apin), (self.apin, self.pin),
                 ("0"*64, self.apin), (self.pin, "0"*64), (123, self.apin), ("", self.apin)]
        for pin, apin in cases:
            with self.subTest(pin=pin, apin=apin), self.assertRaises(ValueError):
                self.finalize(pin=pin, apin=apin)
        self.assertUntouched()

    def test_rejects_wrong_or_same_reviewer(self):
        for reviewer in ("other", "maker", "", "Peer", "peer ", None):
            with self.subTest(reviewer=reviewer), self.assertRaises(ValueError):
                self.finalize(reviewer=reviewer)
        self.assertUntouched()

    def test_rejects_altered_or_noncanonical_evidence(self):
        good = encode(evidence(self.pin))
        ev = evidence(self.pin)
        duplicate = (b'{"checks":' + encode(ev["checks"]) + b',"checks":' + encode(ev["checks"])
                     + b',"review":' + encode(ev["review"]) + b"}")
        variants = [
            good + b"\n", good.replace(b",", b", ", 1), duplicate,
            encode(dict(evidence(self.pin), note="x")),
            encode(evidence(self.pin, {"passed": False})),
            encode(evidence(self.pin, {"passed": 1})),
            encode(evidence(self.pin, {"output": "c"*64})),
            encode(evidence(self.pin, {"extra": True})),
            encode(evidence(self.pin, review={"checks": "d"*64})),
            encode(evidence(self.pin, review={"output": "e"*64})),
            encode(evidence(self.pin, review={"verdict": "approve"})),
            encode(evidence(self.pin, review={"actor": "maker"})),
            encode(evidence(self.pin, review={"extra": 1})),
            b"[]", b"null", b"NaN", b"",
        ]
        for raw in variants:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.finalize(apin=self.write(raw))
        self.assertUntouched()

    def test_rejects_altered_or_invalid_output(self):
        member = self.root / "build" / "sample.txt"
        member.write_bytes(b"sampl3")
        with self.assertRaisesRegex(ValueError, "Artifact mismatch"):
            self.finalize()
        member.write_bytes(b"sample")
        extra = self.root / "build" / "extra.txt"
        extra.write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "Artifact mismatch"):
            self.finalize()
        extra.unlink()
        receipt = self.root / "output.json"
        saved = receipt.read_bytes()
        receipt.write_bytes(saved + b" ")
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            self.finalize()
        receipt.write_bytes(saved)

        def refuse(files):
            raise ValueError("validator refused")

        with self.assertRaisesRegex(ValueError, "validator refused"):
            self.finalize(check=refuse)
        self.assertUntouched()

    def test_rejects_missing_or_linked_acceptance(self):
        path = self.root / "acceptance.json"
        raw = path.read_bytes()
        path.unlink()
        with self.assertRaises(ValueError):
            self.finalize()
        elsewhere = self.root / "elsewhere.json"
        elsewhere.write_bytes(raw)
        try:
            path.symlink_to(elsewhere)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            # Unprivileged Windows: use a real, valid file and fake only its link status,
            # so the is_symlink guard is the only thing that can reject it.
            path.write_bytes(raw)
            real = type(path).is_symlink
            with mock.patch.object(type(path), "is_symlink", autospec=True,
                                   side_effect=lambda p: p == path or real(p)) as probe, \
                    self.assertRaisesRegex(ValueError, "linked"):
                self.finalize()
            probe.assert_any_call(path)
        else:
            with self.assertRaisesRegex(ValueError, "linked"):
                self.finalize()
        self.assertUntouched()

    def test_rejects_paused_queue(self):
        self.task.step("pause")
        with self.assertRaisesRegex(ValueError, "Paused"):
            self.finalize()
        self.assertUntouched()
        self.task.step("resume")
        self.assertEqual(self.finalize()["state"], "done")

    def test_rejects_stale_or_invalid_attempt(self):
        for attempt in (2, 0, -1, True, "1"):
            with self.subTest(attempt=attempt), self.assertRaises(ValueError):
                self.finalize(attempt=attempt)
        self.assertUntouched()

    def test_preserves_held_lease(self):
        held = self.task.step("hold", 1, "manual reconciliation")
        with self.assertRaisesRegex(ValueError, "reconcile manually"):
            self.finalize()
        self.assertEqual(self.job(), held)
        self.assertUntouched("held")

    def test_preserves_expired_lease_and_rejects_clock_rollback(self):
        for shift in (3600, -3600):
            with self.subTest(shift=shift), \
                    mock.patch("zeroth.resume.time.time", return_value=time.time() + shift), \
                    self.assertRaises(ValueError):
                self.finalize()
        self.assertUntouched()

    def test_reconciled_done_is_not_readback(self):
        self.task.step("hold", 1, "manual")
        note = "verified-done output " + self.pin + " acceptance " + self.apin
        self.assertEqual(self.task.step("reconcile", 1, note)["state"], "done")
        with self.assertRaisesRegex(ValueError, "other evidence"):
            self.finalize()
        self.assertEqual(self.dones(), [])

    def test_replaced_acceptance_after_done_is_rejected(self):
        self.finalize()
        other = self.write(encode(evidence(self.pin, review={"actor": "auditor"})))
        with self.assertRaisesRegex(ValueError, "other evidence"):
            self.finalize(apin=other, reviewer="auditor")
        self.write(encode(evidence(self.pin, review={"actor": "auditor"})) + b" ")
        with self.assertRaises(ValueError):
            self.finalize()
        self.assertEqual(len(self.dones()), 1)

    def test_concurrent_finalize_commits_once(self):
        barrier = Barrier(2)

        def race(_):
            barrier.wait(timeout=5)
            try:
                return self.finalize()["state"]
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(race, range(2)))
        self.assertIn("done", results)
        self.assertEqual(len(self.dones()), 1)

    def roundtrip(self, review=None):
        self.apin = self.write(encode(evidence(self.pin, EXT, review)))
        before = self.files()
        done = self.finalize()
        self.assertEqual(done["checkpoint"], "output " + self.pin + " acceptance " + self.apin)
        self.assertEqual(self.finalize(), done)
        self.assertEqual(len(self.dones()), 1)
        self.assertEqual(self.files(), before)

    def test_accepts_extended_checks_then_reads_back(self):
        self.roundtrip()

    def test_accepts_extended_reasons_then_reads_back(self):
        self.roundtrip({"reasons": "starter and opened fail as expected"})

    def test_rejects_partial_unknown_or_loose_extended_evidence(self):
        bad = [
            evidence(self.pin, EXT, drop=("candidate",)),
            evidence(self.pin, EXT, drop=("starter",)),
            evidence(self.pin, EXT, drop=("opened",)),
            evidence(self.pin, {"candidate": {"ok": True}}),
            evidence(self.pin, dict(EXT, extra=True)),
            evidence(self.pin, dict(EXT, candidate={"ok": False})),
            evidence(self.pin, dict(EXT, starter={"ok": True})),
            evidence(self.pin, dict(EXT, opened={"ok": True})),
            evidence(self.pin, dict(EXT, candidate={"ok": 1})),
            evidence(self.pin, dict(EXT, starter={"ok": 0})),
            evidence(self.pin, dict(EXT, opened={"ok": None})),
            evidence(self.pin, dict(EXT, candidate=True)),
            evidence(self.pin, dict(EXT, starter=None)),
            evidence(self.pin, dict(EXT, opened=[])),
            evidence(self.pin, dict(EXT, candidate={})),
            evidence(self.pin, dict(EXT, candidate={"ok": True, "extra": 1})),
            evidence(self.pin, dict(EXT, passed=False)),
            evidence(self.pin, dict(EXT, passed=1)),
            evidence(self.pin, EXT, {"reasons": ""}),
            evidence(self.pin, EXT, {"reasons": 1}),
            evidence(self.pin, EXT, {"reasons": None}),
            evidence(self.pin, EXT, {"reasons": ["x"]}),
            evidence(self.pin, EXT, {"extra": "x"}),
            evidence(self.pin, EXT, rdrop=("actor",)),
            evidence(self.pin, EXT, rdrop=("verdict",)),
            evidence(self.pin, review={"reasons": "old schema has none"}),
            evidence(self.pin, drop=("passed",)),
            evidence(self.pin, rdrop=("checks",)),
        ]
        for ev in bad:
            with self.subTest(ev=ev), self.assertRaises(ValueError):
                self.finalize(apin=self.write(encode(ev)))
        self.assertUntouched()

    def test_readback_revalidates_extended_schema(self):
        bad = self.write(encode(evidence(self.pin, dict(EXT, starter={"ok": True}))))
        self.task.guard(1)
        self.task.step("done", 1, "output " + self.pin + " acceptance " + bad)
        with self.assertRaisesRegex(ValueError, "Checks failed"):
            self.finalize(apin=bad)
        self.assertEqual(len(self.dones()), 1)

    def test_rejects_acceptance_changed_during_validate(self):
        swapped = encode(evidence(self.pin, EXT))

        def swapping(files):
            validate(files)
            self.write(swapped)

        with self.assertRaisesRegex(ValueError, "Acceptance receipt mismatch"):
            self.finalize(check=swapping)
        self.assertUntouched()

    def test_rejects_acceptance_changed_after_guard(self):
        swapped = encode(evidence(self.pin, EXT))
        real = Delivery.guard

        def guard_then_swap(task, attempt):
            result = real(task, attempt)
            self.write(swapped)
            return result

        with mock.patch.object(Delivery, "guard", autospec=True, side_effect=guard_then_swap), \
                self.assertRaisesRegex(ValueError, "Acceptance receipt mismatch"):
            self.finalize()
        self.assertUntouched()

    def test_detailed_probe_receipt(self):
        probes = dict(candidate=dict(ok=True, actions=5, cases=441, states=88),
                      starter=dict(ok=False, path=[], expected=[1], got=[0]),
                      opened=dict(ok=False, path=[], expected=[2], got=[1]))
        self.apin = self.write(encode(evidence(self.pin, probes, {"reasons": "reviewed"})))
        self.assertEqual(self.finalize()["state"], "done")
        self.assertEqual(self.finalize()["state"], "done")
        self.assertEqual(len(self.dones()), 1)
