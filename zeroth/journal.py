"""One complete trial pair per committed SQLite row."""

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone

from .trial import CONTRACT, EXPECTED, observe, score


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run(path):
    observations = {case: observe(case) for case in EXPECTED}
    checks = score(observations)
    run_id = str(uuid.uuid4())
    evidence = json.dumps({
        "run_id": run_id,
        "utc": datetime.now(timezone.utc).isoformat(),
        "contract": CONTRACT,
        "observations": observations,
        "checks": checks,
    }, sort_keys=True)
    path.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS trials (
            run_id TEXT PRIMARY KEY, evidence TEXT NOT NULL, sha256 TEXT NOT NULL
        )""")
        db.execute("INSERT INTO trials VALUES (?,?,?)", (run_id, evidence, digest(evidence)))
    return {"ok": checks == EXPECTED, "run_id": run_id, "checks": checks}


def verify(path):
    count = 0
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for run_id, raw, sha256 in db.execute("SELECT run_id, evidence, sha256 FROM trials"):
            if not isinstance(raw, str) or digest(raw) != sha256:
                raise ValueError("Evidence digest mismatch")
            record = json.loads(raw)
            if (not isinstance(record, dict) or record.get("run_id") != run_id
                    or record.get("contract") != CONTRACT):
                raise ValueError("Unexpected run or contract")
            observations = record.get("observations")
            if not isinstance(observations, dict) or observations.keys() != EXPECTED.keys():
                raise ValueError("Incomplete trial pair")
            checks = score(observations)
            if checks != EXPECTED or record.get("checks") != checks:
                raise ValueError("Replayed checks do not match the required outcomes")
            count += 1
    if not count:
        raise ValueError("No trials to verify")
    return {"ok": True, "runs": count}
