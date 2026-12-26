import unittest

from zeroth.standby import advance, classify, refill


class StandbyTests(unittest.TestCase):
    def test_finite_pool(self):
        catalog = list("abcdefgh")
        jobs = dict(a="running", b="done", c="held", d="waiting", e="ready")
        self.assertEqual(refill(catalog, jobs), list("fgh"))
        self.assertEqual(refill(catalog, dict.fromkeys("abc", "ready")), [])
        self.assertEqual(refill(catalog, {}), list("abcde"))
        self.assertEqual(refill(catalog, dict.fromkeys(catalog, "done")), [])

    def test_capacity_is_separate_from_activity(self):
        args = dict(fresh=True, activity=False, pending=True, eligible=True, capacity="unknown")
        self.assertEqual(classify(**args), "possible-idle")
        for changes, expected in [
            (dict(capacity="available"), "confirmed-idle"),
            (dict(capacity="waiting"), "blocked"),
            (dict(fresh=False), "unknown"), (dict(activity=True), "active"),
            (dict(activity=None), "unknown"), (dict(pending=False), "unknown"),
            (dict(eligible=False, capacity="available"), "possible-idle"),
        ]:
            self.assertEqual(classify(**(args | changes)), expected)

    def test_confirmed_blocker_stops_idle_alerts_until_work_can_resume(self):
        args = dict(fresh=True, activity=False, pending=True, eligible=False, capacity="unknown")
        self.assertEqual(classify(**args), "possible-idle")
        for reason in ("all-held", "owner-decision"):
            state = classify(**args, blocker=reason)
            self.assertEqual(state, "blocked")
            prior, _ = advance(None, 0, "possible-idle")
            for now in range(180, 3780, 180):
                prior, events = advance(prior, now, state)
                self.assertEqual(events, [])
            prior, events = advance(prior, 3780, "confirmed-idle")
            self.assertEqual((prior["since"], events), (3780, []))

    def test_blocker_requires_consistent_evidence(self):
        args = dict(fresh=True, activity=False, pending=True, eligible=False,
                    capacity="available", blocker="all-held")
        for changes, expected in [
            (dict(activity=True), "active"), (dict(activity=None), "unknown"),
            (dict(fresh=False), "unknown"), (dict(pending=False), "unknown"),
            (dict(eligible=True), "unknown"), (dict(blocker="unexpected"), "unknown"),
            (dict(blocker=False), "unknown"), (dict(blocker=None), "possible-idle"),
        ]:
            self.assertEqual(classify(**(args | changes)), expected)

    def test_one_day_with_handoff_and_restarts(self):
        prior, notices, total = None, [], 0
        for now in range(0, 86401, 300):
            state = "active" if now == 7200 else "possible-idle" if now < 1800 else "confirmed-idle"
            prior, events = advance(prior, now, state)
            self.assertEqual(advance(prior, now, state), (prior, []))
            notices.extend((now, e) for e in events)
            total += prior["seconds"]
        self.assertEqual(total, 86400)
        self.assertEqual(notices, [(900, "diagnose"), (1800, "recover"), (3600, "alert"),
                                   (8400, "diagnose"), (9300, "recover"), (11100, "alert")])

    def test_missing_time_never_counts_as_idle(self):
        first, _ = advance(None, 10, "possible-idle")
        later, events = advance(first, 3610, "possible-idle")
        self.assertEqual((later["interval"], later["since"], events), ("unknown", 3610, []))
        with self.assertRaises(ValueError):
            advance(later, 1, "active")
