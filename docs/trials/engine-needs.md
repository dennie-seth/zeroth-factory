# Two engine adapter needs

24 December 2026 · Issues 9 and 11 · Intake only

These requirements precede any implementation assignment. They describe factory integrations. No customer ticket, production acceptance or permission to edit a game is implied.

## Import evidence

The [18 December reuse audit](../assembled.md) identified a gap between identifying an asset and proving it was scanned, accepted and imported. A Godot project needs the latter evidence before relying on a sprite. The consumer is a supervised build check that can stop a bad import before replay.

1. Record the intended sprite, source bytes, expected dimensions and independent expected pixel observations before invoking the engine. Separate file inspection and format validation from import success. Identify what the scanner actually checked.
2. Import in a fresh disposable Godot project. Bind the observations to the same run, build, asset and engine. Load the imported texture through the engine and compare what it exposes to the frozen expectations.
3. Hold on missing, stale or inconsistent evidence even if a process exits successfully. Preserve diagnostics and prior good evidence. Report separately any properties the headless path cannot measure, including rendered appearance.

## Session capture

The [session protocol](player-sessions.md) and [reader](../sessions.md) distinguish assigned sessions from successful completions. The reader has no live event source. The consumer needs reliable input and outcome records from an actual game loop to compare repeated attempts and time to completion.

1. Freeze the roster, project, build, scenario, milestone definitions and exposure outside the game. Bind traces to the correct assignment. A run must record the consequence of an input separately from the input itself.
2. Feed observed events into the existing reader without manual transcript editing. Preserve time across retries. Distinguish explicit exit, completion, interrupted capture and an assignment that never starts. Retain malformed traces for investigation.
3. Reopen the engine and verify group counts and completion times against an independent observation log. Keep player identifiers out of the report. Scripted play cannot establish human comprehension or enjoyment.

## Qualification boundary

Before assigning measured work, show the missing capability at a pinned starting revision, a real consuming path, a failing baseline, independently frozen acceptance checks and a reviewed plan. The host must be able to verify both integrations without supplying the measured solution. A neutral project can establish adapter behavior. A synthetic exercise alone cannot establish production demand or meet the [V2 gate](../../ROADMAP.md). Preserve the full review route and the [earlier negative result](v2-detection-results.md).
