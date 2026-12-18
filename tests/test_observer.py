import json
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from zeroth.mailbox import AUTHOR, REVIEWER, initialize, step


class ObserverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "queue.sqlite"
        self.now = int(time.time())
        self.rev = "b" * 40
        initialize(self.path, self.now + 600)
        self.key = self.act("submit", AUTHOR, age=450)

    def act(self, action, actor=REVIEWER, age=0, result=None):
        return step(self.path, action, actor=actor, revision=self.rev, ready=True,
                    result=result, clock=lambda: self.now - age)

    def check(self, expected, due=100):
        before = self.path.read_bytes()
        result = subprocess.run(
            [sys.executable, "-m", "zeroth.observe", "--db", str(self.path),
             "--key", self.key, "--due", str(self.now + due)],
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(result.returncode, 0 if expected == "delivered" else 1,
                         result.stderr or result.stdout)
        self.assertEqual(json.loads(result.stdout)["status"], expected)

    def test_fresh_heartbeat_without_delivery(self):
        self.act("claim")
        self.act("ack")
        self.act("sweep", "coordinator")
        self.check("pending")
        self.check("overdue", -1)
        self.act("finish", result="pass")
        self.check("late", -1)
        self.check("delivered")

    def test_rejection_is_not_a_success(self):
        self.act("claim")
        self.act("ack")
        self.act("finish", result="fail")
        self.act("sweep", "coordinator")
        self.check("rejected")

    def test_missing_evidence(self):
        self.check("no-sweep")
        self.act("sweep", "coordinator")
        self.act("claim")
        self.act("ack")
        self.act("finish", result="pass")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM events WHERE action='received'")
        self.check("inconsistent")
        self.key = "0" * 64
        self.check("missing")

    def test_stale_sweep_and_expired_lease(self):
        self.now -= 400
        self.act("claim")
        self.act("sweep", "coordinator")
        self.check("stale-sweep", 500)
        self.now += 400
        self.act("sweep", "coordinator")
        self.check("quarantined")
