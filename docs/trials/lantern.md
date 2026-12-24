# Lantern · supervised production trial 1

Goal: have the factory deliver one change to an original small playable game. The starter lets a player walk but the exit stays locked. The worker must implement a single collectible key, persistent access after pickup, victory at the exit and loss of progress on restart using only the game's data format. No manual solution, prebuilt candidate or generated executable code. This tests production of game rules, not arbitrary programming.

## Frozen checks

Use a 9 by 5 floor with zero-based coordinates. Start at (1,2), exit (7,2), key (4,1). Four-direction movement, one step per press. Check every reachable position against an independent reference, including all four moves, revisits, repeated exit attempts and restart before and after winning. The player cannot enter the exit before pickup. The key disappears on contact and stays gone. Winning stops movement until restart. Test the unchanged starter and a deliberately always-open build. Both must fail. Exercise the actual packaged engine in a fresh process. Report any gaps in graphical testing separately.

## Roles and boundaries

A fresh reviewer must approve the plan before implementation dispatch. The operator builds the starter, runtime, checks and runner, records the exact input hashes and supervises one item. A separate Claude Code session receives the task, starter and format only. Another fresh context reviews the exact result and evidence. No role can publish. Hold until separate acceptance.

Use a private local SQLite queue, a fixed adapter and isolated output folder. Treat all model output as untrusted data. Bind source, plan, checks, worker, attempt and artifact by digest. Simulate an abrupt process exit after durable output but before completion. Reconcile the exact artifact without another worker call. Missing or changed evidence holds the attempt. Check pause, ownership, revision, cutoff and quota before calls. Stop on uncertain provider outcome. Keep the starter for rollback.

Budget for 19 December 2026 Budapest: existing Claude Max only, no paid fallback, no installation, network research, publishing or production data. Up to four short calls total (plan, worker, final review and at most one justified recheck). At most 150 seconds per call. No new calls after 19:40. Stop before 20:00. Record elapsed time, usage if reported, interventions and limitations. No promotion.

## Pre-dispatch clarification after conditional plan review

All coordinates, bounds, movement, victory and restart rules are frozen in examples/lantern/assignment.txt. The floor has no other obstacles. Blocked and off-grid steps are no-ops. The worker receives that full specification and the starter table. The runner must hash both, this amended plan, the original review, engine and independent verifier before dispatch. Only a bounded finite state table is permitted. Reject duplicate keys, unknown fields, strings outside the state alphabet, invalid references and malformed cells. No evaluation of scripts or expressions. The verifier builds expected outcomes independently.

The fourth call is reserved only for a pre-dispatch plan clarification if an essential condition cannot be resolved from the written plan. A final HOLD ends the trial without rework. No worker retries. A digest discrepancy holds for manual review. Model-reported USD estimates are recorded separately from charged cash.
