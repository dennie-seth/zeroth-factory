import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from zeroth.journal import digest, run, verify


class LossTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "trials.db"

    def execute(self, sql, *args):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(sql, args)

    def blocked(self):
        for operation in (verify, run):
            with self.assertRaises((ValueError, sqlite3.Error)):
                operation(self.path)

    def test_partial_loss(self):
        for index in range(3):
            with self.subTest(index=index):
                self.path = self.path.with_name(f"{index}.db")
                ids = [run(self.path)["run_id"] for _ in range(3)]
                self.execute("DELETE FROM trials WHERE run_id=?", ids[index])
                self.blocked()

    def test_legacy(self):
        self.execute("CREATE TABLE trials(run_id TEXT PRIMARY KEY, evidence TEXT, sha256 TEXT)")
        self.blocked()

    def test_zero_byte_loss(self):
        self.path.touch()
        self.blocked()

    def test_atomic_first_write_and_rollback(self):
        with patch("zeroth.journal.link", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, run, self.path)
        self.assertFalse(self.path.exists())
        run(self.path)
        with patch("zeroth.journal.link", side_effect=[self.tip(), RuntimeError]):
            self.assertRaises(RuntimeError, run, self.path)
        self.assertEqual(verify(self.path)["runs"], 1)

    def tip(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT tip FROM head").fetchone()[0]

    def test_concurrent_first_write(self):
        with ThreadPoolExecutor(4) as pool:
            ids = {row["run_id"] for row in pool.map(run, [self.path] * 4)}
        self.assertEqual(len(ids), 4)
        self.assertEqual(verify(self.path)["runs"], 4)

    def test_manifest_loss(self):
        for sql in ("DELETE FROM manifest WHERE seq=2", "DELETE FROM head",
                    "UPDATE manifest SET seq=4 WHERE seq=1",
                    "UPDATE head SET total=1", "UPDATE manifest SET previous='x'",
                    "DELETE FROM manifest WHERE seq=3"):
            with self.subTest(sql=sql):
                self.path = self.path.with_suffix(self.path.suffix + "x")
                for _ in range(3):
                    run(self.path)
                self.execute(sql)
                self.blocked()

    def test_truncation(self):
        run(self.path)
        self.path.write_bytes(self.path.read_bytes()[:512])
        self.blocked()

    def test_rewritten_record(self):
        run(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            original = db.execute("SELECT evidence FROM trials").fetchone()[0]
        for field in ("contract", "run_id", "observations", "utc"):
            with self.subTest(field=field):
                data = json.loads(original)
                del data[field]
                raw = json.dumps(data)
                self.execute("UPDATE trials SET evidence=?,sha256=?", raw, digest(raw))
                self.blocked()
