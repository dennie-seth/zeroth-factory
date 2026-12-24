import copy
import unittest
from zeroth.team import plan, revalidate, task_digest

TASK = {"project": "zf", "id": "T1", "revision": "a" * 40, "goal": "ship",
        "stages": [{"id": "s1", "dod": ["tests pass"], "caps": ["edit"]},
                   {"id": "s2", "dod": ["lint clean"], "caps": ["edit", "test"]}],
        "allowed_caps": ["edit", "test"], "budget_remaining": 100, "attempt_cap": 4,
        "escalation_threshold": 2, "base_tier": 1}


def E(i, actor, role, tier, cost, caps=()):
    return {"id": i, "actor": actor, "role": role, "model": "m", "tier": tier, "cost": cost,
            "caps": list(caps), "access": "read" if role == "reviewer" else "write"}


EC = ["edit", "test"]
CAT = [E("r1", "alice", "reviewer", 1, 1), E("r2", "bob", "reviewer", 1, 2),
       E("r3", "carol", "reviewer", 1, 5), E("i1", "alice", "implementer", 1, 3, EC),
       E("i2", "dave", "implementer", 1, 10, EC), E("i3", "erin", "implementer", 2, 20, EC)]


def T(**kw):
    t = copy.deepcopy(TASK); t.update(kw); return t


def F(aid, err="E1", h="b", tier=1, task=TASK, stage="s1"):
    return {"attempt_id": aid, "task_digest": task_digest(task), "stage_id": stage,
            "error_class": err, "artifact_hash": h * 64, "tier": tier}


class TestPlan(unittest.TestCase):
    def test_global_min_with_role_overlap_and_tiebreak(self):
        p = plan(TASK, CAT)
        a = p["allocation"]
        self.assertEqual(p["total_cost"], 13)  # greedy reviewers-first would give 23
        self.assertEqual((a["plan_review"]["id"], a["implement"]["id"], a["final_review"]["id"]),
                         ("r2", "i1", "r3"))
        self.assertEqual(len({a[k]["actor"] for k in a}), 3)
        self.assertEqual(a["plan_review"]["access"], "read")

    def test_ordering_and_dod_preserved(self):
        p = plan(TASK, CAT)
        self.assertEqual([s["id"] for s in p["stages"]], ["s1", "s2"])
        self.assertEqual(p["allocation"]["implement"]["stages"], ["s1", "s2"])
        self.assertEqual(p["stages"][1]["dod"], ["lint clean"])

    def test_deterministic_catalog_order_independent(self):
        self.assertEqual(plan(TASK, CAT), plan(TASK, list(reversed(CAT))))

    def test_revalidate_and_drift(self):
        p = plan(TASK, CAT)
        self.assertEqual(revalidate(p, TASK, CAT), p)
        edited = copy.deepcopy(p); edited["total_cost"] = 1
        self.assertRaises(ValueError, revalidate, edited, TASK, CAT)
        self.assertRaises(ValueError, revalidate, p, T(revision="c" * 40), CAT)
        cat2 = copy.deepcopy(CAT); cat2[4]["cost"] = 9
        self.assertRaises(ValueError, revalidate, p, TASK, cat2)
        self.assertRaises(ValueError, revalidate, p, TASK, CAT, [F("x")])

    def test_duplicate_fingerprints_count_once(self):
        p = plan(TASK, CAT, [F("a1"), F("a2"), F("a1")])
        self.assertEqual((p["attempts_used"], p["unique_failures_at_tier"]), (2, 1))
        self.assertFalse(p["escalated"])

    def test_escalation_next_tier(self):
        p = plan(TASK, CAT, [F("a1"), F("a2", err="E2")])
        self.assertTrue(p["escalated"])
        self.assertEqual((p["required_tier"], p["allocation"]["implement"]["id"]), (2, "i3"))
        self.assertEqual(p["total_cost"], 43)

    def test_escalation_exhausted_blocks(self):
        self.assertEqual(plan(TASK, CAT, [F("a1"), F("a2", err="E2"), F("a3", tier=2)])["required_tier"], 2)
        # With the threshold reduced, one distinct failure on each tier suffices.
        task = T(escalation_threshold=1)
        with self.assertRaisesRegex(ValueError, "no eligible higher tier"):
            plan(task, CAT, [F("a1", task=task), F("a2", task=task, tier=2)])

    def test_unearned_tier(self):
        for tier in (0, 2, 3):
            with self.assertRaises(ValueError):
                plan(TASK, CAT, [F("x", tier=tier)])

    def test_remaining_budget_drift_preserves_history_but_requires_new_approval(self):
        failures = [F("x")]
        original = plan(TASK, CAT, failures)
        revised = T(budget_remaining=90)
        self.assertEqual(plan(revised, CAT, failures)["attempts_used"], 1)
        self.assertRaises(ValueError, revalidate, original, revised, CAT, failures)

    def test_reviewer_capability_and_blank_criterion(self):
        catalog = [dict(e, caps=["edit"]) if e["role"] == "reviewer" else e for e in CAT]
        self.assertRaises(ValueError, plan, TASK, catalog)
        stages = [dict(TASK["stages"][0], dod=["  "]), TASK["stages"][1]]
        self.assertRaises(ValueError, plan, T(stages=stages), CAT)

    def test_attempt_cap_blocks(self):
        fs = [F(f"a{k}", tier=2) for k in range(4)]
        with self.assertRaisesRegex(ValueError, "attempt cap"):
            plan(TASK, CAT, fs)

    def test_bad_receipts(self):
        stale = F("a1", task=T(goal="other"))
        self.assertRaises(ValueError, plan, TASK, CAT, [stale])
        self.assertRaises(ValueError, plan, TASK, CAT, [F("a1"), F("a1", err="E9")])
        self.assertRaises(ValueError, plan, TASK, CAT, [F("a1", stage="zz")])

    def test_rejections(self):
        bad_tasks = [T(extra=1), T(budget_remaining=True), T(revision="A" * 40),
                     T(escalation_threshold=5), T(allowed_caps=["edit", "test", "deploy"]),
                     T(stages=[TASK["stages"][0], TASK["stages"][0]]),
                     T(stages=[{"id": f"s{k}", "dod": ["d"], "caps": ["edit"]} for k in range(33)]),
                     T(stages=[{"id": "s1", "dod": [], "caps": ["edit"]}])]
        for t in bad_tasks:
            self.assertRaises(ValueError, plan, t, CAT)
        writer = copy.deepcopy(CAT); writer[0]["access"] = "write"
        excess = copy.deepcopy(CAT); excess[3]["caps"].append("deploy")
        for c in (writer, excess, CAT + [CAT[0]], CAT + [dict(CAT[0], tier=False)]):
            self.assertRaises(ValueError, plan, TASK, c)

    def test_infeasible_budget_and_actors(self):
        self.assertRaisesRegex(ValueError, "blocked", plan, T(budget_remaining=5), CAT)
        two_actors = [E("r1", "alice", "reviewer", 1, 1), E("i1", "bob", "implementer", 1, 1, EC)]
        self.assertRaises(ValueError, plan, TASK, two_actors)


if __name__ == "__main__":
    unittest.main()
