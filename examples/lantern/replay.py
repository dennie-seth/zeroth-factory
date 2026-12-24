"""Replay a local Lantern ZIP without executing code from the archive."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import hashlib
import json
import zipfile

from .check import check
from .play import parse

HERE = Path(__file__).resolve().parent


def replay(archive, expected):
    archive = Path(archive)
    if archive.stat().st_size > 1_000_000:
        raise ValueError("Archive too large")
    raw = archive.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Archive digest mismatch")
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(raw)) as package:
        if sorted(package.namelist()) != ["LICENSE", "README.txt", "play.py", "rules.json"]:
            raise ValueError("Unexpected archive contents")
        if any(item.file_size > 65536 for item in package.infolist()):
            raise ValueError("Oversized member")
        engine = (HERE / "play.py").read_bytes()
        if package.read("play.py") != engine:
            raise ValueError("Unapproved engine")
        rules = package.read("rules.json")
        parse(rules)
    with TemporaryDirectory() as folder:
        build = Path(folder)
        (build / "play.py").write_bytes(engine)
        (build / "rules.json").write_bytes(rules)
        return check(build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256", help="Expected digest from an independent record")
    args = parser.parse_args()
    outcome = replay(args.archive, args.sha256)
    print(json.dumps(outcome))
    raise SystemExit(0 if outcome["ok"] else 1)
