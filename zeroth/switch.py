"""Planning-only A-B-A project switch check (Python 3.11 stdlib only).

Wraps isolation.rehearse (unchanged) and intake (unchanged). It runs no commands and
uses no network. Its only writes are isolation's disposable copies. A pass is a planning
check only. It is not approval, authority, a build, production readiness or a preview.
See docs/switch.md.
"""
from __future__ import annotations

import os
import re

from zeroth import intake, isolation
from zeroth.isolation import IsolationError, Manifest, Snapshot

_HEX64 = re.compile(r"[0-9a-f]{64}")
_BRIEF = "brief.json"
_SEQ = ["A", "B", "A"]
_CODES = {"digest mismatch": "pin-mismatch", "expired": "expired",
          "foreign project or stale charter/revision": "foreign-or-stale",
          "paused or unknown pause state": "paused"}


def check(a, b, *, pin_a, pin_b, clock, paused, temp_base=None) -> dict:
    """Run A-B-A and revalidate each fresh copy's brief. Raise IsolationError(code) on any doubt."""
    if type(a) is not Snapshot or type(b) is not Snapshot:
        raise IsolationError("bad-snapshot")
    if type(a.manifest) is not Manifest or type(b.manifest) is not Manifest:
        raise IsolationError("bad-manifest")
    for p in (pin_a, pin_b):
        if type(p) is not str or not _HEX64.fullmatch(p):
            raise IsolationError("bad-pin")
    if pin_a == pin_b:
        raise IsolationError("same-draft-pin")
    if not (callable(clock) and callable(paused)):
        raise IsolationError("bad-callable")
    for s in (a, b):
        try:
            has = _BRIEF in s.manifest.files
        except Exception:
            has = False
        if not has:
            raise IsolationError("missing-brief")

    snaps = {"A": (a, pin_a), "B": (b, pin_b)}
    done: list[str] = []
    failed: list[str] = []

    def fail(code: str):
        failed.append(code)
        raise IsolationError(code)

    def visit(label, work):
        if failed or len(done) >= len(_SEQ) or label != _SEQ[len(done)]:
            fail("bad-sequence")
        snap, pin = snaps[label]
        m = snap.manifest
        try:
            data = isolation._read(os.path.join(work, _BRIEF))
        except Exception:
            fail("brief-read")
        try:
            text = data.decode("utf-8", "strict")
        except UnicodeDecodeError:
            fail("brief-encoding")
        try:
            d = intake.draft(text)
        except Exception:
            fail("brief-invalid")
        try:
            now = clock()
        except Exception:
            fail("clock")
        if type(now) is not int:
            fail("clock")
        try:
            halt = paused()
        except Exception:
            fail("paused")
        if halt is not False:
            fail("paused")
        try:
            intake.revalidate(d, trusted_digest=pin, project_id=m.project_id,
                              charter_digest=m.charter_digest, source_revision=m.revision,
                              now=now, paused=halt)
        except intake.IntakeError as e:
            fail(_CODES.get(str(e), "brief-rejected"))
        except Exception:
            fail("brief-rejected")
        done.append(label)

    try:
        summary = isolation.rehearse(a, b, visit, paused=paused, temp_base=temp_base)
    except IsolationError as e:
        raise IsolationError(failed[0] if failed and str(e) == "callback-error" else str(e)) from None
    except Exception:
        raise IsolationError("io-error") from None
    if failed or done != _SEQ:
        raise IsolationError("incomplete-visits")
    if (type(summary) is not dict or summary.get("status") != "ok"
            or summary.get("sequence") != _SEQ or summary.get("checks") != list(isolation.REQUIRED)):
        raise IsolationError("incomplete-checks")
    out = dict(summary)
    out["planning_only"] = True
    out["grants"] = []
    return out
