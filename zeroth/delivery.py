"""Supervised local artifact delivery. Trusted operator supplies code and pinned bytes."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
from pathlib import Path

from . import resume


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def retain(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def require(condition, message):
    if not condition:
        raise ValueError(message)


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


def _probes_ok(checks):
    return all(type(checks[name]) is dict and set(checks[name]) in ({"ok"}, PROBE_KEYS[name])
               and checks[name]["ok"] is want for name, want in PROBES.items())


def require_reviewer(actor, reviewer):
    require(isinstance(reviewer, str) and ACTOR.fullmatch(reviewer) and reviewer != actor,
            "Independent reviewer required")


def require_acceptance(checks, review, output_pin, reviewer):
    """Keep initial delivery and crash recovery on the same strict receipt formats."""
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


@dataclass(frozen=True)
class Delivery:
    root: Path
    key: str
    actor: str
    revision: str
    manifest: str

    def step(self, action, attempt=0, note=""):
        if action in ("init", "pause", "resume", "history", "status"):
            return resume.run(self.root / "queue.sqlite", action)
        return resume.run(self.root / "queue.sqlite", action, key=self.key, actor=self.actor,
                          revision=self.revision, attempt=attempt, note=note)

    def prepare(self):
        self.step("init")
        return self.step("put", note=self.manifest)

    def guard(self, attempt):
        status = self.step("status")
        require(status["clock_ok"] and not status["paused"], "Paused or clock rollback")
        job = next(j for j in status["jobs"] if j["id"] == self.key)
        require((job["revision"], job["actor"], job["message"], job["attempt"]) ==
                (self.revision, self.actor, self.manifest, attempt), "Changed assignment")
        require(job["state"] == "running" and job["deadline"] > status["now"],
                "Inactive lease, reconcile manually")

    def binding(self, attempt):
        return dict(key=self.key, actor=self.actor, revision=self.revision,
                    manifest=self.manifest, attempt=attempt)

    def produce(self, attempt, worker, validate, preflight):
        """One invocation. A failed or interrupted reservation must never auto-retry."""
        self.guard(attempt)
        preflight()
        binding = self.binding(attempt)
        retain(self.root / "reservation.json", encode(binding))
        self.step("checkpoint", attempt, "Reserved. Check retained output before any retry.")
        self.guard(attempt)
        preflight()
        files = worker()
        require(files and all(name.isascii() and name.islower() and
                name.replace(".", "").isalnum() and name.count(".") == 1
                and not name.startswith(".") and not name.endswith(".") for name in files),
                "Invalid package member")
        validate(files)
        build = self.root / "build"
        build.mkdir()
        for name, data in files.items():
            retain(build / name, data)
        receipt = dict(binding, files={k: digest(v) for k,v in files.items()})
        retain(self.root / "output.json", encode(receipt))
        return digest(encode(receipt))

    def inspect(self, attempt, expected, validate):
        """Read-only recovery, no provider handle. Caller pins expected from a separate receipt."""
        binding = self.binding(attempt)
        require((self.root / "reservation.json").read_bytes() == encode(binding),
                "Reservation mismatch")
        raw = (self.root / "output.json").read_bytes()
        require(digest(raw) == expected, "Output receipt mismatch")
        build = self.root / "build"
        require(not build.is_symlink(), "Unexpected link")
        files = {}
        for p in build.iterdir():
            require(p.is_file() and not p.is_symlink(), "Unexpected member")
            files[p.name] = p.read_bytes()
        require(raw == encode(dict(binding, files={k: digest(v) for k,v in files.items()})),
                "Artifact mismatch")
        validate(files)
        return files

    def complete(self, attempt, expected, validate, checks, review):
        self.guard(attempt)
        self.inspect(attempt, expected, validate)
        reviewer = review.get("actor") if type(review) is dict else None
        require_reviewer(self.actor, reviewer)
        require_acceptance(checks, review, expected, reviewer)
        evidence = encode(dict(checks=checks, review=review))
        retain(self.root / "acceptance.json", evidence)
        self.guard(attempt)
        return self.step("done", attempt, "output " + expected + " acceptance " + digest(evidence))
