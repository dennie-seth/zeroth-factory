# Offline review rehearsal

Use a fresh local database for each exercise. One trusted operator plays every role. The only project is Zeroth and the only operation is a simulated review of the note fixture. The driver never opens artifacts, executes messages, contacts a provider or installs a schedule. A result of `pass` records the operator's input. It supplies no release authority or evidence of an actual review.

Run these commands within 30 minutes of initialization. Substitute a full lowercase Git commit ID for REV in each command. The review lease lasts five minutes from claim and ends at the earlier deadline.

~~~sh
python -m zeroth.mailbox init
python -m zeroth.mailbox submit --revision REV
python -m zeroth.mailbox submit --revision REV
python -m zeroth.mailbox sweep
python -m zeroth.mailbox claim --revision REV
python -m zeroth.mailbox ack --revision REV
python -m zeroth.mailbox finish --revision REV --result pass
python -m zeroth.mailbox sweep
~~~

Both submissions return the same key. The first sweep shows one queued item and one synthetic unit. The last shows one closed review and zero units. Use `--db PATH` consistently to exercise a separate queue. Reinitializing an existing file fails.

## Reconciliation

A sweep runs once. It checks deadlines even with no new event. Compare the returned SHA-256 and event cursor to the previous sweep to suppress redundant notifications. Store the time of the last successful sweep separately from the fingerprint. Even an unchanged sweep updates that timestamp. No background process watches this database.

- `pause` blocks admission, claim, acknowledgment and ordinary completion. Use `resume` within the window. Neither extends a lease.
- A new revision supersedes pending work and quarantines unresolved claims. The driver supplies the revision. It does not track a moving Git branch.
- An expired claim with or without acknowledgment enters quarantine on the next sweep. It retains its reservation and blocks other claims. Never infer from silence that an operation failed.
- After independently checking the outcome, use `reconcile --revision REV --result confirmed-pass` or `confirmed-fail`. A confirmed verdict closes the record.
- Only `confirmed-unissued` returns the unit. If the revision is still current and in time, this creates at most one replacement. Use `--attempt 2` on its claim, acknowledgment, finish and any reconciliation. A second confirmed non-launch ends the exercise. No transition launches work.

## Remaining boundaries

The CLI assumes a ready fake provider. Tests also exercise unavailable and unknown states. Identities, limits and clocks are simulated. Local file owners can alter state. A real coordinator still needs authenticated actors, a protected charter and revision source, provider receipts, a separate audit record, an independent heartbeat observer and explicit approval for scheduling. An offline drill cannot demonstrate billing safety or real provider recovery.

## Independent receipt check

Keep the submission key and the expected delivery deadline outside the worker. Run
`python -m zeroth.observe --db PATH --key KEY --due UNIX_SECONDS` in a separate
process. A zero exit requires a sweep no more than five minutes old and a direct
pass before both deadlines. A heartbeat alone cannot satisfy the check. Inspect
the JSON status for pending, overdue, late, missing, rejected or inconsistent
evidence. Manual reconciliation remains distinct from observed delivery.
The command opens an existing SQLite database read-only and never retries work.

The independent delivery workflow passes two synthetic databases to a second
GitHub-hosted runner. The receiver computes the expected key from the CI revision,
a pinned contract and the reported fixture start time. Both samples simulate a
recent sweep. One omits the final result. The build requires both classifications.
A receiver delayed over five minutes fails the freshness check. The snapshots
use simulated event times. The two jobs share a repository trust boundary.
This tests cross-runner delivery and fault detection. Continuous independent
monitoring of a live machine and notification delivery remain open.
