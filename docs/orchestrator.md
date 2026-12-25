# Deterministic orchestrator

`zeroth.orchestrate` decides what may start next and hands at most one task per tick to a trusted host callback. It makes no model calls, starts no process and opens no connection. It never installs a schedule. The host supplies time, identity, callbacks and observations.

| Module | Role |
| --- | --- |
| `schedule` | Pure policy for task validation, eligibility, order, budgets and freshness |
| `orchestrate` | SQLite state, dispatch, completions, recovery, notices and `pulse` |
| `signals` | Pure mapping of provider output the host already has |
| `board_host` | Fixed loopback GET requests to an Assembled board |

## Host duties

1. Create the store once with a window end. Use one local, protected, non-synced file and one operating system for all writers.
2. As the owner, call `configure` for each provider, `set_budget("*", ...)` and `grant` for each task digest. Nothing runs without all three. The owner name is a trusted host statement. This module does not authenticate anyone.
3. At startup, before any other scheduler can run, call `recover(now)` and then `reconcile(now, lookup)`.
4. Feed observations, then call `pulse(clock, callbacks, preflight, notify)`. Do this right after each `complete` and from a periodic schedule. Overlapping pulses are safe, though one scheduler is simpler to audit.
5. Bound every callback with a host timeout. Kill the worker at `info["hard_due"]`. The orchestrator cannot kill anything.
6. Read `status`, `notices` and `events` through `Store.open(path, readonly=True)`. If a crash left a hot rollback journal, a read-only open can fail until the scheduler reopens the store. Treat that as unavailable, not as idle.

## Task

Every field is required and the spec is immutable. A change needs a new id and grant.

    {"id": "docs-1", "priority": 1, "depends_on": [], "actor": "claude", "provider": "claude-max",
     "callback": "review-doc", "resources": ["repo"], "cost": 5, "deadline": null,
     "min_seconds": 600, "max_seconds": 3600, "progress_seconds": 900, "max_attempts": 2,
     "review": true, "payload": {"card": "T-0001"}}

Order is priority (0 first), then earliest deadline, then arrival. `callback` is only a name that must exist in the host registry. `payload` is data. Never put secrets or commands in it. `cost` uses units chosen by the owner, and `resources` are exclusive.

## Gates

A task is eligible only with no reason against it. `skipped` lists every reason at once, including `callback-unknown`, `dependency-*`, `unauthorized`, `authorization-expired`, `backoff`, `insufficient-time:<deadline|grant|auth|window>`, `resource-busy`, `budget-*`, `provider-unknown`, `auth-*`, `quota-*:<window>`, `external-unknown:<source>` and `lane-busy`.

- **Time.** `hard_due` is the earliest of start plus `max_seconds`, the task deadline, grant expiry, known login expiry and the host window. Ends are exclusive. Work that cannot fit `min_seconds` before all of them is refused. If authority later ends sooner, the limit tightens at the next tick. It is never extended. `revoke` ends it at once.
- **Budget.** Ceilings are cumulative. Unresolved work keeps its full reservation. A missing actual cost charges the full reservation.
- **Quota.** Every configured window needs a fresh `available` reading. An exhaustion deadline is never shortened. Even a positive reading expires at its next known rollover. When it passes, the reason changes from `quota-waiting` to `quota-verify-reset`. Only a reading taken at or after the reset clears it.
- **Progress.** Only a higher sequence with evidence not seen before renews the deadline. A live process does not. A stalled attempt can resume through such a checkpoint within `hard_due`. A lost one cannot.
- **Dependencies.** Only `done` satisfies one. With `review: true`, that needs `accept` from someone other than the actor, bound to the exact evidence digest.

## Dispatch and recovery

| Step | If the host dies here |
| --- | --- |
| Reserve cost, commit | Released. Nothing was started |
| `preflight(info)` must return exactly `True` | Released |
| Recheck every gate, mark started, commit | Unknown |
| Callback launches the worker | Unknown |
| Store receipt, commit | Running, or unknown if the receipt was not stored |

A callback must deduplicate on `info["dispatch"]`. It returns `{"accepted": True, "handle": id}`, or `{"accepted": False, "handle": None}` only when nothing was started. An exception or any other value is unknown. So is a receipt that arrives after 120 seconds, after `hard_due`, or after the attempt was marked uncertain. A late handle is kept as evidence and never revives work.

`stalled`, `lost` and `unknown` attempts are never relaunched automatically. They keep their reservation, resources and provider lane. A matching completion settles them. Otherwise `reconcile` asks a trusted read-only `lookup(info)`, which answers `unknown`, `unissued`, `running`, `dead` or `completed`. Evidence that contradicts a stored receipt is ignored.

`complete` is idempotent. An exact repeat does nothing. A different result for the same dispatch is kept as a conflict for the owner. New launches on the disputed task and all downstream tasks are held until the conflict is cleared. A failure identical to an earlier one, or the attempt cap, holds the task. `requeue` needs the owner and new evidence.

The completion trigger is stored with the completion. `due(now)` returns `completion`, `periodic` or `None`. If the host dies between `complete` and `pulse`, the next periodic call still sees it. `limit` bounds the ticks in one call and the rest stays due.

`pause` can be called by any identified actor and survives restarts. Only the owner can `resume`. Completions and reconciliation continue while paused.

## Notices

Each condition has one row per kind and subject, so repeats do not notify again. It closes when the condition ends. One that returns within 30 minutes of delivery stays quiet unless it lasts. Delivery is at least once with a stable `key`. `notify` returns `True` once it has stored the notice, and the receiver deduplicates on `key`.

The possible notices are `planning-needed`, `pool-blocked`, `authorization-needed`, `budget-needed`, `dependency-broken`, `configuration-needed`, `capacity-check`, `reconcile`, `completion-conflict`, `task-review`, `task-held`, `task-expired`, `deadline-missed`, `launch-refused` and `external-attention`. `planning-needed` asks for work when fewer than `low_water` tasks are ready. It grants nothing. It stops while paused or after the window.

## Provider signals

| Source | Function | Limits |
| --- | --- | --- |
| Run log `rate_limit_event` with `receivedAtMs` | `claude_event` | One window per event. Paid overage counts as exhausted |
| Status line `rate_limits` | `claude_statusline` | Needs the time of the last API response, because repaints reuse old values |
| `claude auth status` JSON | `claude_auth` | Only the expected claude.ai plan is accepted. Uses `loginExpiresAt` if present |
| Codex app-server `account/read` | `codex_auth` | Only the listed ChatGPT plans are accepted |
| Codex app-server `account/rateLimits/read` | `codex_limits` | Requires `ordinaryUsageAllowed: true` |

The adapter consumes existing observations. A time-based reset alone cannot prove that usage is available. The local trial checked the login status separately. Quota tests used fixtures. Check the current formats against the [status line](https://code.claude.com/docs/en/statusline), [CLI reference](https://code.claude.com/docs/en/cli-reference) and [Codex app-server](https://github.com/openai/codex/tree/main/codex-rs/app-server).

## Assembled board

`board_host.poll(store, clock, provider, ends_at)` reads `/api/health`, `/api/tasks` with six named fields, and `/api/poller`. It reuses `watch.board` and records whether the board occupies the shared provider lane. A finished board run makes a pulse due. If the read fails, the lane becomes unknown and blocks that provider. There is no write path, and a card never becomes a task by itself.

An enabled board launcher with an eligible ready card also occupies the lane, because it may start at any moment. A small race remains: a card can become ready and start between a poll and a dispatch. Recheck the board in `preflight`, or disable one of the launchers.

## Limits

- Callbacks, preflight, lookup, notify, owner names and observations are trusted host input.
- Exactly-once external effects are impossible. The guarantee is at most one launch call per dispatch id and no automatic repeat after an uncertain one.
- Restoring an old copy of the store can repeat a dispatch id. Launchers must keep their own record.
- The store cannot detect a coordinated rewrite by someone with file access.
- The host must independently enforce authorization on every callback. Stalled and uncertain launches retain their concurrency slot until reconciled or lost.

## Clock recovery

Scheduler writes sample the clock under the write lock. For explicit timestamps, a concurrent newer write may reject a stale observation. Confirm the host clock and retry only an idempotent record with a fresh write time and the original evidence. Never retry the launch. If a future timestamp poisoned either journal, stop scheduling externally, preserve the database and sidecars, verify time independently and reconcile every outstanding dispatch before resuming. Wait for the recorded time or start a separately authorized store with reconciled budgets. Restart coverage from a clean observation.
