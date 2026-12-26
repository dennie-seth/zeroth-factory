# Measuring assigned play sessions

`zeroth.sessions.report` summarizes trusted roster data and observed events in memory. The host retains the original roster and logs separately. Use opaque session IDs and a stable project-local player pseudonym. Supply assignments in chronological order. The host must verify exposure outside the batch and keep prior logs away from fresh players.

```python
from zeroth.sessions import report

roster = [dict(id="s1", project="demo", build="b1", scenario="route",
               kind="scripted", player="p1", exposure="fresh")]
traces = {"s1": [[0, "start"], [3000, "M"], [13000, "retry"], [20000, "finish"]]}
result = report(roster, traces, ["M"], threshold_ms=10000)
```

Identifiers use 1–64 ASCII letters, digits, underscores or hyphens. Separate `scripted`, `model` and `human` players and `fresh`, `returning` and `unknown` exposure. After a recorded start, later assignments for the same player in that project require returning status. A missing trace cannot establish exposure.

Each event pairs elapsed integer milliseconds with `start`, `input`, `retry`, a named milestone, `finish` or `quit`. For interrupted sessions the last observation bounds the final gap. The example reports two attempts, one stall and 20,000 ms to completion. A stall records elapsed time and can include inactivity.

Use `sessions` for individual results and `groups` for assigned denominators, outcome counts and completed durations. Stop comparisons when `hold` is true (empty roster, missing or interrupted session) or on `ValueError` (invalid data). Preserve rejected inputs separately. Never discard a failed row and recompute the denominator.

## Recorder exports

Pass the complete result of the experimental recorder's `export_traces` to `report_export(packet, threshold_ms)`. The packet must contain exactly `roster`, `traces`, `milestones` and `caveats`. Only an explicit empty caveat list permits conversion. Keep the original export and suspend comparison on rejection.

For example, a process restart can leave an unknown gap between two timed segments. Their combined observed duration excludes the gap. Passing just the traces to the reader could make the completion look faster than it was. A launch without a start also needs separate investigation. Neither case can be faithfully represented by the basic trace format. The host remains responsible for authenticating the roster, build and recording before export.

## Optional timing

Pass `include_timing=True` to `report` or `report_export` for two extra fields per session.
`elapsed_ms` measures time from the first event to the last observed event, including retries.
It is zero for a start alone and null for a missing trace.
`longest_gap_ms` measures the largest interval between consecutive events of any kind.
It is null with fewer than two events. Neither field estimates time after the last event.

A player who sends input every five seconds can still go a minute without reaching a milestone.
The gap measures event spacing. It cannot tell whether the player was thinking or away.
Completion times, stall counts and group totals stay unchanged.

## Synthetic check, 24 December 2026

All five [frozen cases](trials/player-sessions.md) matched. Completion was 1/3 fresh, 1/1 returning and 0/1 unknown. The comparison stayed on hold due to one missing and one interrupted session. The initial implementation treated explicit null as missing. The revised reader rejects null and omits raw invalid values from errors. An absent key or empty list still counts as missing.

These are synthetic controls. Live game capture, independent play and human comprehension remain unverified.
