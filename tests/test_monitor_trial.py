import tempfile
import unittest
from pathlib import Path

from zeroth.monitor_trial import check, run
from zeroth.pulse import tick


class TrialTests(unittest.TestCase):
    def test_real_local_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ticks.db"
            tick(path, 1, lambda: [])
            tick(path, 61, lambda: ["receipt-hold"])
            result = run(path, Path(tmp) / "first", 10, lambda: 70, lambda: False)
            self.assertEqual(result["coverage"]["continuous"], 51)
            self.assertFalse(result["coverage"]["coverage_day"])
            self.assertEqual(result["health"], ["receipt-hold"])
            with self.assertRaises(FileExistsError):
                run(path, Path(tmp) / "first", 10, lambda: 70, lambda: False)
            with self.assertRaises(RuntimeError):
                run(path, Path(tmp) / "paused", 10, lambda: 70, lambda: True)
            self.assertFalse((Path(tmp) / "paused/coverage.json").exists())

    def test_day_boundary_and_gap(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ticks.db"
            tick(path, 0, lambda: [])
            with closing(sqlite3.connect(path)) as db, db:
                db.executemany("INSERT INTO ticks VALUES(?,0,'observed','[]',0)",
                               ((i,) for i in range(60, 86401, 60)))
            self.assertTrue(check(path, 0, 86400)["coverage_day"])
            self.assertFalse(check(path, 1, 86400)["coverage_day"])
            self.assertFalse(check(path, 0, 86491)["coverage_day"])
            tick(path, 86500, lambda: [])
            self.assertEqual(check(path, 0, 86500)["continuous"], 0)
