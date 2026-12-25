import sqlite3
from datetime import date
import unittest

from zeroth.evening import Later, account, collect, window


class Evening(unittest.TestCase):
    def test_overlaps_and_spanning_midnight(self):
        report = account(100, 200, [(80, 115, "manual", "end"), (110, 140, "auto", "end"),
                                    (190, 210, "auto", "end")],
                         [(130, 165, "quota"), (160, 170, "quota")])
        self.assertEqual(report["starts"], {"auto": 2})
        self.assertEqual(report["finishes"], {"auto/end": 1, "manual/end": 1})
        self.assertEqual((report["active"], report["blocked"], report["unknown"]), (50, 30, 20))
        self.assertEqual(report["gaps"], [[140, 170, "quota"], [170, 190, "unattributed"]])

    def test_unreported_is_not_idle(self):
        report = account(0, 100, [(10, 20, "auto", "open")])
        self.assertEqual((report["blocked"], report["unknown"], report["finishes"]), (0, 90, {}))
        with self.assertRaises(ValueError):
            account(0, 100, [(20, 10, "auto", "end")])

    def test_retry_independently_across_restart(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        calls = []
        day = date(2026, 12, 25)
        self.assertEqual(window(day)[1], window(date(2026, 12, 26))[0])

        def read(name, exc=None):
            def job(*_):
                calls.append(name)
                if exc:
                    raise exc
                return name
            return job

        jobs = {"a": read("a", Later("quota", 2000)), "b": read("b", TimeoutError()), "c": read("c")}
        r = collect(db, day, jobs, lambda: 1000)
        self.assertEqual([r[x]["due"] for x in jobs], [2000, 1300, 0])
        jobs = {x: read(x) for x in jobs}
        for t in (1299, 1300, 1999, 2000, 3000):
            r = collect(db, day, jobs, lambda: t)
        self.assertEqual(calls, list("abcba"))
        self.assertEqual([r[x]["result"] for x in jobs], list("abc"))

    def test_late_reader_cannot_replace_newer_result(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        day = date(2026, 12, 25)

        def slow(*_):
            collect(db, day, {"a": lambda *_: "new"}, lambda: 400)
            return "old"

        result = collect(db, day, {"a": slow}, lambda: 100)
        self.assertEqual(result["a"]["result"], "new")
