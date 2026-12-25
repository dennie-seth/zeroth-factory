# Player session measurement plan

Issue 11 · 24 December 2026 · Pre-implementation protocol

Can a change reduce repeated attempts or long gaps between milestones? Report observations by build, scenario, player type and prior exposure. Compare identical scenarios. Keep scripted, model and human sessions separate. These measures cannot establish comprehension, difficulty or enjoyment on their own.

## Before play

Freeze a roster of assigned session IDs, project, build, scenario, player type, project-local pseudonym and prior exposure. The host records exposure based on previous play of this project, including earlier builds. A new process or a reset save does not establish a fresh player. Use unknown when history is incomplete. A second attempt in one session stays in its initial cohort. A later session after confirmed play is returning even if the player abandoned the first session.

Freeze observable progress milestones and a stall threshold for the scenario. The player can only interact through the game and log observations. Keep solutions, implementation details, expected paths and prior logs out of fresh sessions. Store no names, chat transcripts or account identifiers in the report.

## Counting rules

- Account for every assigned session. Show missing, interrupted, abandoned and completed separately. Missing means no events. Interrupted means a start without a terminal event. Only an explicit quit counts as abandonment. Flag invalid traces independently and hold comparisons with unresolved data.
- Start with one attempt at the first start. Each retry adds one attempt. Report the total elapsed time from start to completion across all attempts. Include completed sessions only in completion times and always show the denominator.
- Use monotonic elapsed milliseconds. Count a stall once per gap at or above the threshold between start, first visits to milestones within an attempt, retry and terminal events. Repeated inputs and repeat visits do not reset the timer. Never infer duration beyond the final recorded observation. Gaps can include inactivity.
- Reject unknown session IDs, duplicate assignments, inconsistent exposure, impossible event order, backwards time and extra events after termination. Never repair by sorting or silently omitting records.

## Frozen synthetic controls

Use a 10,000 ms threshold and a single milestone M. All rows refer to the same synthetic build and scenario. Times below are seconds.

| Session | Exposure | Trace | Expected result |
| --- | --- | --- | --- |
| A1 | Fresh | Start 0, M 3, M 8, retry 13, M 15, finish 20 | Completed, two attempts, one stall, 20 s |
| A2 | Returning | Start 0, M 1, finish 6 | Completed, one attempt, zero stalls, 6 s |
| B1 | Fresh | Start 0, quit 11 | Abandoned, one attempt, one stall |
| C1 | Unknown | Start 0, M 4 | Interrupted, one attempt, zero observed stalls |
| D1 | Fresh | No events | Missing, zero attempts, duration unavailable |

Expected completion among assignments is 1/3 fresh, 1/1 returning and 0/1 unknown. Run malformed variants separately so a rejection cannot hide a missing assignment. No human play or release decision is implied.
