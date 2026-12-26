# Diagnosing idle work

Use `zeroth.continuity.diagnose` on one scheduler and one worker slot at a time. A board, a chat and a local queue can each be active independently. Never combine the queue count from one with the worker state of another.

An independent host supplies a fresh observation, the current time, the permitted window end, the next expected scheduler tick and, for active work, a progress deadline. Use integer seconds from the same clock and include any grace period in the deadlines. Set the observation time to the oldest relevant sample. Mark stale provider capacity as unknown. A timer tick cannot renew a worker progress deadline. Only a verified checkpoint for the current assignment can do that.

Supply the total ready count and the subset eligible after checking ownership, dependencies and applicable admission rules. Count unvetted backlog separately. If ownership or an earlier dispatch is uncertain, use the unknown worker state until reconciled.

For example, an idle worker with two ineligible ready items, 31 backlog items and unknown quota reports three conditions together. Investigate capacity, blocked readiness and missing vetting. There is insufficient evidence to classify this interval as preventable idle time.

An empty result indicates no observed problem in this snapshot. An overdue worker requires independent reconciliation before another attempt. An idle worker with verified capacity and eligible work merits checking the handoff and launch receipts. The helper cannot grant permission, dispatch work, measure elapsed idle time from a single sample or wake a stopped process. No live monitor is installed.

## Supervised polling

`watch.record` preserves each observed receipt list. Its delta lists previously seen identities that are absent in `missing_receipts` until they return. Returning identities appear in `restored_receipts` for that sample only. Only first sightings after the baseline count as `completed`. Opening an older journal rebuilds receipt history without rewriting earlier deltas. Callers using `transition` directly must pass the preceding delta's `missing_receipts` as `prior_missing` to retain history across gaps.

A trusted host can call `watch.board` and `watch.queue` separately and persist a sample with `watch.record`. Include integer epoch seconds in `at`, the two reports in `board` and `queue`, and an independently verified cumulative list of assignment receipt identities in `receipts`. Keep this SQLite file private and separate from the work queue. The first sample establishes a baseline. Subsequent samples and changes commit together. Reconcile any missing receipt against the original reservation before continuing. A changed observation is never a launch instruction.

The host compares worker and poller activity, excludes pending decisions, reservations and unresolved dependencies, and suggests up to five cards including the structurally ready pool. Recheck all admission rules before promotion. A disappearing active card signals an end to observed activity. Only a verified receipt can establish delivery. Review and acceptance remain separate steps. Idle estimates require two agreeing samples at most twenty minutes apart and independently verified capacity. Missing estimates remain unknown. Polling can miss activity between samples.

The temporary local host runs on the supervised sprint schedule. It has no board write path, no access to worker chat and no verified provider capacity feed. It cannot wake a sleeping machine or recover its own scheduler. The public library installs no background service.
