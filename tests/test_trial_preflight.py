"""Unit tests for zeroth.trial_preflight (stdlib unittest, synthetic data only)."""
import unittest

from zeroth.trial_preflight import (OBLIGATIONS, PIN_KEYS, PreflightError, approval_digest,
                                    assert_ready, canonical_digest, preflight)

NOW = 1_800_000_000
PRIOR = "5de42b553e70394f8c29d8660bbb10e51fc3bcb7a338f747aa153a046703efad"
DROP = object()


def h(c):
    return c * 64


def make():
    pins = {k: h(str(i)) for i, k in enumerate(PIN_KEYS)}
    trusted = {"now": NOW, "cutoff": NOW + 3600, "schedule_source": "host-sprint-plan", "paused": False,
               "budget_cap_calls": 40, "max_approval_age": 86400, "plan_digest": h("a"), "pins": pins,
               "reviewers": ["reviewer-1"], "retired_plans": [PRIOR],
               "attestations": dict.fromkeys(OBLIGATIONS, True), "workers_assigned": 0}
    approval = {"decision": "approve", "planner": "planner-1", "reviewer": "reviewer-1", "plan_digest": h("a"),
                "pins_digest": canonical_digest(pins), "approved_at": NOW - 60}
    approval["digest"] = approval_digest(approval)
    phases = [{"arm": a, "outcome": o, "fixtures": h("f")} for a, o in (("A", "fail"), ("B", "pass"), ("A", "fail"))]
    record = {"plan_digest": h("a"), "pins": dict(pins), "approval": approval,
              "schedule": {"source": "host-sprint-plan", "cutoff": NOW + 3600},
              "budget": {"limit_calls": 30, "setup_calls": 6, "worst_case_remaining_calls": 24},
              "policies": dict.fromkeys(OBLIGATIONS, True),
              "rehearsal": {"fixtures": h("f"), "phases": phases, "setup_calls": 5,
                            "regressions_passed": 146, "regressions_failed": 0},
              "controls": {arm: {"primary": "pass", "secondary": "fail", "completed_at": NOW - 120} for arm in "12"}}
    trusted["record_digest"] = canonical_digest(record)
    return record, trusted


CASES = [
    ("r", ("approval", "reviewer"), "planner-1", "self-approval"),
    ("r", ("approval", "reviewer"), "outsider", "independent"),
    ("r", ("approval", "approved_at"), NOW - 90000, "stale"),
    ("r", ("approval", "approved_at"), NOW + 5, "stale"),
    ("r", ("approval", "approved_at"), True, "stale"),
    ("r", ("approval", "digest"), h("0"), "digest mismatch"),
    ("r", ("approval",), DROP, "exact fields"),
    ("r", ("extra",), 1, "exact fields"),
    ("r", ("pins", "selector"), h("9"), "selector"),
    ("r", ("pins", "runner"), DROP, "pins"),
    ("t", ("pins", "runner"), DROP, "trusted pins"),
    ("r", ("budget", "setup_calls"), True, "integer"),
    ("r", ("budget", "worst_case_remaining_calls"), 25, "budget"),
    ("t", ("budget_cap_calls",), 29, "budget"),
    ("t", ("paused",), None, "paused"),
    ("t", ("now",), NOW + 3600, "cutoff"),
    ("t", ("now",), True, "integers"),
    ("t", ("retired_plans",), [h("a")], "retired"),
    ("r", ("plan_digest",), PRIOR, "plan digest"),
    ("r", ("schedule", "source"), "memory", "schedule"),
    ("r", ("rehearsal", "phases", 1, "outcome"), "fail", "rehearsal"),
    ("r", ("rehearsal", "phases", 2, "fixtures"), h("e"), "rehearsal"),
    ("r", ("rehearsal", "regressions_failed"), 1, "regressions"),
    ("r", ("rehearsal", "regressions_failed"), False, "regressions"),
    ("r", ("rehearsal", "setup_calls"), 7, "setup"),
    ("r", ("controls", "2", "secondary"), "pass", "control 2"),
    ("r", ("controls", "1", "completed_at"), NOW + 1, "control 1"),
    ("r", ("policies", "unknown_withholds"), 1, "policies"),
    ("t", ("attestations", "repair_review"), False, "attestations"),
    ("t", ("workers_assigned",), 1, "workers"),
    ("t", ("workers_assigned",), False, "workers"),
]


class PreflightTests(unittest.TestCase):
    def test_changed_planner_cannot_reissue_approval(self):
        r, t = make()
        r["approval"]["planner"] = "substitute"
        r["approval"]["digest"] = approval_digest(r["approval"])
        self.assertRaises(PreflightError, assert_ready, r, t)

    def test_invalid_even_when_host_pinned(self):
        for section, key, value in (("approval", "decision", "reject"),
                                    ("budget", "worst_case_remaining_calls", 0),
                                    ("budget", "setup_calls", 0)):
            r, t = make()
            r[section][key] = value
            r["approval"]["digest"] = approval_digest(r["approval"])
            t["record_digest"] = canonical_digest(r)
            self.assertRaises(PreflightError, assert_ready, r, t)

    def test_happy_path(self):
        record, trusted = make()
        self.assertEqual(preflight(record, trusted), [])
        assert_ready(record, trusted)

    def test_canonical_digest_ignores_key_order(self):
        self.assertEqual(canonical_digest({"a": 1, "b": 2}), canonical_digest({"b": 2, "a": 1}))

    def test_non_dict_inputs_fail_closed(self):
        self.assertTrue(preflight(None, make()[1]))
        self.assertTrue(preflight(make()[0], []))
        with self.assertRaises(PreflightError):
            assert_ready({}, {})

    def test_malformed_or_missing_evidence(self):
        for target, path, value, expect in CASES:
            with self.subTest(target=target, path=path, value=value):
                record, trusted = make()
                node = record if target == "r" else trusted
                for key in path[:-1]:
                    node = node[key]
                if value is DROP:
                    del node[path[-1]]
                else:
                    node[path[-1]] = value
                if target == "r" and path[0] == "approval" and len(path) > 1 and path[-1] != "digest":
                    record["approval"]["digest"] = approval_digest(record["approval"])
                errs = preflight(record, trusted)
                self.assertTrue(any(expect in err for err in errs), errs)


if __name__ == "__main__":
    unittest.main()
