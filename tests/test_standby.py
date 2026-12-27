import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from zeroth.standby import (advance, advance_cumulative, classify, phase_seconds,
                            quiet_coverage, refill, review_window)


class ReviewWindowTests(unittest.TestCase):
    def test_wait_and_earlier_expiry(self):
        options = dict(now=1, expires=72000, checkpoint_seconds=300,
                       zone=timezone.utc, until_hour=10)
        for reset, expected in [(None, None), (0, (36000, 71700)), (38000, (38000, 71700)),
                                (71700, None), (72000, None), (90000, None)]:
            self.assertEqual(review_window(not_before=reset, **options), expected)
        with self.assertRaises(ValueError):
            review_window(not_before=False, **options)

    def test_midnight_checkpoint_and_stale_reset(self):
        options = dict(not_before=1, expires=172800, checkpoint_seconds=300,
                       zone=timezone.utc, until_hour=10)
        self.assertEqual(review_window(now=86099, **options), (86099, 86100))
        for now in (86100, 86399, 86400, 122400):
            self.assertEqual(review_window(now=now, **options), (122400, 172500))
        options["expires"] = 122400
        self.assertIsNone(review_window(now=86100, **options))

    def test_retry_across_both_clock_changes(self):
        try:
            zone = ZoneInfo("Europe/Budapest")
        except ZoneInfoNotFoundError:
            self.skipTest("IANA timezone data unavailable")
        for month, day in [(3, 29), (10, 25)]:
            morning = int(datetime(2026, month, day, 10, tzinfo=zone).timestamp())
            prior = int(datetime(2026, month, day - 1, 23, 59, tzinfo=zone).timestamp())
            options = dict(now=prior, expires=morning + 900, checkpoint_seconds=300,
                           zone=zone, until_hour=10)
            for reset in (prior, morning - 1, morning + 1):
                self.assertEqual(review_window(not_before=reset, **options),
                                 (max(morning, reset), morning + 600))


class QuietCoverageTests(unittest.TestCase):
    def test_quiet_subset_retains_observed_activity_and_receipt_split(self):
        samples = [(t, "active") for t in range(0, 86401, 300)]
        report = quiet_coverage(iter(samples), start=0, end=86400, effective_at=1801,
                                zone=timezone.utc, until_hour=10, first_claim=2000,
                                exhausted_at=35999)
        self.assertEqual(report["quiet"], {
            "before_claim": {"missing": 0, "active": 199},
            "batch": {"missing": 0, "active": 33999},
            "exhausted": {"missing": 0, "active": 1},
        })
        self.assertEqual(sum(x["active"] for x in report["total"].values()), 86400)

    def test_midnight_and_end_are_half_open(self):
        for start, end, effective, expected in [
            (86399, 86401, 0, 1), (36000, 86400, 0, 0), (0, 36000, 36000, 0),
            (0, 172800, 0, 72000), (0, 36000, 35999, 1),
        ]:
            result = quiet_coverage([], start=start, end=end, effective_at=effective,
                                    zone=timezone.utc, until_hour=10)
            self.assertEqual(result["quiet"]["before_claim"], {"missing": expected})

    def test_clock_changes_use_elapsed_seconds(self):
        try:
            zone = ZoneInfo("Europe/Budapest")
        except ZoneInfoNotFoundError:
            self.skipTest("IANA timezone data unavailable")
        for month, day, hours in [(3, 29, 9), (10, 25, 11)]:
            start = int(datetime(2026, month, day, tzinfo=zone).timestamp())
            options = dict(start=start, end=start + 43200, effective_at=0, zone=zone)
            result = quiet_coverage([], until_hour=10, **options)
            self.assertEqual(result["quiet"]["before_claim"]["missing"], hours * 3600)
            with self.assertRaises(ValueError):
                quiet_coverage([], until_hour=2, **options)


class PhaseTests(unittest.TestCase):
    def test_one_interval_across_both_receipts_and_partial_day_edges(self):
        samples = [(t, "active") for t in range(0, 87000, 300)]
        report = phase_seconds(samples, start=10, end=86410, first_claim=90, exhausted_at=180)
        self.assertEqual(report, {
            "before_claim": {"active": 80, "missing": 0},
            "batch": {"active": 90, "missing": 0},
            "exhausted": {"active": 86230, "missing": 0},
        })

    def test_missing_and_unknown_do_not_imply_idle(self):
        samples = [(10, "active"), (20, "unknown"), (40, "active"), (50, "active")]
        report = phase_seconds(samples, start=0, end=60, first_claim=0,
                               exhausted_at=15, tolerance=10)
        self.assertEqual(report["batch"], {"missing": 10, "unknown": 5})
        self.assertEqual(report["exhausted"], {"missing": 30, "active": 10, "unknown": 5})

    def test_boundaries_require_evidence(self):
        for extra, name in [({}, "before_claim"), (dict(first_claim=1), "batch"),
                            (dict(first_claim=1, exhausted_at=2), "exhausted")]:
            report = phase_seconds([], start=10, end=20, **extra)
            self.assertEqual(report[name], {"missing": 10})
        for extra in [dict(exhausted_at=5), dict(first_claim=6, exhausted_at=5),
                      dict(first_claim=False), dict(tolerance=0)]:
            with self.assertRaises(ValueError):
                phase_seconds([], start=0, end=10, **extra)
        for times in [(4, 4), (4, 3)]:
            with self.assertRaises(ValueError):
                phase_seconds([(t, "active") for t in times], start=0, end=10)


class StandbyTests(unittest.TestCase):
    def test_cumulative_marks_exclude_short_unknown_intervals(self):
        sample, notices = None, []
        for minute in range(0, 181, 3):
            state = "unknown" if minute and minute % 45 == 0 else "confirmed-idle"
            sample, marks = advance_cumulative(sample, minute * 60, state)
            notices.extend((minute, m) for m in marks)
            self.assertEqual(advance_cumulative(sample, minute * 60, state), (sample, []))
        self.assertEqual(notices, [(15, 900), (30, 1800), (66, 3600)])
        self.assertEqual(sample["confirmed_seconds"], 9540)
        self.assertEqual(sample["unknown_seconds"], 1260)

    def test_cumulative_confidence_changes(self):
        sample = None
        for i in range(61):
            state = "confirmed-idle" if i % 2 else "possible-idle"
            sample, marks = advance_cumulative(sample, i * 180, state)
            self.assertEqual(marks, [])
        self.assertEqual(sample["unknown_seconds"], 10800)
        for i in range(1, 7):
            state = "possible-idle" if i <= 2 else "confirmed-idle"
            sample, marks = advance_cumulative(sample, 10800 + i * 180, state)
        self.assertEqual(marks, [900])
        self.assertEqual((sample["possible_seconds"], sample["confirmed_seconds"]), (360, 540))

    def test_cumulative_expiry_and_holds(self):
        for interruption, gap, expected in [
            ("unknown", 390, [900]), ("unknown", 391, []),
            ("active", 390, []), ("blocked", 390, []),
        ]:
            sample = None
            for now in (0, 300, 600, 780, 600 + gap, 900 + gap):
                state = interruption if now == 780 else "possible-idle"
                sample, marks = advance_cumulative(sample, now, state)
            self.assertEqual(marks, expected)
            self.assertEqual(sample["possible_seconds"], 900 if expected else 300)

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
