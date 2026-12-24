"""Isolated A-B-A rehearsal over two frozen local project snapshots (Python 3.11 stdlib only).

This is not a sandbox for hostile code. The visit callback is trusted host code.
Assumptions and failure codes are listed in docs/isolation.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Mapping, Optional

NAME_RE = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?")
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
REV_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
HEX_RE = re.compile(r"[0-9a-f]{64}")
RESERVED = frozenset({"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(10)})
MAX_FILES, MAX_BYTES = 256, 1 << 20
EXEC_MAGIC = (b"#!", b"MZ", b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
REQUIRED = ("disjoint-roots", "originals-before", "visit-a", "visit-b", "visit-a-again",
            "restore-a", "originals-after", "cleanup")
Callback = Callable[[str, str], object]


class IsolationError(Exception):
    """Fail-closed error. The message is a short code with no paths or file contents."""


@dataclass(frozen=True)
class Manifest:
    project_id: str
    revision: str
    charter_digest: str
    files: Mapping[str, str]  # flat file name -> sha256 hex

    def __post_init__(self) -> None:
        if isinstance(self.files, Mapping):
            object.__setattr__(self, "files", MappingProxyType(dict(self.files)))

    def canonical(self) -> bytes:
        ok = (isinstance(self.project_id, str) and ID_RE.fullmatch(self.project_id)
              and isinstance(self.revision, str) and REV_RE.fullmatch(self.revision)
              and isinstance(self.charter_digest, str) and HEX_RE.fullmatch(self.charter_digest)
              and isinstance(self.files, Mapping) and 0 < len(self.files) <= MAX_FILES)
        if not ok:
            raise IsolationError("bad-manifest")
        for name, digest in self.files.items():
            if not (isinstance(name, str) and NAME_RE.fullmatch(name)
                    and name.split(".")[0] not in RESERVED
                    and isinstance(digest, str) and HEX_RE.fullmatch(digest)):
                raise IsolationError("bad-manifest-entry")
        body = {"charter_digest": self.charter_digest, "files": dict(sorted(self.files.items())),
                "project_id": self.project_id, "revision": self.revision, "schema": 1}
        return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii")

    def digest(self) -> str:
        return hashlib.sha256(self.canonical()).hexdigest()


@dataclass(frozen=True)
class Snapshot:
    root: str
    manifest: Manifest
    pin: str  # independently pinned expected manifest digest


def _attrs(st: os.stat_result) -> int:
    return getattr(st, "st_file_attributes", 0)


def _check_root(path: str) -> os.stat_result:
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or _attrs(st) & REPARSE:
        raise IsolationError("bad-root")
    return st


def _read(path: str) -> bytes:
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or _attrs(st) & REPARSE:
        raise IsolationError("not-regular")
    if st.st_nlink != 1:
        raise IsolationError("hardlink")
    if os.name == "posix" and st.st_mode & 0o111:
        raise IsolationError("executable")
    if st.st_size > MAX_BYTES:
        raise IsolationError("too-large")
    with os.fdopen(os.open(path, os.O_RDONLY | NOFOLLOW), "rb") as fh:
        fs = os.fstat(fh.fileno())
        if (fs.st_dev, fs.st_ino) != (st.st_dev, st.st_ino) or fs.st_nlink != 1:
            raise IsolationError("changed")
        data = fh.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise IsolationError("too-large")
    if data.startswith(EXEC_MAGIC):
        raise IsolationError("executable")
    return data


def verify_tree(root: str, manifest: Manifest) -> dict[str, str]:
    """Require exactly the manifest's files, all regular, unlinked and hash-exact."""
    manifest.canonical()
    _check_root(root)
    names: list[str] = []
    with os.scandir(root) as it:
        for entry in it:
            names.append(entry.name)
            if len(names) > MAX_FILES:
                raise IsolationError("too-many-files")
    if set(names) - set(manifest.files):
        raise IsolationError("unexpected-file")
    if set(manifest.files) - set(names):
        raise IsolationError("missing-file")
    seen = {}
    for name in sorted(manifest.files):
        digest = hashlib.sha256(_read(os.path.join(root, name))).hexdigest()
        if digest != manifest.files[name]:
            raise IsolationError("content-drift")
        seen[name] = digest
    return seen


def verify_snapshot(snap: Snapshot) -> dict[str, str]:
    if not (isinstance(snap.pin, str) and HEX_RE.fullmatch(snap.pin)) or snap.manifest.digest() != snap.pin:
        raise IsolationError("pin-mismatch")
    return verify_tree(snap.root, snap.manifest)


def _key(path: str) -> tuple[str, tuple[int, int]]:
    _check_root(path)
    st = os.stat(path)
    return os.path.normcase(os.path.realpath(path)), (st.st_dev, st.st_ino)


def _within(child: tuple, parent: tuple) -> bool:
    if child[1] == parent[1]:
        return True
    try:
        return os.path.commonpath([child[0], parent[0]]) == parent[0]
    except ValueError:  # e.g. different Windows drives
        return False


def _gate(paused: Optional[Callable[[], bool]]) -> None:
    try:
        stop = paused is not None and paused() is not False
    except Exception:
        stop = True
    if stop:
        raise IsolationError("paused")


def _cleanup(path, parent):
    if not os.path.lexists(path):
        return
    _check_root(path)
    resolved = os.path.realpath(path)
    if not os.path.samefile(os.path.dirname(resolved), parent):
        raise IsolationError("cleanup-boundary")
    shutil.rmtree(resolved)


def _visit(label: str, snap: Snapshot, base: str, callback: Callback, paused) -> dict[str, str]:
    _gate(paused)
    work = tempfile.mkdtemp(prefix="visit-", dir=base)
    try:
        for name in sorted(snap.manifest.files):
            data = _read(os.path.join(snap.root, name))
            if hashlib.sha256(data).hexdigest() != snap.manifest.files[name]:
                raise IsolationError("content-drift")
            fd = os.open(os.path.join(work, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
        seen = verify_tree(work, snap.manifest)
        _gate(paused)
        try:
            callback(label, work)
        except Exception:
            raise IsolationError("callback-error") from None
        _gate(paused)
    finally:
        _cleanup(work, base)
    if os.path.lexists(work) or os.listdir(base):
        raise IsolationError("scratch-residue")
    return seen


def rehearse(a: Snapshot, b: Snapshot, callback: Callback,
             paused: Optional[Callable[[], bool]] = None, temp_base: Optional[str] = None) -> dict:
    """Run a supervised A-B-A rehearsal. Return a summary, or raise IsolationError."""
    try:
        return _rehearse(a, b, callback, paused, temp_base)
    except (OSError, ValueError):
        raise IsolationError("io-error") from None


def _rehearse(a, b, callback, paused, temp_base) -> dict:
    _gate(paused)
    if a.manifest.project_id == b.manifest.project_id:
        raise IsolationError("same-project")
    if a.pin == b.pin:
        raise IsolationError("same-pin")
    ka, kb = _key(a.root), _key(b.root)
    tb = _key(temp_base or tempfile.gettempdir())
    if _within(ka, kb) or _within(kb, ka) or _within(tb, ka) or _within(tb, kb):
        raise IsolationError("overlapping-roots")
    base = tempfile.mkdtemp(prefix="zeroth-iso-", dir=tb[0])
    checks: list[str] = []
    try:
        kz = _key(base)
        if any(_within(x, y) for x, y in ((kz, ka), (kz, kb), (ka, kz), (kb, kz))):
            raise IsolationError("overlapping-roots")
        checks.append("disjoint-roots")
        before = (verify_snapshot(a), verify_snapshot(b))
        checks.append("originals-before")
        first = _visit("A", a, base, callback, paused)
        checks.append("visit-a")
        second = _visit("B", b, base, callback, paused)
        checks.append("visit-b")
        third = _visit("A", a, base, callback, paused)
        checks.append("visit-a-again")
        if third != first or third != before[0] or second != before[1]:
            raise IsolationError("restore-mismatch")
        checks.append("restore-a")
        if (verify_snapshot(a), verify_snapshot(b)) != before:
            raise IsolationError("original-drift")
        _gate(paused)
        checks.append("originals-after")
    finally:
        _cleanup(base, tb[0])
    if os.path.lexists(base):
        raise IsolationError("cleanup-failed")
    checks.append("cleanup")
    if tuple(checks) != REQUIRED:
        raise IsolationError("incomplete-checks")

    def card(s: Snapshot) -> dict:
        m = s.manifest
        return {"charter_digest": m.charter_digest, "files": len(m.files), "manifest_digest": s.pin,
                "project_id": m.project_id, "revision": m.revision}

    return {"checks": list(REQUIRED), "projects": {"A": card(a), "B": card(b)},
            "sequence": ["A", "B", "A"], "status": "ok"}
