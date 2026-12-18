"""Exercise an offline mailbox across two separate CI runners."""

import argparse
import hashlib
import json
import re
import time
from pathlib import Path


def produce(folder, revision):
    from zeroth.mailbox import AUTHOR, REVIEWER, initialize, step

    folder.mkdir()
    start = int(time.time())
    for case in ("healthy", "stalled"):
        path = folder / (case + ".sqlite")
        initialize(path, start + 1800)
        for offset, action in enumerate(("submit", "claim", "ack", "finish")):
            if case == "stalled" and action == "finish":
                continue
            step(path, action, revision=revision, actor=AUTHOR if not offset else REVIEWER,
                 result="pass" if action == "finish" else None, ready=True,
                 clock=lambda: start - 30 + offset)
        step(path, "sweep", clock=lambda: start)
    print(start)


def receive(folder, revision, start):
    from zeroth.observe import status

    # The expected envelope belongs to the receiver. Neither DB chooses the key or cutoff.
    contract = dict(project="zeroth", task="note-location", attempt=1, author="fixture-author",
                    recipient="fixture-reviewer", operation="review", revision=revision,
                    criteria="c7074f4ad34fcd32b1c1811bdcbaad517ab01e9372dc90b96fb981b05ae02f8c", expires=start + 1800, artifact="zeroth/trial.py",
                    units=1)
    key = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
    now = int(time.time())
    for case, expected in (("healthy", "delivered"), ("stalled", "overdue")):
        path = folder / (case + ".sqlite")
        found = status(path, key, start - 10, now)
        print(f"{case} expected {expected}, observed {found}")
        if found != expected:
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--receive", type=int)
    args = parser.parse_args()
    if not re.fullmatch("[a-f0-9]{40}", args.revision):
        parser.error("Expected a Git revision")
    if args.receive is None:
        produce(args.folder, args.revision)
    else:
        receive(args.folder, args.revision, args.receive)
