"""Finish a retained delivery after acceptance.json exists but before the queue commit.

For trusted, supervised local operators only. The output and acceptance pins must
come from separate trusted receipts. They are never derived from queue notes, job
text, file prefixes or the files being checked. This module writes no artifacts.
Its only queue write is a single "done" on an active lease.
"""
import json
import re

from .delivery import digest, encode, require

PIN = re.compile(r"[0-9a-f]{64}")
ACTOR = re.compile(r"[a-z][a-z0-9-]{0,31}")
OLD_CHECKS = frozenset({"output", "passed"})
EXT_CHECKS = frozenset({"output", "passed", "candidate", "starter", "opened"})
PROBES = {"candidate": True, "starter": False, "opened": False}
PROBE_KEYS = {
    "candidate": {"ok", "actions", "cases", "states"},
    "starter": {"ok", "path", "expected", "got"},
    "opened": {"ok", "path", "expected", "got"},
}
REVIEW_KEYS = frozenset({"output", "checks", "actor", "verdict"})
EXT_REVIEW_KEYS = REVIEW_KEYS | {"reasons"}


def _job(task, attempt):
    status = task.step("status")
    require(status["clock_ok"] and not status["paused"], "Paused or clock rollback")
    jobs = [j for j in status["jobs"] if j["id"] == task.key]
    require(len(jobs) == 1, "Unknown job")
    job = jobs[0]
    require((job["revision"], job["actor"], job["message"], job["attempt"]) ==
            (task.revision, task.actor, task.manifest, attempt), "Changed assignment")
    return status, job


def _probes_ok(checks):
    return all(type(checks[name]) is dict and set(checks[name]) in ({"ok"}, PROBE_KEYS[name])
               and checks[name]["ok"] is want for name, want in PROBES.items())


def _evidence(task, output_pin, acceptance_pin, reviewer):
    path = task.root / "acceptance.json"
    require(not path.is_symlink() and path.is_file(), "Missing or linked acceptance")
    raw = path.read_bytes()
    require(digest(raw) == acceptance_pin, "Acceptance receipt mismatch")
    value = json.loads(raw)
    require(type(value) is dict and raw == encode(value), "Non-canonical acceptance")
    require(set(value) == {"checks", "review"}, "Unexpected acceptance fields")
    checks, review = value["checks"], value["review"]
    require(type(checks) is dict and set(checks) in (OLD_CHECKS, EXT_CHECKS)
            and checks["output"] == output_pin and checks["passed"] is True, "Checks failed")
    extended = set(checks) == EXT_CHECKS
    require(not extended or _probes_ok(checks), "Checks failed")
    allowed = (REVIEW_KEYS, EXT_REVIEW_KEYS) if extended else (REVIEW_KEYS,)
    require(type(review) is dict and set(review) in allowed
            and ("reasons" not in review
                 or (type(review["reasons"]) is str and review["reasons"].strip()))
            and review["output"] == output_pin and review["checks"] == digest(encode(checks))
            and review["verdict"] == "APPROVE" and review["actor"] == reviewer,
            "Missing independent approval")


def finalize_retained(task, attempt, output_pin, acceptance_pin, reviewer, validate):
    """Commit done once for an active lease, or read back an exactly matching done."""
    require(type(attempt) is int and attempt > 0, "Invalid attempt")
    require(all(isinstance(p, str) and PIN.fullmatch(p) for p in (output_pin, acceptance_pin)),
            "Full trusted pins required")
    require(isinstance(reviewer, str) and ACTOR.fullmatch(reviewer) and reviewer != task.actor,
            "Independent reviewer required")
    note = "output " + output_pin + " acceptance " + acceptance_pin
    status, job = _job(task, attempt)
    if job["state"] == "done":
        require(job["checkpoint"] == note, "Done with other evidence, reconcile manually")
    else:
        require(job["state"] == "running" and job["deadline"] > status["now"],
                "Held, waiting or expired lease, reconcile manually")
    _evidence(task, output_pin, acceptance_pin, reviewer)
    task.inspect(attempt, output_pin, validate)
    if job["state"] == "done":
        return job
    task.guard(attempt)
    _evidence(task, output_pin, acceptance_pin, reviewer)  # recheck right before commit
    return task.step("done", attempt, note)
