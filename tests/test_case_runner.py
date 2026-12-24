import json
import math
import unittest

from zeroth.case_runner import CaseError, case_digest, run_cases


def case(i, inp, exp, covers=("OB-1",)):
    return {"id": i, "input": inp, "expected": exp, "covers": list(covers)}


def run(fn, cs):
    return json.loads(run_cases(fn, cs, expected_digest=case_digest(cs)))


def reasons(rep):
    return {r["id"]: r["reasons"] for r in rep["results"]}


class TestCaseRunner(unittest.TestCase):
    def test_pass_deterministic_and_no_raw_data(self):
        cs = [case("a", {"x": "SENTINEL", "n": 2}, 4), case("b", {"x": "", "n": 3}, 6, ["OB-2"])]
        out = run_cases(lambda d: d["n"] * 2, cs, expected_digest=case_digest(cs))
        rep = json.loads(out)
        self.assertTrue(rep["pass"])
        self.assertEqual(rep["obligations"], {"OB-1": True, "OB-2": True})
        self.assertNotIn("SENTINEL", out)
        self.assertEqual(out, run_cases(lambda d: d["n"] * 2, cs, expected_digest=case_digest(cs)))

    def test_negative_control_no_short_circuit(self):
        rep = run(lambda d: d + 1, [case("a", 1, 99), case("b", 2, 3, ["OB-2"])])
        self.assertFalse(rep["pass"])
        self.assertEqual(reasons(rep), {"a": ["mismatch"], "b": ["ok"]})
        self.assertEqual(rep["obligations"], {"OB-1": False, "OB-2": True})

    def test_strict_bool_int_float(self):
        rep = run(lambda d: True, [case("i", 0, 1), case("f", 0, 1.0), case("t", 0, True)])
        self.assertEqual(reasons(rep), {"i": ["mismatch"], "f": ["mismatch"], "t": ["ok"]})

    def test_output_objects_unordered_input_order_kept(self):
        cs = [case("o", {"b": 1, "a": 2}, {"keys": ["b", "a"], "z": 0})]
        self.assertTrue(run(lambda d: {"z": 0, "keys": list(d)}, cs)["pass"])

    def test_mutation_detected_on_exception_without_leak(self):
        def fn(d):
            d.append(1)
            raise ValueError("SECRET-TRACE")
        cs = [case("m", [], None)]
        out = run_cases(fn, cs, expected_digest=case_digest(cs))
        self.assertEqual(reasons(json.loads(out)), {"m": ["exception", "input_mutated"]})
        self.assertNotIn("SECRET", out)
        self.assertEqual(cs[0]["input"], [])

    def test_mutation_cannot_hide_other_failures(self):
        calls = []
        def wrong(d):
            calls.append(1)
            d.append(0)
            return len(calls)
        rep = run(wrong, [case("probe", [], 5)])
        self.assertEqual(reasons(rep)["probe"], ["input_mutated", "mismatch", "nondeterministic"])

    def test_repeated_reference_becomes_independent_json_values(self):
        shared = []
        self.assertTrue(run(lambda d: d[0] is d[1], [case("alias", [shared, shared], False)])["pass"])

    def test_string_budget_and_surrogates(self):
        for data in (["x" * 65536] * 16, chr(0xd800)):
            with self.assertRaises(CaseError):
                case_digest([case("big", data, None)])

    def test_nondeterministic(self):
        calls = []
        def fn(d):
            calls.append(d)
            return len(calls)
        self.assertIn("nondeterministic", reasons(run(fn, [case("n", 0, 1)]))["n"])

    def test_output_invalid(self):
        rep = run(lambda d: (1,) if d == 0 else math.nan, [case("t", 0, [1]), case("n", 1, 0.0)])
        self.assertEqual(reasons(rep), {"t": ["output_invalid"], "n": ["output_invalid"]})

    def test_digest_binding(self):
        calls, cs = [], [case("a", 1, 1)]
        for dg, code in (("0" * 64, "digest_mismatch"), ("ABC", "bad_digest_format")):
            rep = json.loads(run_cases(calls.append, cs, expected_digest=dg))
            self.assertEqual((rep["pass"], rep["error"], rep["results"]), (False, code, []))
        self.assertEqual(calls, [])
        self.assertNotEqual(case_digest([case("a", {"x": 1, "y": 2}, 0)]),
                            case_digest([case("a", {"y": 2, "x": 1}, 0)]))

    def test_validation_rejects(self):
        class D(dict):
            pass
        deep = 0
        for _ in range(100):
            deep = [deep]
        bad = [("invalid_json", [case("a", (1,), 0)]), ("invalid_json", [case("a", math.inf, 0)]),
               ("invalid_json", [case("a", {1: 2}, 0)]), ("invalid_json", [case("a", D(), 0)]),
               ("case_shape", [dict(case("a", 0, 0), more=1)]), ("bad_id", [case("a b", 0, 0)]),
               ("duplicate_id", [case("a", 0, 0), case("a", 0, 0)]), ("bad_covers", [case("a", 0, 0, [])]),
               ("bad_covers", [case("a", 0, 0, ["X", "X"])]), ("too_deep", [case("a", deep, 0)]),
               ("cases_empty", []), ("cases_not_list", {})]
        for code, cs in bad:
            with self.subTest(code=code, cs=repr(cs)[:40]):
                with self.assertRaises(CaseError) as ctx:
                    case_digest(cs)
                self.assertEqual(ctx.exception.args[0], code)
                rep = json.loads(run_cases(lambda d: 1 / 0, cs, expected_digest="0" * 64))
                self.assertEqual((rep["pass"], rep["error"]), (False, code))


if __name__ == "__main__":
    unittest.main()
