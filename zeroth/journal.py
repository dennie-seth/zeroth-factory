"""Atomic trial pairs with a separately retained membership record."""

import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .trial import CONTRACT, EXPECTED, observe, score


SCHEMA = {
    "trials": "CREATE TABLE trials (run_id TEXT PRIMARY KEY NOT NULL, "
              "evidence TEXT NOT NULL, sha256 TEXT NOT NULL)",
    "manifest": "CREATE TABLE manifest (seq INTEGER PRIMARY KEY, "
                "run_id TEXT UNIQUE NOT NULL, previous TEXT NOT NULL, expected TEXT NOT NULL)",
    "head": "CREATE TABLE head (id INTEGER PRIMARY KEY CHECK(id=1), "
            "total INTEGER NOT NULL, tip TEXT NOT NULL)",
}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def link(seq, run_id, previous, expected):
    return digest(json.dumps([seq, run_id, previous, expected]))


def replay(run_id, raw, sha256):
    if not isinstance(raw, str) or digest(raw) != sha256:
        raise ValueError("Evidence digest mismatch")
    record = json.loads(raw)
    if (not isinstance(record, dict) or record.get("run_id") != run_id
            or not isinstance(run_id, str) or str(uuid.UUID(run_id)) != run_id
            or record.get("contract") != CONTRACT):
        raise ValueError("Unexpected run or contract")
    utc = record.get("utc")
    if not isinstance(utc, str) or datetime.fromisoformat(utc).tzinfo != timezone.utc:
        raise ValueError("Missing UTC timestamp")
    observations = record.get("observations")
    if not isinstance(observations, dict) or observations.keys() != EXPECTED.keys():
        raise ValueError("Incomplete trial pair")
    checks = score(observations)
    if checks != EXPECTED or record.get("checks") != checks:
        raise ValueError("Replayed checks do not match the required outcomes")


def inspect(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Journal integrity check failed")
    schema = dict(db.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"))
    if db.execute("PRAGMA user_version").fetchone() != (1,) or schema != SCHEMA:
        raise ValueError("Legacy or unexpected journal. Preserve it and use a new --db path.")
    count, tip = 0, ""
    for seq, run_id, previous, expected, raw, sha256 in db.execute("""
        SELECT seq, m.run_id, previous, expected, evidence, sha256
        FROM manifest m LEFT JOIN trials USING(run_id) ORDER BY seq
    """):
        if seq != count + 1 or previous != tip or raw is None:
            raise ValueError("Missing trial or broken manifest")
        replay(run_id, raw, sha256)
        if sha256 != expected:
            raise ValueError("Manifest digest mismatch")
        count, tip = seq, link(seq, run_id, previous, expected)
    if not count or db.execute("SELECT count(*) FROM trials").fetchone() != (count,):
        raise ValueError("Trial membership mismatch")
    if db.execute("SELECT * FROM head").fetchall() != [(1, count, tip)]:
        raise ValueError("Missing or inconsistent journal head")
    return count, tip


def publish(path, writer):
    """Expose a completed first transaction atomically, without overwriting a rival."""
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        stage = Path(temp) / "new.sqlite"
        writer(stage)
        if os.name == "nt":
            os.rename(stage, path)  # Windows refuses an existing destination.
        else:
            os.link(stage, path)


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
    sha = digest(evidence)

    def write(target, fresh=True):
        uri = target.resolve().as_uri() + ("?mode=rwc" if fresh else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True)) as db, db:
            append(db, fresh, run_id, evidence, sha)

    if path.exists():
        write(path, False)
    else:
        try:
            publish(path, write)
        except FileExistsError:
            write(path, False)
    return {"ok": checks == EXPECTED, "run_id": run_id, "checks": checks}


def append(db, fresh, run_id, evidence, sha):
    db.execute("BEGIN IMMEDIATE")
    if fresh:
        for sql in SCHEMA.values():
            db.execute(sql)
        db.execute("PRAGMA user_version=1")
        count, tip = 0, ""
    else:
        count, tip = inspect(db)
    entry = (count + 1, run_id, tip, sha)
    db.execute("INSERT INTO trials VALUES (?,?,?)", (run_id, evidence, sha))
    db.execute("INSERT INTO manifest VALUES (?,?,?,?)", entry)
    db.execute("INSERT OR REPLACE INTO head VALUES (1,?,?)", (count + 1, link(*entry)))


def verify(path):
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        count, _ = inspect(db)
    return {"ok": True, "runs": count}
