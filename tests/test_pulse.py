import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from zeroth.pulse import summary, tick


class PulseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "pulse.sqlite"

    def test_gap_and_clock_rollback(self):
        for at in (1, 61, 121, 181):
            row = tick(self.path, at, lambda: ["busy", "busy"])
            self.assertEqual(row["changed"], at == 1)
        self.assertTrue(summary(self.path, 300)["stale"])
        self.assertEqual(tick(self.path, 400, lambda: ["busy"])["gap"], 219)
        report = summary(self.path, 400)
        self.assertEqual(report["sampled_seconds"], {"busy": 180})
        self.assertEqual(report["continuous_seconds"], 0)
        self.assertEqual(report["gap_seconds"], 219)
        with self.assertRaises(ValueError):
            tick(self.path, 399, lambda: [])

    def test_exit_mid_sample_and_recovery(self):
        script = ("from zeroth.pulse import tick\n"
                  "import sys, os\n"
                  "tick(sys.argv[1], 100, lambda: os._exit(71))")
        result = subprocess.run([sys.executable, "-B", "-c", script, str(self.path)],
                                cwd=Path(__file__).resolve().parents[1], timeout=10)
        self.assertEqual(result.returncode, 71)
        self.assertIsNone(tick(self.path, 160, lambda: self.fail("overlap")))
        tick(self.path, 220, lambda: [])
        self.assertEqual(summary(self.path, 220)["counts"], {"interrupted": 1, "observed": 1})

    def test_failure_and_unavailable_reset_coverage(self):
        for i, callback in enumerate((lambda: [], lambda: 1/0, lambda: ["unavailable"],
                                      lambda: [], lambda: ["paused"], lambda: [])):
            tick(self.path, i*60, callback)
        result = summary(self.path, 300)
        self.assertEqual(result["counts"]["failed"], 1)
        self.assertEqual(result["continuous_seconds"], 0)
        self.assertEqual(result["sampled_seconds"], {})

    def test_invalid_signal_collection_breaks_coverage(self):
        for at, value in enumerate(("unavailable", "", b"", {}, {"ok": False}, None)):
            with self.subTest(value=value):
                row = tick(self.path, at, lambda: value)
                self.assertEqual(row["state"], "failed")
                self.assertEqual(row["flags"], ["observer-failed"])
        for at, value in enumerate(([], set(), (), frozenset()), 6):
            self.assertEqual(tick(self.path, at, lambda: value)["state"], "observed")
        self.assertEqual(summary(self.path, 9)["continuous_seconds"], 3)

    def test_bare_signal_midday_invalidates_full_day(self):
        tick(self.path, 0, lambda: [])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO ticks VALUES(?,0,'observed','[]',0)",
                           ((i,) for i in range(45, 43200, 45)))
        tick(self.path, 43200, lambda: "unavailable")
        tick(self.path, 43245, lambda: {"busy"})
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO ticks VALUES(?,0,'observed','[]',0)",
                           ((i,) for i in range(43290, 86401, 45)))
        self.assertEqual(summary(self.path, 86400)["continuous_seconds"], 43155)

    def test_duplicate_and_late_result(self):
        tick(self.path, 0, lambda: [])
        self.assertIsNone(tick(self.path, 0, lambda: []))
        def slow():
            tick(self.path, 161, lambda: [])
            return ["late"]
        with self.assertRaises(ValueError):
            tick(self.path, 60, slow)
        self.assertEqual(summary(self.path, 161)["recent_flags"], [])

    def test_no_error_details_persisted(self):
        tick(self.path, 1, lambda: ["unexpected private details"])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT flags FROM ticks").fetchone()[0],
                             '["observer-failed"]')
