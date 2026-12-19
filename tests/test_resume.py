import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from zeroth.resume import run


class ResumeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "work.sqlite"
        run(self.db, "init", now=1)
        self.step("put", note="Check seed")

    def step(self, action, t=2, attempt=0, key="seed", actor="codex", **kw):
        return run(self.db, action, key=key, actor=actor, revision="a"*40,
                   now=t, attempt=attempt, **kw)

    def test_reset(self):
        self.step("claim")
        self.step("defer", 3, 1, until=30, note="No external action")
        self.step("put", 4, key="more", note="Next")
        self.step("put", 4, key="lead", actor="claude", note="Review")
        self.step("claim", 5, key="lead", actor="claude")
        for key, n in (("seed", 1), ("more", 0)):
            with self.assertRaises(ValueError):
                self.step("claim", 29, n, key=key)
        self.assertEqual(self.step("claim", 30, 1)["checkpoint"], "No external action")
        with self.assertRaises(ValueError):
            self.step("done", 31, 1, note="old reply")
        self.step("done", 31, 2, note="Verified")
        self.assertEqual(self.step("put", 32, note="Check seed")["state"], "done")
        with self.assertRaises(ValueError):
            self.step("claim", 33, 2)

    def test_unknown(self):
        self.step("claim")
        self.step("checkpoint", 3, 1, note="Awaiting receipt")
        with self.assertRaises(ValueError):
            self.step("claim", 2000, 1)
        with self.assertRaises(ValueError):
            self.step("reconcile", 2000, 1, note="unknown")
        self.step("reconcile", 2001, 1, note="verified-done receipt 17")
        self.assertEqual(run(self.db, "status")["jobs"][0]["state"], "done")

    def test_concurrent_claims(self):
        def acquire(_):
            try:
                self.step("claim")
                return 1
            except ValueError:
                return 0
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(acquire, range(8))), 1)

    def test_guards(self):
        with self.assertRaises(sqlite3.Error):
            run(self.db, "init")
        with self.assertRaises(ValueError):
            self.step("claim", actor="claude")
        with self.assertRaises(ValueError):
            run(self.db, "claim", key="seed", actor="codex", revision="b"*40, now=2)
        run(self.db, "pause", now=3)
        with self.assertRaises(ValueError):
            self.step("claim", 3)
        with self.assertRaises(ValueError):
            run(self.db, "resume", now=2)
        run(self.db, "resume", now=4)
        self.step("claim", 5)
        self.step("hold", 6, 1, note="No receipt")
        self.step("reconcile", 7, 1, note="verified-unissued local evidence")
        self.assertEqual(self.step("claim", 8, 1)["attempt"], 2)
