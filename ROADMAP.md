# Game Factory roadmap

18 December 2026 · [Pilot evidence and open checks](docs/pilot-2026-12-18.md). All releases below are planned. No release has passed its gate.

The factory should turn an approved design into a playable game, then learn to work from an idea. Assembled is the first customer. The public distribution targets an MIT-first, open-source, account-free local path. Projects can opt into other providers.

## Launch week · 21–27 December 2026

The stretch goal is a supervised V3 experiment by the end of the working week. Each date is a review point. Advance only on recorded evidence. If a gate fails, continue with the earliest failed requirement and publish the highest verified milestone in the weekly report. No weekend work or public release is assumed.

| Review point | Candidate | Required demonstration |
|---|---|---|
| Mon 21 Dec | v0.1 · Baseline | Reproduce the starting build, identify missing integrations, freeze the charter, trial and resource limits. |
| Tue 22 Dec | v1.0-rc.1 · Trust | Run the complete note trial, including deliberate failures, recovery and the account-free route. |
| Wed 23 Dec | v2.0-rc.1 · Adaptation | Compare a controlled process change with the fixed V1 baseline, including rollback. |
| Thu 24 Dec | v3.0-preview.1 · Idea to playable prototype | Take a fresh chat idea through a second small game project and replay the original project without leaking state. |
| Fri 25 Dec | Asynchronous checkpoint | Record the highest verified stage, artifacts, blockers, costs and next decision. No owner meeting required. |

These dates express priority, not a duration estimate. Baseline integration, available model capacity and human test availability are unknown. If the real game is blocked, use isolated fixtures for development and keep the integration gate open. Do not label a fixture-only run a successful Assembled trial.

## Release gates

### v0.1 · Establish the baseline

- Record exact build inputs, owners, start commands, test data and a clean run. Check whether two independent clients can already exchange a note through the test server.
- Freeze a versioned project charter with the player outcome, non-negotiable checks, owner-only decisions, stop control and spending limits. Keep enforcement outside worker write access.
- Select one production item, a fixed team recipe, an independent plan reviewer and a final reviewer. Use the existing local board. Identify the authoritative record for each decision and effect.
- Set the pilot budget and review window before dispatch. Track actual provider quotas, local machine time, cash and human time separately. Evaluate 70/20/10 as a starting hypothesis.

**Evidence:** baseline report, approved trial manifest, identified gaps and a reproducible build. A missing server or client integration becomes the first production task.

### v1.0 · Trustworthy delivery

- In Assembled, player A leaves a permitted note and disconnects. A fresh B later retrieves it at the intended anchor through the game. Compare neutral and useful messages in matched worlds. Record all assigned sessions, including failures. Keep human comprehension open until measured with people.
- Reject a misplaced note with unchanged ID and text against an independently frozen expectation. Reject an incomplete review and stale approval. Preserve the accepted artifact, criteria version, checks and trace.
- Exercise pause, crash recovery, duplicate delivery, unavailable providers, spending reservations and a blocked decision alongside eligible work. No silent paid fallback. Verify an external observer detects missing delivery.
- Run paired healthy and faulty mystery shopper cases in isolation. Check security, dependencies, licenses and actual package contents. Exercise the factory on a clean account-free local setup with real open models and a playable example.

**Evidence:** independently reviewed results for the game and local path, fault reports, cost and restoration record. Failed controls or unknown required evidence keep the candidate in review. Revert to supervised execution on the affected route.

### v2.0 · Adaptive production

- Keep V1 checks green. Give Team Builder a reproducible recurring failure, a fixed baseline and a bounded improvement budget. Require diagnosis, a comparison, independent verification and reversal on regression.
- Demonstrate a useful change in team structure or model routing on held-out work at equal quality. Measure accepted output per constrained resource, review time, owner interruptions and delayed defects. A correctly rejected change proves the guardrail only.
- Before stable V2, repeat on a second task class, exercise research and fresh review, compare retrieval strategies, and distinguish new from returning players. Add complexity only where justified. Verify recovery after a model or strategy change.

**Evidence:** paired trial records, adopted and rejected changes, restored baseline and follow-up measurements. One promising comparison qualifies for a candidate review only.

### v3.0 · Autonomous studio

**Preview entry:** the V1 and V2 candidate trials have passed, their evidence is independently accepted and a supervised pilot is authorized. A preview may precede long-duration validation. If stable V1 and V2 are required before any V3 execution, wait for both stable gates.

- Give the factory an unseen idea for a small second game with one playable mechanic. It drafts its own design, acceptance conditions and production plan. Record any human design or implementation help. An intervention invalidates the corresponding autonomy claim.
- Produce a runnable prototype, verify a player action and consequence, repair a seeded fault and retain the comparison. Switch back to Assembled and verify project isolation and correct resumption.
- For stable V3, require stable V1 and V2, repeat beyond the initial prototype, document human playtests and verify progression through alpha, beta and a release candidate. Define milestone criteria before production. Notify at alpha and beta, then continue eligible work. Public release and core concept changes require explicit owner approval.
- Demonstrate sustained operation over a predeclared multi-month window, including recovery, budget resets, tool changes and periods without owner input. Preserve all interventions and unresolved exceptions. Never infer sustained reliability from a short preview.

**Evidence:** project manifests, playable builds, independent reviews, portability and isolation results, observed duration, intervention log and costs. Revert to the last verified operating mode on any protected failure.

## Later · optional board integrations · unscheduled

Keep the local custom board operational. Defer external connectors, vendor selection, bidirectional synchronization and UI replacement. No integration work is required for V1–V3.

When a real deployment needs another web interface, start with one read-only view. Evaluate GitHub Projects, Notion or another team-selected frontend against that deployment. The factory must remain usable without an external account.

1. Map stable task IDs, states, dependencies, evidence references and waiting reasons. Define the source of truth for every field.
2. Verify reconnect, duplicates, stale updates, access revocation and operation during a provider outage. Do not export secrets, hidden tests or private player data.
3. Consider narrowly scoped commands only after read-only parity. Authenticate the actor and recheck current permissions, revision and limits inside the factory. Moving a card cannot grant release authority or trigger duplicate spending.
4. Disconnect the adapter and verify the local workflow resumes with no lost decisions, duplicate tasks or orphaned executions.

**Exit criterion:** the same task can be followed through another web frontend while the local-only path still passes its original tests.

## Release reporting

Each milestone records the target, verified scope, evidence links, independent verdict, unresolved risks, resource use and rollback target. Track candidate, verified, released and blocked separately. Never advance a version solely because a date arrived.
