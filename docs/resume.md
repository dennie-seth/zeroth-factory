# Resuming a local sprint

Use Python 3.11+ from the factory root. This is a cooperative, single-machine queue for trusted participants. Each command is a transaction. The database lives in the ignored .zeroth directory. Keep it on a local disk. Use the same Windows Python installation and checkout from both clients. Do not operate a shared SQLite file through different OS locking implementations.

Initialize once with `python -m zeroth.resume init`. An existing queue cannot be overwritten. Use `python -m zeroth.resume status` for current work and `python -m zeroth.resume history` for the event log. Add `--db PATH` to every call for an isolated instance. The older mailbox command remains a synthetic exercise.

1. Submit with `put --key ID --actor NAME --revision SHA --note "Goal and acceptance check"`. Use one immutable ID per work item and the full Git commit. Identical submissions return the existing record.
2. Check the actual checkout, permissions, pause state, previous receipts and provider availability. Use the same key, actor and revision for every transition. Supply the current `--attempt N` from status. Run `claim` before working and use its incremented attempt from then on.
3. Use `checkpoint --note "Evidence and next step"` before interruption and within each 30-minute lease. Before a side effect check ownership again. No queue row authorizes a command or external action.
4. When a provider reports a reset and no effect is outstanding, use `defer --until UNIX_SECONDS --note "Last verified step"`. That recipient waits until the deadline. A scheduler must wake an available agent to claim again. The reset time alone proves no availability. Never guess a reset or use paid fallback.
5. Use `done --note "Verified result"` for success, or `hold --note "What needs checking"` for uncertainty. An expired running claim also requires reconciliation. Check independent evidence before `reconcile --note "verified-done RECEIPT"` or `reconcile --note "verified-unissued EVIDENCE"`. Missing evidence means stay held.
6. Use `pause` to prevent new claims and `resume` to reopen. Pause does not cancel an operation in progress. Stop the host schedule separately when finished.

A host wake-up should inspect one eligible, authorized item at a time, skip completed work and stop on missing authority. Schedule only the intended project and time window. The CLI cannot wake a model, detect account resets, authenticate actors or guarantee exactly-once external effects. Local operators can edit the database. Do not store credentials or sensitive payloads.

## Interrupted artifact acceptance

If a supervised delivery stopped after writing `acceptance.json` and before committing `done`, use `finalize_retained` with the original attempt, independent output and acceptance digests, expected reviewer and trusted validator. A matching completed job can be read back. Only an active lease can be finalized. Preserve the evidence and reconcile manually if either digest is missing, the lease expired or an older receipt fails validation. Never regenerate the digests from the files under inspection or repeat the worker to repair the queue.

`Delivery.complete` now checks the recovery format before writing acceptance. The basic checks contain only `output` and `passed`. Extended checks also require all three probes (`candidate`, `starter`, `opened`). Reviews contain `output`, `checks`, `actor` and `verdict`. Only extended reviews may include nonblank `reasons`. Use a distinct reviewer ID matching `[a-z][a-z0-9-]{0,31}`. Keep additional diagnostics separate from these receipts.
