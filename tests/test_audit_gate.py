import json
import sqlite3
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from zeroth import audit_gate, supervise, team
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


class AuditGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db, self.ev = self.root / "g.db", self.root / "ev"
        self.ev.mkdir()
        g = gmod.Gate.create(self.db, team.plan(TASK, CAT), TASK, CAT)
        self.pid = g.plan_id
        g.close()
        self.live = []

    def review(self, v):
        return {"approve": True, "checked": v["digest"]}

    def go(self, n=1, **cb):
        for _ in range(n):
            g = gmod.Gate.open(self.db)
            try:
                args = {"preflight": lambda i: self.live.pop(0) if self.live else True,
                        "review_plan": self.review, "review_final": self.review,
                        "implement": lambda v: {"artifact": ART, "met": list(v["stage"]["dod"])},
                        **cb}
                res = supervise.advance(g, self.ev, TASK, CAT, (), **args)
            finally:
                g.close()
        return res

    def audit(self, now=50, pid=None, db=None):
        return audit_gate.inspect_run(db or self.db, self.ev, pid or self.pid, 100, now)

    def files(self):
        return {p: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in sorted(self.root.rglob("*")) if p.is_file()}

    def sql(self, q, *a):
        c = sqlite3.connect(self.db)
        with c:
            c.execute(q, a)
        c.close()

    def fail_probe(self, name, target):
        real = getattr(Path, name)
        secret = "synthetic denied " + str(self.root / "private-detail")

        def fake(p, *a, **k):
            if p == target:
                raise PermissionError(13, secret)
            return real(p, *a, **k)
        return mock.patch.object(Path, name, fake)

    def test_delivered_is_verified_bounded_and_read_only(self):
        self.go(3)
        before = self.files()
        s = self.audit()
        self.assertEqual((s["status"], s["state"], s["deadline"], s["verified"], s["total"],
                          s["issues"]), ("delivered", "done", "met", 3, 3, []))
        late = self.audit(now=101)
        self.assertEqual((late["status"], late["deadline"]), ("delivered", "unverifiable"))
        text = json.dumps(s)
        self.assertLess(len(text), 600)
        self.assertNotIn(ART, text)
        self.assertNotIn("synthetic goal", text)
        self.assertEqual(self.files(), before)

    def test_progress_overdue_held_and_paused(self):
        s = self.audit()
        self.assertEqual((s["status"], s["step"], s["deadline"]), ("in_progress", "plan_review", "pending"))
        self.go()
        s = self.audit(now=200)
        self.assertEqual((s["status"], s["step"], s["deadline"], s["verified"]),
                         ("in_progress", "implement:s1", "overdue", 1))
        self.live = [True, False]
        self.assertEqual(self.go()["result"], "held")
        self.assertEqual(self.audit()["status"], "held")
        g = gmod.Gate.open(self.db)
        g.pause()
        g.close()
        before = self.files()
        self.assertEqual(self.audit()["status"], "paused")
        self.assertEqual(self.files(), before)

    def test_stalled_in_flight_and_unknown(self):
        seen = []

        def overlap(v):
            seen.append(self.audit())
            return self.review(v)
        self.go(review_plan=overlap)
        self.assertEqual((seen[0]["status"], seen[0]["step"]), ("stalled", "plan_review"))

        def boom(v):
            raise RuntimeError("synthetic crash")
        self.go(implement=boom)
        s = self.audit(now=300)
        self.assertEqual((s["status"], s["verified"], s["step"], s["deadline"]),
                         ("unknown", 1, "implement:s1", "overdue"))

    def test_failed_and_rejected_runs(self):
        self.go()
        self.go(implement=lambda v: {"artifact": ART, "met": ["docs"]})
        self.assertEqual(self.audit()["status"], "failed")
        self.setUp()
        self.go(review_plan=lambda v: {"approve": False, "checked": v["digest"]})
        self.assertEqual(self.audit()["status"], "rejected")

    def test_missing_drifted_or_forged_evidence_is_fault(self):
        missing = self.root / "none.db"
        self.assertEqual(self.audit(db=missing)["issues"], ["missing ledger"])
        self.assertFalse(missing.exists())
        (self.ev / "00.json").write_bytes(b"{}")
        self.assertEqual(self.audit()["issues"], ["00 evidence without ledger row"])
        (self.ev / "00.json").unlink()
        self.go(3)
        p0, p1 = self.ev / "00.json", self.ev / "01.json"
        keep0, keep1 = p0.read_bytes(), p1.read_bytes()
        p1.unlink()
        before = self.files()
        s = self.audit()
        self.assertEqual((s["status"], s["issues"]), ("fault", ["01 evidence missing"]))
        self.assertEqual(self.files(), before)
        p1.write_bytes(keep1)
        p0.write_bytes(keep0.replace(b'"approve":true', b'"approve":false'))
        self.assertEqual(self.audit()["issues"], ["00 evidence drift"])
        p0.write_bytes(keep0)
        self.assertEqual(self.audit()["status"], "delivered")
        self.sql("UPDATE steps SET receipt=? WHERE seq=1", "c" * 64)
        s = self.audit()
        self.assertEqual((s["status"], s["issues"]), ("fault", ["01 receipt drift"]))
        self.assertEqual(self.audit(pid="d" * 64)["issues"], ["plan digest mismatch"])

    def test_ledger_claiming_done_without_evidence_is_fault(self):
        self.go(2)
        self.sql("UPDATE meta SET state='done'")
        s = self.audit()
        self.assertEqual((s["status"], s["issues"]), ("fault", ["terminal state drift"]))

    def test_unverified_settlement_or_corrupt_pause_blocks_delivery(self):
        self.go(3)
        self.sql("UPDATE steps SET unknown_evidence=? WHERE seq=2", "c" * 64)
        self.assertEqual(self.audit()["status"], "fault")
        self.sql("UPDATE steps SET unknown_evidence=NULL")
        self.sql("UPDATE meta SET paused=2")
        self.assertEqual(self.audit()["status"], "fault")

    def test_started_marker_requires_exact_types(self):
        self.go(3)
        p = self.ev / "00.started.json"
        p.write_bytes(p.read_bytes().replace(b'"seq":0', b'"seq":false'))
        self.assertEqual(self.audit()["status"], "fault")

    def test_pending_row_cannot_claim_a_receipt(self):
        self.live = [True, False]
        self.go()
        self.sql("UPDATE steps SET receipt=?", "c" * 64)
        self.assertEqual(self.audit()["status"], "fault")

    def test_probe_errors_are_bounded_faults(self):
        self.go(3)
        before = self.files()
        cases = (("is_symlink", self.db), ("is_file", self.db),
                 ("is_symlink", self.ev), ("is_dir", self.ev))
        for name, target in cases:
            for now, deadline in ((50, "pending"), (101, "overdue")):
                with self.subTest(probe=name, target=target.name, now=now):
                    with self.fail_probe(name, target):
                        s = self.audit(now=now)
                    self.assertEqual((s["status"], s["deadline"], s["verified"], s["issues"]),
                                     ("fault", deadline, 0,
                                      ["inaccessible ledger or evidence folder"]))
                    text = json.dumps(s)
                    self.assertNotIn("synthetic denied", text)
                    self.assertNotIn("private-detail", text)
                    self.assertNotIn(str(self.root), text)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.audit()["status"], "delivered")

    def test_trusted_arguments_are_required(self):
        with self.assertRaises(ValueError):
            audit_gate.inspect_run(self.db, self.ev, "x", 100, 50)
        with self.assertRaises(ValueError):
            audit_gate.inspect_run(self.db, self.ev, self.pid, 100, True)
        with self.assertRaises(ValueError):
            audit_gate.inspect_run(self.db, self.ev, self.pid, 1.5, 50)


if __name__ == "__main__":
    unittest.main()
