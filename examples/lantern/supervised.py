"""Provider-neutral wiring example for Lantern. Importing never launches a worker.

An operator supplies a new private Delivery, an approved manifest digest, a live
policy check and trusted callbacks. No callbacks or credentials come from queue
messages. Stop on exceptions and reconcile the retained files before acting.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

from zeroth.delivery import Delivery, digest, encode, require, retain
from .check import check
from .play import parse

HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[1] / "docs/trials/lantern.md"
Worker = Callable[[bytes], bytes]
Reviewer = Callable[[bytes], dict]
Policy = Callable[[Delivery, str], None]


def inputs():
    return {p.name: p.read_bytes() for p in
            (PLAN, HERE/"assignment.txt", HERE/"starter.json", HERE/"play.py", HERE/"check.py")}


def manifest(source, revision, worker_id, reviewer_id):
    """Freeze separately, then approve this value outside the writable workspace."""
    require(worker_id and reviewer_id and worker_id != reviewer_id, "Separate reviewers required")
    return digest(encode(dict(revision=revision, maker=worker_id, reviewer=reviewer_id,
                              inputs={name: digest(data) for name, data in source.items()})))


def verify(task, attempt, reviewer_id, policy, stage):
    policy(task, stage)
    task.guard(attempt)
    source = inputs()
    require(manifest(source, task.revision, task.actor, reviewer_id) == task.manifest,
            "Inputs or roles changed")
    return source


def validator(source):
    def validate(files):
        require(set(files) == {"play.py", "rules.json"} and files["play.py"] == source["play.py"],
                "Unexpected artifact")
        require(type(files["rules.json"]) is bytes, "Expected JSON bytes")
        parse(files["rules.json"])
    return validate


def produce(task: Delivery, attempt: int, reviewer_id: str, policy: Policy, worker: Worker):
    """Call once after prepare and claim. Retain the returned digest independently."""
    def preflight():
        return verify(task, attempt, reviewer_id, policy, "produce")

    source = preflight()
    prompt = source["assignment.txt"] + b"\nStarter table:\n" + source["starter.json"]

    def make():
        return {"play.py": source["play.py"], "rules.json": worker(prompt)}

    return task.produce(attempt, make, validator(source), preflight)


def assess(source, rules):
    """Only the frozen engine runs. Never execute files from the returned package."""
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        retain(folder / "play.py", source["play.py"])
        retain(folder / "rules.json", rules)
        return check(folder)


def finish(task: Delivery, attempt: int, output: str, reviewer_id: str,
           policy: Policy, reviewer: Reviewer):
    """Resume at the retained output with an active lease. No worker handle required."""
    source = verify(task, attempt, reviewer_id, policy, "inspect")
    validate = validator(source)
    files = task.inspect(attempt, output, validate)
    candidate = assess(source, files["rules.json"])
    starter = assess(source, source["starter.json"])
    opened = parse(files["rules.json"])
    opened["rooms"][opened["initial"]]["walls"] = []
    faulty = assess(source, encode(opened))
    passed = candidate["ok"] and not starter["ok"] and not faulty["ok"]
    checks = dict(output=output, candidate=candidate, starter=starter, opened=faulty, passed=passed)
    retain(task.root / "verification.json", encode(checks))
    require(passed, "Rejected by behavioral controls")
    request = encode(dict(output=output, checks=digest(encode(checks)), results=checks,
                          rules=files["rules.json"].decode("utf-8"),
                          sources={k: v.decode("utf-8") for k, v in source.items()}))
    retain(task.root / "review-request.json", request)
    verify(task, attempt, reviewer_id, policy, "review")
    verdict = reviewer(request)
    retain(task.root / "review-response.json", encode(verdict))
    require(verdict.get("actor") == reviewer_id, "Wrong reviewer")
    verify(task, attempt, reviewer_id, policy, "accept")
    return task.complete(attempt, output, validate, checks, verdict)
