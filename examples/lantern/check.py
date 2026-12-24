"""Black-box exploration of the packaged game against the player contract."""
import json
import subprocess
import sys
from pathlib import Path

ACTIONS = ("Left", "Right", "Up", "Down", "r")
INITIAL = (1, 2, False)


def expected(state, action):
    x, y, collected = state
    if action == "r":
        return INITIAL
    if (x, y) == (7, 2):
        return state
    x += (action == "Right") - (action == "Left")
    y += (action == "Down") - (action == "Up")
    if not (0 <= x <= 8 and 0 <= y <= 4) or ((x, y) == (7, 2) and not collected):
        return state
    return x, y, collected or (x, y) == (4, 1)


def check(build):
    frontier = [(INITIAL, [])]
    seen = set()
    cases = 0
    while frontier:
        p = subprocess.run([sys.executable, "-I", "-B", str(build / "play.py"), "--probe"],
                           input="".join(json.dumps(path)+"\n" for _, path in frontier),
                           text=True, capture_output=True, timeout=6, check=True)
        upcoming = []
        for (state, path), line in zip(frontier, p.stdout.splitlines(), strict=True):
            cases += 1
            internal, view = json.loads(line)
            x, y, collected = state
            wanted = [[x, y], [] if collected else [[4, 1]],
                      [] if collected else [[7, 2]], (x, y) == (7, 2)]
            if view != wanted:
                return dict(ok=False, path=path, expected=wanted, got=view)
            pair = (state, internal)
            if pair not in seen:
                seen.add(pair)
                upcoming.extend((expected(state, a), path+[a]) for a in ACTIONS)
        frontier = upcoming
    return dict(ok=True, cases=cases, states=len(seen), actions=len(ACTIONS))


if __name__ == "__main__":
    result = check(Path(sys.argv[1]))
    print(json.dumps(result))
    sys.exit(0 if result["ok"] else 1)
