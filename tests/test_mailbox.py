import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from zeroth.mailbox import AUTHOR, REVIEWER, initialize, step


class MailboxTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "queue.db"
        self.rev = "a" * 40
        self.now = 10
        initialize(self.path, 500, quota=2)
        self.key = self.act("submit", AUTHOR)

    def act(self, action, actor=REVIEWER, ready=True, result=None, attempt=1):
        return step(self.path, action, actor=actor, revision=self.rev, ready=ready,
                    clock=lambda: self.now, result=result, attempt=attempt)

    def sweep(self):
        return self.act("sweep", "coordinator")

    def test_duplicate_and_concurrent_claim(self):
        self.assertEqual(self.act("submit", AUTHOR), self.key)

        def claim(_):
            try:
                return self.act("claim")
            except ValueError:
                return "blocked"

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(claim, range(2)), ["claimed", "blocked"])
        self.assertEqual(self.sweep()["remaining"], 1)
        self.assertRaises(ValueError, self.act, "finish", result="pass")
        self.act("ack")
        self.act("finish", result="fail")
        self.assertRaises(ValueError, self.act, "finish", result="pass")
        self.assertEqual(self.sweep()["states"], ["closed"])

    def test_pause_and_readiness(self):
        self.assertRaises(PermissionError, self.act, "pause")
        self.act("pause", "owner")
        self.assertRaises(PermissionError, self.act, "claim")
        self.act("resume", "owner")
        self.assertRaises(PermissionError, self.act, "claim", AUTHOR)
        for ready in (False, None, "unknown"):
            self.assertRaises(PermissionError, self.act, "claim", ready=ready)
        self.assertEqual(self.sweep()["remaining"], 2)
        self.act("claim")
        self.assertRaises(PermissionError, self.act, "ack", ready=False)
        self.act("ack")
        self.act("pause", "owner")
        self.assertRaises(PermissionError, self.act, "finish", result="pass")
        self.act("resume", "owner")
        self.act("finish", result="pass")

    def test_timeout_and_restart(self):
        self.act("claim")
        before = self.sweep()
        self.now += 299
        self.assertEqual(self.sweep()["sha256"], before["sha256"])
        self.now += 1
        self.assertRaises(ValueError, self.act, "ack")
        self.assertEqual(self.sweep()["states"], ["quarantined"])
        self.assertRaises(ValueError, self.act, "claim")
        self.assertRaises(ValueError, self.act, "reconcile", "owner")
        self.act("reconcile", "owner", result="confirmed-unissued")
        self.assertRaises(ValueError, self.act, "reconcile", "owner", result="confirmed-pass")
        self.assertEqual(self.sweep()["remaining"], 2)
        self.act("claim", attempt=2)
        self.assertRaises(ValueError, self.act, "ack")
        self.act("ack", attempt=2)
        self.act("finish", result="pass", attempt=2)
        self.assertEqual(self.sweep()["remaining"], 1)

    def test_lost_response(self):
        self.act("claim")
        self.act("ack")
        self.now += 300
        self.assertEqual(self.sweep()["states"], ["quarantined"])
        self.act("reconcile", "owner", result="confirmed-pass")
        self.assertRaises(ValueError, self.act, "claim")

    def test_revision_and_quota(self):
        self.act("claim")
        self.act("ack")
        with patch("zeroth.mailbox.CRITERIA", "changed"):
            self.assertRaises(ValueError, self.act, "finish", result="pass")
        self.rev = "b" * 40
        self.act("submit", AUTHOR)
        self.assertRaises(PermissionError, self.act, "claim")
        self.rev = "a" * 40
        self.assertRaises(ValueError, self.act, "finish", result="pass")
        self.act("reconcile", "owner", result="confirmed-fail")
        self.rev = "b" * 40
        self.act("claim")
        self.act("ack")
        self.act("finish", result="pass")
        self.rev = "c" * 40
        self.act("submit", AUTHOR)
        self.assertRaises(PermissionError, self.act, "claim")
        self.assertEqual(self.sweep()["remaining"], 0)

    def test_deadline_and_clock(self):
        self.now = 9
        self.assertRaises(ValueError, self.sweep)
        self.now = 500
        self.assertRaises(PermissionError, self.act, "claim")
        self.assertEqual(self.sweep()["states"], ["expired"])

    def test_superseded_work_cannot_return(self):
        self.act("claim")
        self.rev = "b" * 40
        self.act("submit", AUTHOR)
        self.rev = "a" * 40
        self.act("reconcile", "owner", result="confirmed-unissued")
        self.assertRaises(ValueError, self.act, "claim", attempt=2)
        self.rev = "b" * 40
        self.act("claim")

    def test_no_retry_after_expiry(self):
        self.act("claim")
        self.now = 500
        self.sweep()
        self.act("reconcile", "owner", result="confirmed-unissued")
        self.assertEqual(self.sweep()["states"], ["closed"])

    def test_init_never_resets_budget(self):
        self.act("claim")
        self.assertRaises(FileExistsError, initialize, self.path, 1000, 50)
        self.assertEqual(self.sweep()["remaining"], 1)

    def test_rollback_and_frozen_envelope(self):
        self.assertRaises(ValueError, self.act, "claim", result="pass")
        self.assertEqual(self.sweep()["remaining"], 2)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertRaises(sqlite3.IntegrityError, db.execute, "UPDATE work SET envelope='x'")

    def test_cli_restart(self):
        path = self.path.with_name("process.db")
        for action in ("init", "submit", "claim", "ack", "finish", "sweep"):
            cmd = [sys.executable, "-m", "zeroth.mailbox", action, "--db", str(path),
                   "--revision", self.rev]
            if action == "finish":
                cmd.extend(["--result", "pass"])
            out = subprocess.check_output(cmd, timeout=10, text=True)
        self.assertIn('"closed"', out)
