import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from zeroth import isolation
from zeroth.isolation import IsolationError, Manifest, Snapshot, rehearse, verify_snapshot

CHARTER = hashlib.sha256(b"synthetic charter").hexdigest()


def make(root, pid, files, rev="r1"):
    os.mkdir(root)
    for name, data in files.items():
        Path(root, name).write_bytes(data)
    m = Manifest(pid, rev, CHARTER, {n: hashlib.sha256(d).hexdigest() for n, d in files.items()})
    return Snapshot(root, m, m.digest())


def tree(root):
    return {n: Path(root, n).read_bytes() for n in sorted(os.listdir(root))}


def noop(label, work):
    return None


class IsolationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = tmp.name
        self.base = os.path.join(self.t, "scratch")
        os.mkdir(self.base)
        self.a = make(os.path.join(self.t, "a"), "alpha", {"readme.txt": b"alpha\n", "data.json": b"{}"})
        self.b = make(os.path.join(self.t, "b"), "beta", {"readme.txt": b"beta\n", "notes.md": b"# b\n"})

    def go(self, cb=noop, a=None, b=None, **kw):
        kw.setdefault("temp_base", self.base)
        return rehearse(a or self.a, b or self.b, cb, **kw)

    def fails(self, code, cb=noop, **kw):
        with self.assertRaises(IsolationError) as ctx:
            self.go(cb, **kw)
        self.assertEqual(str(ctx.exception), code)
        self.assertEqual(os.listdir(self.base), [])

    def test_aba_success_restores_a_without_b_residue(self):
        orig = (tree(self.a.root), tree(self.b.root))
        seen, dirs = [], []

        def cb(label, work):
            seen.append((label, tree(work)))
            dirs.append(work)
            Path(work, "scratch.tmp").write_bytes(b"x")
            Path(work, "readme.txt").write_bytes(b"edited secret")

        summary = self.go(cb)
        self.assertEqual([s[0] for s in seen], ["A", "B", "A"])
        self.assertEqual(seen[0][1], orig[0])
        self.assertEqual(seen[2][1], orig[0])
        self.assertEqual(seen[1][1], orig[1])
        self.assertNotIn("notes.md", seen[2][1])
        self.assertNotIn("scratch.tmp", seen[2][1])
        self.assertEqual(len(set(dirs)), 3)
        self.assertFalse(any(os.path.lexists(d) for d in dirs))
        self.assertEqual((tree(self.a.root), tree(self.b.root)), orig)
        self.assertEqual(os.listdir(self.base), [])
        text = json.dumps(summary, sort_keys=True)
        self.assertEqual(text, json.dumps(self.go(), sort_keys=True))
        self.assertTrue(text.isascii() and len(text) < 2048)
        for leak in (self.t, "secret", "alpha\\n", "beta\\n"):
            self.assertNotIn(leak, text)

    def test_scratch_leak_outside_visit_fails(self):
        def cb(label, work):
            if label == "B":
                Path(os.path.dirname(work), "leak.tmp").write_bytes(b"x")
        self.fails("scratch-residue", cb)

    def test_callback_writing_original_fails(self):
        def cb(label, work):
            if label == "B":
                Path(self.a.root, "readme.txt").write_bytes(b"tampered")
        self.fails("content-drift", cb)

    def test_content_drift(self):
        Path(self.a.root, "data.json").write_bytes(b"[]")
        self.fails("content-drift")

    def test_extra_and_missing_files(self):
        Path(self.b.root, "extra.txt").write_bytes(b"x")
        self.fails("unexpected-file")
        os.remove(os.path.join(self.b.root, "extra.txt"))
        os.remove(os.path.join(self.b.root, "notes.md"))
        self.fails("missing-file")

    def test_wrong_pins_and_identity(self):
        self.fails("pin-mismatch", a=replace(self.a, pin="0" * 64))
        self.fails("pin-mismatch", a=replace(self.a, manifest=replace(self.a.manifest, revision="r2")))
        m = replace(self.b.manifest, project_id="alpha")
        self.fails("same-project", b=Snapshot(self.b.root, m, m.digest()))
        self.fails("same-pin", b=replace(self.b, pin=self.a.pin))

    def test_overlapping_roots(self):
        before = tree(self.a.root)
        self.fails("overlapping-roots", temp_base=self.a.root)
        self.assertEqual(tree(self.a.root), before)
        nested = make(os.path.join(self.a.root, "nested"), "beta", {"x.txt": b"x"})
        self.fails("overlapping-roots", b=nested)

    def test_symlink_rejected(self):
        outside = Path(self.t, "outside.txt")
        outside.write_bytes(b"alpha\n")
        link = os.path.join(self.a.root, "readme.txt")
        os.remove(link)
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.fails("not-regular")

    def test_hardlink_rejected(self):
        try:
            os.link(os.path.join(self.a.root, "readme.txt"), os.path.join(self.t, "alias.txt"))
        except OSError:
            self.skipTest("hardlinks unavailable")
        self.fails("hardlink")

    def test_executable_data_rejected(self):
        snap = make(os.path.join(self.t, "x"), "xray", {"run.sh": b"#!/bin/sh\n"})
        with self.assertRaises(IsolationError) as ctx:
            verify_snapshot(snap)
        self.assertEqual(str(ctx.exception), "executable")
        if os.name == "posix":
            os.chmod(os.path.join(self.a.root, "data.json"), 0o755)
            self.fails("executable")

    def test_bad_names_rejected(self):
        for name in ("Readme.txt", "con.txt", "a/b", "trailing.", "..", ".hidden", "x" * 70, "caf\u00e9"):
            with self.subTest(name=name), self.assertRaises(IsolationError):
                Manifest("p", "r", CHARTER, {name: CHARTER}).digest()

    def test_pause_fails_closed_and_cleans(self):
        calls = iter([False, False, False, True])
        self.fails("paused", paused=lambda: next(calls, True))

    def test_unknown_pause_blocks_before_callback(self):
        for signal in (None, 0, ""):
            callback = mock.Mock()
            self.fails("paused", callback, paused=lambda: signal)
            callback.assert_not_called()

    def test_link_metadata_guards_on_all_platforms(self):
        import stat
        for attrs, links, error in ((isolation.REPARSE, 1, "not-regular"), (0, 2, "hardlink")):
            fake = mock.Mock(st_mode=stat.S_IFREG, st_file_attributes=attrs, st_nlink=links)
            with mock.patch.object(isolation.os, "lstat", return_value=fake):
                with self.assertRaisesRegex(IsolationError, error):
                    isolation._read("mocked")

    def test_full_revision_and_wrong_charter(self):
        m = replace(self.a.manifest, revision="a" * 64)
        self.assertEqual(self.go(a=Snapshot(self.a.root, m, m.digest()))["status"], "ok")
        self.fails("pin-mismatch", a=replace(self.a, manifest=replace(m, charter_digest="1"*64),
                                             pin=m.digest()))

    def test_callback_error_hides_details(self):
        def cb(label, work):
            if label == "B":
                raise RuntimeError("secret " + work)
        self.fails("callback-error", cb)

    def test_incomplete_checks_fail(self):
        with mock.patch.object(isolation, "REQUIRED", isolation.REQUIRED + ("extra",)):
            self.fails("incomplete-checks")


if __name__ == "__main__":
    unittest.main()
