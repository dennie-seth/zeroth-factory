import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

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
