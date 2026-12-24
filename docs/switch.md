# zeroth.switch: planning-only A-B-A switch check

`check(a, b, *, pin_a, pin_b, clock, paused, temp_base=None)` calls `isolation.rehearse`.
During each visit to a fresh disposable copy, in the order A, B, A, it does the following:

1. It reads only `brief.json` and decodes it as strict UTF-8.
2. It runs `intake.draft` on the text.
3. It calls `clock()` and `paused()` again for this visit.
4. It runs `intake.revalidate` against that label's draft pin and that snapshot manifest's
   project ID, revision and charter digest.

The check returns the isolation summary plus `planning_only: True` and `grants: []`. It
returns only after all three visits pass and all isolation checks pass.

## Why byte isolation is not enough
Isolation treats files as opaque data. A valid B manifest can contain A's brief, and byte
isolation will still pass. This wrapper also binds each brief's content to its own
project.

## Independent pin trust
- `pin_a` and `pin_b` are intake draft digests.
- Each must come from a trusted channel that is independent of the snapshots and of
  `Snapshot.pin`, which is the manifest digest.
- A matching draft pin alone proves nothing about project identity. The project ID,
  charter and revision are always rechecked against the manifest.
- Identical draft pins are rejected.

## Failure codes
Failures raise `IsolationError` with a short fixed code.

- Input and brief codes: `bad-snapshot`, `bad-manifest`, `bad-pin`, `same-draft-pin`,
  `bad-callable`, `missing-brief`, `brief-read`, `brief-encoding`, `brief-invalid`.
- Revalidation codes: `clock`, `paused`, `pin-mismatch`, `foreign-or-stale`, `expired`,
  `brief-rejected`.
- Sequence codes: `bad-sequence`, `incomplete-visits`, `incomplete-checks`.
- Isolation's own codes pass through unchanged.

Other rules:

- An unknown pause state, or a pause callable that raises, fails closed.
- Expiry is checked on every visit, including the return to A.

## Limits
- The [snapshot trust and cleanup assumptions](isolation.md) apply. Inspect any cleanup failure before retrying.
- This is not a sandbox. `clock` and `paused` are trusted host callables.
- There are no user callbacks, commands or network access. The only writes are
  isolation's disposable copies.
- Only `brief.json` is interpreted. Other files are checked only by isolation hashes.
- It uses `isolation._read` from the unchanged module for safe reads.
- A pass grants nothing. It is not approval, authority, a build, production readiness or a
  preview.

## Tests
Run from the repository root.

    python -B -m unittest discover -s tests -p "test_switch.py"

The tests use only synthetic, disposable snapshots.
