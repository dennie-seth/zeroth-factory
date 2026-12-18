import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from zeroth.trial import CONTRACT, evaluate, observe


class EvaluatorTests(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(evaluate(CONTRACT, observe("healthy")), [])

    def test_wrong_location_only(self):
        self.assertEqual(evaluate(CONTRACT, observe("misplaced")), ["anchor"])

    def test_missing(self):
        for result in (None, {}, [], ""):
            with self.subTest(result=result):
                self.assertEqual(evaluate(CONTRACT, result), ["missing"])

    def test_every_obligation_matters(self):
        for field in ("note_id", "anchor", "author", "reader", "template"):
            result = observe("healthy")
            result[field] = "wrong"
            self.assertEqual(evaluate(CONTRACT, result), [field])
            del result[field]
            self.assertEqual(evaluate(CONTRACT, result), [field])


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "runs.sqlite"

    def cli(self, command, expected=0):
        p = subprocess.run(
            [sys.executable, "-m", "zeroth", command, "--db", str(self.db)],
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(p.returncode, expected, p.stderr)
        return json.loads(p.stdout)

    def test_replay_across_processes_and_repeated_runs(self):
        first = self.cli("demo")
        self.assertTrue(first["ok"])
        self.assertEqual(first["checks"], {"healthy": [], "misplaced": ["anchor"]})
        self.assertNotEqual(first["run_id"], self.cli("demo")["run_id"])
        self.assertEqual(self.cli("verify"), {"ok": True, "runs": 2})

    def test_missing_db(self):
        self.assertFalse(self.cli("verify", 1)["ok"])
        self.assertFalse(self.db.exists())

    def test_modified_evidence(self):
        self.cli("demo")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE trials SET evidence = '{}'")
        self.assertFalse(self.cli("verify", 1)["ok"])

    def test_empty_journal(self):
        self.cli("demo")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM trials")
        self.assertFalse(self.cli("verify", 1)["ok"])

    def test_recompute_even_when_digest_matches(self):
        self.cli("demo")
        with closing(sqlite3.connect(self.db)) as db, db:
            row = json.loads(db.execute("SELECT evidence FROM trials").fetchone()[0])
            row["observations"]["healthy"]["anchor"] = "elsewhere"
            raw = json.dumps(row)
            db.execute("UPDATE trials SET evidence=?, sha256=?",
                       (raw, hashlib.sha256(raw.encode()).hexdigest()))
        self.assertIn("Replayed", self.cli("verify", 1)["error"])
