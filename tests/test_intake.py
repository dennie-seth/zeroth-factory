import json, unittest
from dataclasses import replace
from zeroth.intake import IntakeError, check_lead_handoff, contract, draft, revalidate

D = "a" * 64


def brief(**kw):
    b = {"project_id": "p1", "source_revision": "a" * 40, "charter_digest": D,
         "mechanic": "grapple swing", "experience": "momentum feels earned",
         "action": "plan swing tuning experiment",
         "consequence": {"metric": "median gap crossings", "unit": "count", "before": 2, "after": 5},
         "controls": ["swing disabled baseline"], "author": "alice", "plan_reviewer": "bob",
         "final_reviewer": "cara", "lead": "lead-dana",
         "capacity": {"max_sessions": 3, "max_hours": 10}, "expires_at": 2000, "interventions": []}
    b.update(kw)
    return json.dumps(b)


def check(d, **kw):
    a = dict(trusted_digest=d.digest, project_id="p1", charter_digest=D,
             source_revision="a" * 40, now=1000, paused=False)
    a.update(kw)
    return revalidate(d, **a)


class DraftTests(unittest.TestCase):
    def test_digest_is_order_independent(self):
        a = draft(brief())
        b = draft(json.dumps(dict(reversed(list(json.loads(brief()).items())))))
        self.assertEqual(a.digest, b.digest)

    def test_revalidate_returns_planning_only_contract(self):
        r = check(draft(brief()))
        c = r["contract"]
        self.assertTrue(c["planning_only"])
        self.assertEqual(c["grants"], [])
        self.assertEqual(c["human_testing"], "unknown")
        self.assertIn("seeded_fault_and_recovery", c["required_evidence"])
        self.assertIn("approval", c["excluded"])
        self.assertIn("publication", c["owner_only_decisions"])

    def test_rejects_bad_briefs(self):
        cons = {"metric": "m", "unit": "u", "before": 1, "after": 2}
        bad = [{}, "not json", brief()[:-1] + ',"lead":"x"}', brief()[:-1] + ',"extra":1}',
               brief(mechanic=["a", "b"]), brief(plan_reviewer="alice"),
               brief(final_reviewer="bob"), brief(lead="worker-7"),
               brief(capacity={"max_sessions": True, "max_hours": 10}),
               brief(capacity={"max_sessions": 0, "max_hours": 10}),
               brief(consequence={**cons, "before": True}),
               brief(consequence={**cons, "before": float("nan")}),
               brief(consequence={**cons, "after": 1}), brief(controls=[]),
               brief(source_revision="abc1234"), brief(expires_at=True), brief(charter_digest="z" * 64), brief(mechanic=" x")]
        for b in bad:
            with self.assertRaises(IntakeError, msg=str(b)[:60]):
                draft(b)
        d = json.loads(brief())
        del d["interventions"]
        with self.assertRaises(IntakeError):
            draft(json.dumps(d))

    def test_recheck_rejections(self):
        d = draft(brief())
        cases = [dict(trusted_digest="b" * 64), dict(project_id="p2"), dict(charter_digest="c" * 64),
                 dict(source_revision="def5678"), dict(now=2000), dict(paused=True),
                 dict(paused=None), dict(now=True)]
        for kw in cases:
            with self.assertRaises(IntakeError, msg=str(kw)):
                check(d, **kw)
        tampered = replace(d, canonical=d.canonical.replace("grapple", "grappl"))
        with self.assertRaises(IntakeError):
            check(tampered)
        with self.assertRaises(IntakeError):
            check(replace(d, canonical=d.canonical + " "))

    def test_foreign_metadata_and_contract_drift(self):
        from unittest.mock import patch
        d = draft(brief())
        with self.assertRaises(IntakeError):
            check(replace(d, project_id="foreign"))
        with patch("zeroth.intake.contract", return_value={"grants": ["new"]}):
            with self.assertRaises(IntakeError):
                check(d)

    def test_unicode_canonical_expansion(self):
        data = json.loads(brief(controls=[str(i) + chr(30028) * 450 for i in range(10)]))
        self.assertEqual(check(draft(json.dumps(data, ensure_ascii=False)))["brief"], data)

    def test_contract_is_a_copy(self):
        contract()["grants"].append("x")
        self.assertEqual(contract()["grants"], [])


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.dg = draft(brief()).digest
        self.ack = {"kind": "lead_ack", "project_id": "p1", "actor": "lead-dana",
                    "draft_digest": self.dg, "handoff_id": "msg-1", "at": 50}

    def run_check(self, **kw):
        return check_lead_handoff({**self.ack, **kw}, project_id="p1", lead="lead-dana",
                                  draft_digest=self.dg, handoff_id="msg-1", sent_at=30, now=90, deadline=80)

    def test_ok(self):
        self.assertTrue(self.run_check())

    def test_rejections(self):
        for kw in [dict(kind="worker_receipt"), dict(actor="worker-1"), dict(project_id="p2"),
                   dict(draft_digest="b" * 64), dict(at=81), dict(at=91), dict(at=29), dict(handoff_id="msg-2"), dict(at=True), dict(extra=1)]:
            with self.assertRaises(IntakeError, msg=str(kw)):
                self.run_check(**kw)


if __name__ == "__main__":
    unittest.main()
