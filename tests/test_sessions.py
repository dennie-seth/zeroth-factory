"""Independent controls for the frozen player session measurement plan."""
import copy
import unittest

from zeroth.sessions import report, report_export


def row(sid, exposure="fresh", **changes):
    return dict(id=sid, player="anon-" + sid[0], project="demo", build="one",
                scenario="route", kind="scripted", exposure=exposure) | changes


def measure(roster, traces, milestones=None, threshold=10000):
    return report(roster, traces, ["M"] if milestones is None else milestones, threshold)


class PlayerSessions(unittest.TestCase):
    def test_optional_timing_preserves_existing_measures(self):
        roster = [row(k) for k in "ABCDE"]
        traces = {"A": [[500, "start"], [550, "input"], [570, "quit"]],
                  "B": [[10, "start"], [50, "retry"], [70, "finish"]],
                  "C": [[1, "start"], [1, "input"]], "D": [[4, "start"]]}
        packet = dict(roster=roster, traces=traces, milestones=[], caveats=[])
        timed = report_export(packet, 50, include_timing=True)
        self.assertEqual(timed, report(roster, traces, [], 50, include_timing=True))
        observed = [(s.pop("elapsed_ms"), s.pop("longest_gap_ms")) for s in timed["sessions"]]
        self.assertEqual(observed, [(70, 50), (60, 40), (0, 0), (0, None), (None, None)])
        self.assertEqual(timed, report_export(packet, 50))
        with self.assertRaises(ValueError):
            report_export(packet | {"caveats": ["gap"]}, 50, include_timing=True)
        with self.assertRaises(ValueError):
            report_export(packet, 50, include_timing="false")

    def test_event_gap_and_progress_stall_are_distinct(self):
        quiet = [[0, "start"], [120, "finish"]]
        active = [[0, "start"], [40, "input"], [80, "input"], [120, "finish"]]
        rows = report([row("A"), row("B")], {"A": quiet, "B": active}, [], 60,
                      include_timing=True)["sessions"]
        self.assertEqual([r["stalls"] for r in rows], [1, 1])
        self.assertEqual([r["longest_gap_ms"] for r in rows], [120, 40])

    def test_export_requires_explicit_empty_caveats(self):
        packet = dict(roster=[row("A")], traces={"A": [[0, "start"], [3, "finish"]]},
                      milestones=["M"])
        self.assertEqual(report_export(dict(packet, caveats=[]), 10000),
                         measure(packet["roster"], packet["traces"]))
        for change in ({}, {"caveats": False}, {"caveats": None}, {"caveats": {}},
                       {"caveats": [], "unresolved": True}):
            with self.assertRaises(ValueError):
                report_export(packet | change, 10000)

    def test_export_cannot_hide_relaunch_gap_or_missing_start(self):
        for reason, traces in [
                ("elapsed_excludes_unknown_gaps", {"A": [[0, "start"], [1, "retry"], [4, "finish"]]}),
                ("launched_without_start", {})]:
            packet = dict(roster=[row("A")], traces=traces, milestones=[],
                          caveats=[dict(session="A", reason=reason)])
            before = copy.deepcopy(packet)
            with self.assertRaisesRegex(ValueError, "reconciliation"):
                report_export(packet, 10000)
            self.assertEqual(packet, before)

    def test_frozen_controls(self):
        roster = [row("A1"), row("A2", "returning"), row("B1"), row("C1", "unknown"), row("D1")]
        traces = {"A1": [[0, "start"], [3000, "M"], [8000, "M"], [13000, "retry"],
                         [15000, "M"], [20000, "finish"]],
                  "A2": [[0, "start"], [1000, "M"], [6000, "finish"]],
                  "B1": [[0, "start"], [11000, "quit"]],
                  "C1": [[0, "start"], [4000, "M"]]}
        before = copy.deepcopy((roster, traces))
        result = measure(roster, traces)
        self.assertEqual(before, (roster, traces))
        self.assertNotIn("anon-", str(result))
        self.assertTrue(result["hold"])
        self.assertEqual(result["sessions"], [
            dict(id=sid, status=status, attempts=a, stalls=s, completion_ms=ms)
            for sid, status, a, s, ms in [
                ("A1", "completed", 2, 1, 20000), ("A2", "completed", 1, 0, 6000),
                ("B1", "abandoned", 1, 1, None), ("C1", "interrupted", 1, 0, None),
                ("D1", "missing", 0, 0, None)]])
        groups = {g["exposure"]: g for g in result["groups"]}
        self.assertEqual(len(groups), 3)
        for cohort, counts in [("fresh", (3, 1, 1, 1, 0, [20000])),
                               ("returning", (1, 1, 0, 0, 0, [6000])),
                               ("unknown", (1, 0, 0, 0, 1, []))]:
            keys = "assigned completed abandoned missing interrupted completion_ms".split()
            self.assertEqual(tuple(groups[cohort][k] for k in keys), counts)

    def test_prior_quit_counts_across_builds(self):
        traces = {"A1": [[0, "start"], [1, "quit"]], "A2": [[3, "start"], [5, "finish"]]}
        for exposure in ("fresh", "unknown"):
            with self.assertRaises(ValueError):
                measure([row("A1"), row("A2", exposure, build="two")], traces)
        for other in (row("A2", "returning", build="two"), row("A2", project="other")):
            result = measure([row("A1"), other], traces)
            self.assertFalse(result["hold"])
            self.assertEqual(len(result["groups"]), 2)
            self.assertEqual(result["sessions"][1]["completion_ms"], 2)

    def test_split_and_hold(self):
        roster = [row("A"), row("B", kind="model"), row("C", kind="human"),
                  row("D", scenario="other"), row("E", build="two")]
        self.assertEqual(len(measure(roster, {})["groups"]), 5)
        self.assertTrue(measure([], {})["hold"])
        self.assertTrue(measure([row("A")], {"A": []})["hold"])

    def test_partial_gap_and_visit_reset(self):
        events = [[0, "start"], [1, "M"], [2, "retry"], [9, "M"], [12, "input"], [32, "M"]]
        result = measure([row("A")], {"A": events}, threshold=10)
        self.assertEqual(result["sessions"][0]["stalls"], 1)
        self.assertTrue(result["hold"])
        result = measure([row("A")], {"A": events[:5] + [[13, "finish"]]}, threshold=10)
        self.assertEqual(result["sessions"][0]["stalls"], 0)

    def test_reject_bad_data(self):
        a = row("A")
        for roster, traces in [([a, a], {}), ([a], {"B": []}), ([a | {"name": "omit"}], {}),
                               ([a], {"A": None}), ([row("A", kind="bot")], {})]:
            with self.assertRaises(ValueError):
                measure(roster, traces)
        for events in ([[1, "finish"]], [[True, "start"]], [[2, "start"], [1, "input"]],
                       [[0, "start"], [1, "start"]], [[0, "start"], [2, "other"]],
                       [[0, "start"], [1, "quit"], [1, "finish"]], [[0, "start"], [1, []]]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                measure([a], {"A": events})
        for milestones, ms in [(["M", "M"], 1), (["retry"], 1), ([], True), ([], 0)]:
            with self.assertRaises(ValueError):
                measure([a], {}, milestones, ms)

    def test_no_raw_input_in_errors(self):
        for roster, traces in [([row("A", player="private text")], {}),
                               ([row("A")], {"private": []}),
                               ([row("A")], {"A": [[0, "start"], [1, "private"]]})]:
            with self.assertRaises(ValueError) as ctx:
                measure(roster, traces)
            self.assertNotIn("private", str(ctx.exception))
