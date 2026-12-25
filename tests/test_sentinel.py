import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from zeroth.pulse import tick
from zeroth.sentinel import inspect, login_signal


class SentinelTests(unittest.TestCase):
    def test_expiry(self):
        for value in ("", None, "1970-01-02", "not a timestamp"):
            self.assertEqual(login_signal(True, value, 1), "login-unknown")
        expiry = "1970-01-02T01:00:00+01:00"
        self.assertEqual(login_signal(False, expiry, 100), "login-required")
        self.assertEqual(login_signal(True, expiry, 86400), "login-expired")
        self.assertEqual(login_signal(True, expiry, 86399), "login-expiring")
        self.assertEqual(login_signal(True, expiry, 100, warn=60), "login-current")

    def test_independent_clock(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "db"
            self.assertEqual(inspect(path, 1), ["monitor-unreadable"])
            self.assertFalse(path.exists())
            tick(path, 2, lambda: ["quota-unknown"])
            self.assertEqual(inspect(path, 92), [])
            self.assertEqual(inspect(path, 93), ["monitor-stale"])
            tick(path, 122, lambda: ["queue-reconcile", "backup-differs"])
            self.assertEqual(inspect(path, 125), ["backup-differs", "queue-reconcile"])
            self.assertEqual(inspect(path, 110), ["monitor-unreadable"])
