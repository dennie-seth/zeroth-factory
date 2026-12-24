import hashlib, json, os, shutil, tempfile, unittest
from zeroth import intake
from zeroth.isolation import IsolationError, Manifest, Snapshot
from zeroth.switch import check

REV, CH = "a" * 40, "c" * 64


def brief(pid, **kw):
    b = {"project_id": pid, "source_revision": REV, "charter_digest": CH,
         "mechanic": "synthetic mechanic", "experience": "synthetic experience",
         "action": "plan synthetic experiment",
         "consequence": {"metric": "synthetic count", "unit": "count", "before": 1, "after": 2},
         "controls": ["baseline"], "author": "alice", "plan_reviewer": "bob",
         "final_reviewer": "cara", "lead": "lead-dana",
         "capacity": {"max_sessions": 1, "max_hours": 1}, "expires_at": 2000, "interventions": []}
    b.update(kw)
    return json.dumps(b).encode()


def pin(data):
    return intake.draft(data.decode()).digest


class SwitchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="switch-test-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.scratch = os.path.join(self.tmp, "scratch")
        os.mkdir(self.scratch)

    def snap(self, pid, data, rev=REV, charter=CH):
        root = tempfile.mkdtemp(prefix="snap-", dir=self.tmp)
        with open(os.path.join(root, "brief.json"), "wb") as fh:
            fh.write(data)
        m = Manifest(pid, rev, charter, {"brief.json": hashlib.sha256(data).hexdigest()})
        return Snapshot(root, m, m.digest())

    def go(self, a_data=None, b_data=None, a_kw=None, b_kw=None, **kw):
        a_data, b_data = a_data or brief("proj-a"), b_data or brief("proj-b")
        a = self.snap("proj-a", a_data, **(a_kw or {}))
        b = self.snap("proj-b", b_data, **(b_kw or {}))
        args = {"pin_a": pin(brief("proj-a")), "pin_b": pin(brief("proj-b")), "clock": lambda: 1000,
                "paused": lambda: False, "temp_base": self.scratch}
        args.update(kw)
        return check(a, b, **args)

    def fails(self, code, **kw):
        with self.assertRaises(IsolationError) as cm:
            self.go(**kw)
        self.assertEqual(str(cm.exception), code)
        self.assertNotIn("proj", str(cm.exception))
        self.assertEqual(os.listdir(self.scratch), [])

    def test_positive(self):
        r = self.go()
        self.assertIs(r["planning_only"], True)
        self.assertEqual(r["grants"], [])
        self.assertEqual((r["status"], r["sequence"]), ("ok", ["A", "B", "A"]))
        self.assertEqual(r["projects"]["B"]["project_id"], "proj-b")
        self.assertEqual(os.listdir(self.scratch), [])

    def test_foreign_brief_despite_matching_pin(self):
        foreign = brief("proj-a", expires_at=1900)
        self.fails("foreign-or-stale", b_data=foreign, pin_b=pin(foreign))
        self.fails("same-draft-pin", b_data=brief("proj-a"), pin_b=pin(brief("proj-a")))

    def test_stale_pin(self):
        self.fails("pin-mismatch", pin_a=pin(brief("proj-a", expires_at=1500)))

    def test_changed_charter_or_revision(self):
        self.fails("foreign-or-stale", a_kw={"charter": "d" * 64})
        self.fails("foreign-or-stale", b_kw={"rev": "b" * 40})

    def test_expiry_on_return_to_a(self):
        t = iter([1000, 1000, 2000])
        self.fails("expired", clock=lambda: next(t))

    def test_pause(self):
        self.fails("paused", paused=lambda: None)
        self.fails("paused", paused=lambda: 1 / 0)
        n = []
        def clock():
            n.append(1)
            return 1000
        self.fails("paused", clock=clock, paused=lambda: len(n) >= 2)

    def test_cleanup_and_bad_inputs(self):
        self.fails("brief-encoding", b_data=b"\xff\xfe{}")
        self.fails("brief-invalid", b_data=b"{}")
        self.fails("clock", clock=lambda: "1000")
        self.fails("bad-pin", pin_a="x")
        self.fails("bad-callable", clock=None)


if __name__ == "__main__":
    unittest.main()
