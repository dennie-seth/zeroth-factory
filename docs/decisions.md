# Architecture decision records

Initial register · 2026-12-18. Accepted direction indicates project intent. Proposed mechanisms still need evidence. Link later reversals to the original decision.

## ADR-001 · Independent open product · accepted

A second game should inherit production knowledge without inheriting the first game's rules. Keep a separate repository with an MIT-first distribution, a local path and optional providers. Record the scope and provenance of reusable lessons. Test portability on a second project.

## ADR-002 · Authority and milestones · accepted direction

The owner cannot attend weekly acceptance meetings. Notify and continue at verified alpha and beta. Preserve explicit owner decisions on concept, grants, budget and release. The [constitution](../CONSTITUTION.md) proposes an enforcement boundary. Test a blocked branch alongside unrelated work.

## ADR-003 · Hybrid organization · accepted direction

Permanent responsibilities do not require resident model processes. The Director defines outcomes, the Producer sets priority and capacity, and Team Builder selects a plan and roles. Start with a fixed recipe and independent plan and result checks. Add concurrency when eligible work waits despite spare review capacity.

## ADR-004 · Improvement under observation · accepted direction

Reserve time for improvement, exploratory research and fresh assessment. The initial 70/20/10 production, improvement and research split is a hypothesis. Revisit it after an active cycle. At full utilization, moving from 90% to 70% production requires about 28.6% higher throughput per production hour to break even. Measure actual constraints separately. Retain protected checks even if their immediate financial return is small.

## ADR-005 · Player evidence · accepted direction

Separate player observations from evaluator telemetry. Retain every assigned session. First impressions require fresh participants. Persistent profiles measure learning. Behavioral estimates need human calibration. A route change alone cannot prove enjoyment.

## ADR-006 · Context and assurance · accepted direction

Supply mandatory rules by revision. Retrieve optional material with access filters and current decision links. Start with text search. Compare hybrid retrieval on held-out English questions. Keep independent audit and synthetic controls outside the worker's context. Avoid dependencies that require a hosted account.

## ADR-007 · Python and SQLite for the first slice · provisional

The pilot needs a local command, deterministic fixtures, transactional storage and process-independent replay. Python's standard library supplies all four with no package installation. The existing board uses Node and could support an integrated TypeScript adapter. Copying the entire runner now would also bring its project assumptions. Keep this experiment separate. Reconsider runtime choice before implementing live adapters, concurrent writers or migrations. No commitment to a server framework or model SDK.

## ADR-008 · Local board first · deferred integration

Keep Assembled's board operational. Preserve stable IDs, typed outcomes and explicit authority boundaries. Postpone vendor-specific interfaces and synchronization until another frontend is needed. Require a read-only trial and disconnection test before accepting external commands.
