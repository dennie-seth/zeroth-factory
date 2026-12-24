# Supervised host boundary

Zeroth core (`gate`, `supervise`, `availability`, `audit_gate`) never reads a clock, sleeps, retries, spawns processes or touches the network. The trusted host supplies all of those.

## Limits
- One `advance` call runs at most one step. One `wake` dispatches at most one `advance`.
- A started step that never settles cannot be told apart from a slow call. It is never re-invoked automatically. Later wakes return `blocked` and audit reports `stalled`.
- Evidence written without a matching ledger record is never adopted. It stays visible as `stalled` or `fault` until an operator acts.
- `waiting() is False` does not prove a provider is available. Only a verified reset epoch is stored, and it is never shortened.
- An `unknown` outcome (for example a missing or malformed review, or a callback that raised) stops supervised progress on that ledger. A settlement through low-level `Gate.record` charges the cost but is not supervisor evidence. `advance` returns `blocked` for any charged step that retains `unknown_evidence` or whose evidence file records outcome `unknown`, including closed runs. Nothing replays, repairs or deletes that evidence. An operator must reconcile it.

## Scheduler
- Pass a trusted, monotonic integer epoch as `now`. The store refuses any clock rollback.
- Run wakes from one scheduler per store. Overlapping calls can observe partial writes. The start marker guards against duplicate invocation within a run. It cannot deduplicate across ledgers.
- Bound every callback with a host-side timeout and process kill. Stopping a local worker cannot retract an external request. Record only a verified provider reset with `defer` before the next wake.
- Use spawn-safe, module-level workers. Join with timeouts and terminate leftovers.
- Each wake scans items starting after the last dispatched id and wraps around. That id is a persistent round-robin cursor in the availability store. The selection is committed before `advance` runs, so an item that returns `blocked` or `held`, or that raises, cannot starve later items. For a stable ordered list of N items, a continuously eligible item gets a turn within N wakes if storage remains healthy and the scheduler keeps waking. The cursor transaction closes before dispatch.
- Item ids must be stable, unique, printable strings of 1 to 512 characters without surrounding whitespace across restarts. Items with invalid ids are skipped as `unknown`. All items that share an id are skipped as `duplicate id`. An unknown or removed cursor id restarts the scan at the head of the list. Older stores gain the cursor table on their first dispatch.
- For real `Gate` items, a wake revalidates the plan purely before probing and skips a stale plan as `stale`.
- A reserved step whose reservation file is missing stays `blocked` and keeps its reservation. It is never re-reserved. A step with an `unknown` row is skipped as `unknown outcome` until it is settled, and a host settlement still blocks `advance` as described above.
- The plan budget is fixed at approval, and `reserve` enforces only that ceiling. Live quota is checked by the host preflight at reserve time and again before start. A refusal returns `blocked` or `held`, adds no preflight calls and never changes the plan.

## Operator reconciliation
1. Run `audit_gate.inspect_run(db, folder, plan_id, due, now)` and act on `status`: `stalled`, `held`, `fault`, `unknown`, `in_progress` or `delivered`. Respect `paused`, `failed` and `rejected`. Check `deadline` separately. Late observation without earlier proof leaves timeliness unknown.
2. For `stalled`, confirm out of band that the worker is dead and decide whether its side effects happened. Preserve reservations and require independent reconciliation. There is no automatic repair path for missing files or unknown settlements. A ledger update alone cannot restore evidence. Never delete markers to force a replay.
3. For `fault`, treat the ledger or evidence as tampered or incomplete. Preserve copies and do not resume.
4. Pause the gate before any manual action. Resume only after the audit is clean.

## Identity
- Authenticate the actual actors outside the ledger. The host must independently pin the plan digest, current revision and grants. Check limits, reviewer independence and pause immediately before external effects. A matching digest alone cannot prove identity or artifact contents.
- Map `(actor, model)` to provider explicitly. Unmapped routes are skipped, never substituted.
- Reviewer approvals must echo the view digest. A mismatched review digest yields `unknown`. A stale task revision fails revalidation before work.

## Protected storage
- Keep the ledger, availability store and evidence folder on local, non-synced storage owned by the host account. Restrict access to all files and their parent directories.
- Evidence files are created exclusively and never overwritten. Back them up append-only.
- Do not keep secrets in evidence. Audit output omits artifacts and goals.

## Recovering an interrupted plan

Use a local, side-effect-free availability probe. For real `Gate` items, a wake skips a stale plan before probing. Items backed by other gate objects may still be probed first. Never use that probe to start a request, consume quota or renew authorization. Check actual permissions again at preflight. The provider mapping is trusted host input. Keep it pinned separately because a plan binds the actor and model but cannot authenticate the endpoint.

If the model catalog or escalation policy changed during a hold, keep the stale item on hold. Preserve the reservation and all evidence. Resume the original plan only if its original inputs and grants are still valid. If the change must stand, reconcile the existing run and obtain independent approval for a new plan before dispatch.

### Local rehearsal, 23 December 2026

Ten successive Python processes reopened a disposable ledger, evidence directory and cooldown store. They used synthetic callbacks from [the process tests](../tests/test_supervised_process.py) and a simulated clock.

| Wake | Observation |
| --- | --- |
| 1–2 | Plan review completed. Implementation was held after reservation. Committed cost reached 11 test units. |
| 3–5 | Before reset there was no probe. At reset the probe refused. A mapping for a different model was skipped. |
| 6–7 | Changing the model and then separately changing the escalation threshold each raised a stale-plan error. Neither changed the gate or evidence. |
| 8–10 | Restoring the original inputs used the same reservation. Final review brought the total to 12 units. The next wake skipped the closed run. |

The independent observer reported delivery. The invocation log contained one plan review, one implementation and one final review. This demonstrates rollback to a previously approved plan. Live provider recovery and migration to a replacement model remain unverified. This rehearsal predates stale-plan skipping and round-robin scheduling. At the time, wakes 6–7 raised from `advance`. A current wake instead lists the item as `stale` in `skipped` and moves on to other items. A repeat of all ten wakes confirmed the new stale skips without provider probes and the same final cost and invocation counts.
