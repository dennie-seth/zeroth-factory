"""A disputed completion must not release downstream work."""
import tempfile
import unittest
from pathlib import Path

from zeroth.orchestrate import Store


class ConflictTests(unittest.TestCase):
    def test_dispute_blocks_transitive_dependencies_until_cleared(self):
        with tempfile.TemporaryDirectory() as tmp, Store.create(
                Path(tmp)/"jobs.db", store="test", owner="host", now=1, ends_at=500) as db:
            db.configure(1, "host", "local", windows=["slot"], auth_age=90, quota_age=90)
            db.set_budget(1, "host", "*", 4)
            db.observe_auth(1, "local", "ok", 1)
            db.observe_quota(1, "local", "slot", "available", 1)
            for task, deps in [("a", []), ("b", ["a"]), ("c", ["b"]), ("other", [])]:
                spec = dict(id=task, actor="worker", provider="local", callback="test", cost=1,
                            priority=1, min_seconds=1, max_seconds=10, progress_seconds=5,
                            deadline=None, max_attempts=1, payload={}, depends_on=deps,
                            review=False, resources=[])
                db.grant(1, "host", task, db.add(1, spec), 200)

            def run():
                return db.tick(lambda: 2, {"test": lambda _: dict(accepted=True, handle="test")},
                               lambda _: True)["dispatched"]

            a = run()
            db.complete(2, a["dispatch"], "ok", "a"*64)
            b = run()
            db.complete(2, b["dispatch"], "ok", "b"*64)
            db.complete(2, a["dispatch"], "ok", "c"*64)
            other = run()
            self.assertEqual(other["task"], "other")
            db.complete(2, other["dispatch"], "ok", "d"*64)
            self.assertIsNone(run())
            db.clear_conflict(2, "host", a["dispatch"], "e"*64)
            self.assertEqual(run()["task"], "c")
