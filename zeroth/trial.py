"""A synthetic two-session fixture and its independent expectations."""

CONTRACT = {
    "version": "note-location/1",
    "required": {
        "note_id": "n-17",
        "author": "A",
        "reader": "B",
        "anchor": "ground_relay",
        "template": "look_up",
    },
}
EXPECTED = {"healthy": [], "misplaced": ["anchor"]}


def observe(case):
    """Simulate a delivery receipt without consulting the evaluator's contract."""
    locations = {"healthy": "ground_relay", "misplaced": "records_room"}
    return {
        "note_id": "n-17",
        "author": "A",
        "reader": "B",
        "anchor": locations[case],
        "template": "look_up",
    }


def evaluate(contract, observed):
    if not isinstance(observed, dict) or not observed:
        return ["missing"]
    return [key for key, value in contract["required"].items()
            if observed.get(key) != value]


def score(observations):
    return {case: evaluate(CONTRACT, result)
            for case, result in observations.items()}
