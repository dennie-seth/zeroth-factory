import copy
import unittest
from collections.abc import Mapping

from zeroth.trial_route import rehearse, select

IDS = ("pub.lint", "pub.unit")


def good():
    return {"checks": {"pub.lint": True, "pub.unit": True},
            "review": {"complete": True, "verdicts": ("NO CONCERN",)},
            "host": {"authentic": True, "semantically_complete": True,
                     "unambiguous": True, "adverse_findings": 0}}


class Boom(Mapping):
    def __getitem__(self, k): raise RuntimeError("boom")
    def __iter__(self): return iter(("checks",))
    def __len__(self): return 1


class TrialRouteTests(unittest.TestCase):
    def assertRequires(self, ev, code, ids=IDS):
        d = select("B", ev, ids)
        self.assertTrue(d.require_specialist)
        self.assertIn(code, d.reasons)

    def test_arm_a_always_requires(self):
        for ev in (good(), None, {}):
            self.assertEqual(select("A", ev, IDS).reasons, ("ARM_A_FIXED_FULL_REVIEW",))
            self.assertTrue(select("A", ev, IDS).require_specialist)

    def test_b_skips_only_on_exact_evidence(self):
        d = select("B", good(), IDS)
        self.assertFalse(d.require_specialist)
        self.assertEqual(d.reasons, ("B_EXACT_EVIDENCE_SKIP",))
        self.assertEqual(d, select("B", good(), list(reversed(IDS))))

    def test_conflicting_extension_and_default(self):
        self.assertTrue(select().require_specialist)
        for section in (None, "review", "host"):
            ev = good()
            (ev if section is None else ev[section])["concern"] = True
            self.assertRequires(ev, "UNEXPECTED_FIELDS")
        self.assertRequires(good(), "EXPECTED_IDS_INVALID", (" ",))

    def test_invalid_arm_fails_closed(self):
        for arm in ("b", "C", "A ", None, 1, ""):
            self.assertEqual(select(arm, good(), IDS).reasons, ("INVALID_ARM",))

    def test_check_failures_and_truthy_values(self):
        for val, code in ((False, "PUBLIC_CHECK_FAILED"), (1, "CHECK_VALUE_MALFORMED"),
                          ("True", "CHECK_VALUE_MALFORMED"), (None, "CHECK_VALUE_MALFORMED")):
            ev = good(); ev["checks"]["pub.unit"] = val
            self.assertRequires(ev, code)

    def test_check_id_mismatch_and_bad_pins(self):
        ev = good(); ev["checks"]["extra"] = True
        self.assertRequires(ev, "CHECK_IDS_MISMATCH")
        ev = good(); del ev["checks"]["pub.lint"]
        self.assertRequires(ev, "CHECK_IDS_MISMATCH")
        ev = good(); ev["checks"] = {}
        self.assertRequires(ev, "CHECKS_MISSING")
        for ids in ((), ("pub.lint", "pub.lint"), "pub.lint", None, ("", "x"), (1,)):
            self.assertRequires(good(), "EXPECTED_IDS_INVALID", ids)

    def test_review_verdict_must_be_unique_final_no_concern(self):
        bad = (("CONCERN",), ("NO CONCERN", "NO CONCERN"), ("CONCERN", "NO CONCERN"),
               "NO CONCERN", ("NO CONCERN.",), ("no concern",), (), None)
        for v in bad:
            ev = good(); ev["review"]["verdicts"] = v
            self.assertRequires(ev, "REVIEW_VERDICT_NOT_UNIQUE_NO_CONCERN")
        ev = good(); ev["review"]["complete"] = 1
        self.assertRequires(ev, "REVIEW_INCOMPLETE")

    def test_host_attestation(self):
        for key, val, code in (("authentic", 1, "HOST_NOT_AUTHENTIC"),
                               ("unambiguous", None, "HOST_NOT_UNAMBIGUOUS"),
                               ("semantically_complete", False, "HOST_NOT_SEMANTICALLY_COMPLETE"),
                               ("adverse_findings", False, "HOST_FINDINGS_MALFORMED"),
                               ("adverse_findings", "0", "HOST_FINDINGS_MALFORMED"),
                               ("adverse_findings", 2, "HOST_ADVERSE_FINDINGS")):
            ev = good(); ev["host"][key] = val
            self.assertRequires(ev, code)

    def test_malformed_evidence_fails_closed(self):
        self.assertRequires(None, "EVIDENCE_MALFORMED")
        self.assertRequires([good()], "EVIDENCE_MALFORMED")
        ev = good(); ev["host"] = "ok"
        self.assertRequires(ev, "HOST_ATTESTATION_MISSING")
        self.assertRequires({}, "REVIEW_MISSING")
        self.assertRequires(Boom(), "EVIDENCE_EVALUATION_ERROR")

    def test_rehearsal_rollback_restores_baseline(self):
        ev = good(); snap = copy.deepcopy(ev)
        r = rehearse(ev, IDS)
        self.assertTrue(r.baseline.require_specialist)
        self.assertFalse(r.trial.require_specialist)
        self.assertTrue(r.rollback_identical)
        self.assertEqual(r.baseline, r.rollback)
        self.assertEqual(ev, snap)
        bad = good(); bad["checks"]["pub.lint"] = False
        r2 = rehearse(bad, IDS)
        self.assertTrue(r2.trial.require_specialist and r2.rollback_identical)
        self.assertEqual(r2.baseline, r.baseline)
        self.assertEqual(rehearse(ev, IDS), r)


if __name__ == "__main__":
    unittest.main()
