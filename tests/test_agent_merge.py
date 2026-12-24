import unittest

from ci.agent_merge import CHECKS, eligible


class AgentMerge(unittest.TestCase):
    def test_only_development(self):
        sha = "a" * 40
        ok = dict(repository="dennie-seth/zeroth-factory", base="dev", head=sha,
                  reviews={"codex": sha, "claude": sha},
                  checks={name: (sha, "success") for name in CHECKS},
                  paths=["zeroth/retrieval.py"], current=True, resolved=True,
                  paused=False, authorized=True, independent=True, complete=True)
        self.assertEqual(len(CHECKS), 6)
        self.assertTrue(eligible(**ok))
        for change in [
            dict(base="main"), dict(base="refs/heads/main"), dict(base="Dev"),
            dict(repository="fork/zeroth-factory"), dict(head="b" * 40),
            dict(reviews={"claude": sha}), dict(reviews={"codex": sha, "claude": "b" * 40}),
            dict(checks={}), dict(checks={**ok["checks"], "sender": (sha, "skipped")}),
            dict(checks={**ok["checks"], "receiver": ("b" * 40, "success")}),
            dict(paused=None), dict(paused=True), dict(current=False), dict(resolved=False),
            dict(authorized=1), dict(complete=False), dict(independent=False), dict(paths=[]),
        ]:
            with self.subTest(change=change):
                self.assertFalse(eligible(**{**ok, **change}))
        for path in [".github/workflows/verify.yml", "ci/agent_merge.py", "CLAUDE.md",
                     "docs/AGENTS.md", "docs/integration.md", "../x", "ROADMAP.md",
                     "CONSTITUTION.md", ".github/CODEOWNERS", "SECURITY.md"]:
            self.assertFalse(eligible(**{**ok, "paths": ["a.py", path]}))
