# Game Factory roadmap

19 December 2026 · [Capability audit](docs/capability-audit-2026-12-19.md) · [Pilot evidence and open checks](docs/pilot-2026-12-18.md). All releases below are planned. No release has passed its gate.

The factory should turn an approved design into a playable game, then learn to work from an idea. Assembled is the first customer. The public distribution targets an MIT-first, open-source, account-free local path. Projects can opt into other providers.

## Factory first

The next deliverable is one approved task that Zeroth carries through a local worker to a playable change and an independent verdict. Keep Assembled in limited development. Its backlog supplies real assignments. Defer unrelated content and manual fixes made solely to pass a factory milestone.

Before accepting work, Team Builder records the capability under test, how another game could use it and what would survive replacing Assembled. If none applies, leave the item in the game backlog. Security, recovery and owner protections remain mandatory.

Start with a weekly time allocation hypothesis of 70% for factory implementation, 20% for game trials run through the factory and 10% for independent assessment. Record actuals and repair costs. These percentages neither authorize spending nor cap mandatory checks.

## Review week · 21–27 December 2026

| Review | Deliverable | Evidence required |
|---|---|---|
| Mon 21 Dec | Freeze one small assignment | An isolated starter game, a failing player-action check, an approved plan, resource limits and a reviewer independent of implementation. |
| Tue 22 Dec | Connect one worker | A local runner takes one claimed task, verifies its revision and permissions, invokes one allowed worker and retains the changed build. |
| Wed 23 Dec | Verify delivery | A separate review opens the exact artifact, exercises the action and rejects the unchanged build and a broken control. |
| Thu 24 Dec | Interrupt and recover | Stop between artifact creation and receipt. Reconcile on restart without duplicating work. Hold uncertain effects. |
| Fri 25 Dec | Compare evidence | Report verified behavior, time and cost, missing checks, operator interventions and the next constraint. |

Dates are checkpoints. Carry forward unmet obligations. No weekend work or release is assumed. V2 research can proceed in isolation. V3 preview entry still requires both candidate gates.

### First assignment and definition of done

Use a small original local game with a locked exit. The starter build already has movement and an exit that stays closed. From an approved description the worker implements a collectible key. Freeze the acceptance checks separately before dispatch. The player must remain blocked before pickup, be able to leave after pickup and lose the key on restart. A permanently open exit must fail. A prebuilt solution, mocked result or manual implementation invalidates the production claim.

Keep the first runner single-item and supervised. Inputs include project ID, source revision, plan and criteria versions, approved adapter, bounds and stop control. Queue text cannot supply executable commands. Bind the resulting artifact digest, attempt, checks, costs and independent verdict to those inputs. A completed message alone never accepts a build. Hold on missing evidence, changed inputs or exhausted limits. Keep the original build and restore it on rejection. The first task proves delivery on one starter project only.

### Assembled readiness · separate product decision

Retain the [two-client note trial](docs/assembled.md) as a mandatory Assembled integration check. The factory should own the adapter and produce the repair. Keep public release, board changes and live services outside this trial. A failure specific to this game blocks its acceptance. A failure of a shared capability also blocks the corresponding factory gate. A passing starter project cannot certify Assembled.

## Release gates

### v0.1 · Establish the baseline

- Record exact build inputs, owners, start commands, test data and a clean run. Record the failing player action in the starter project and track the two-client Assembled baseline separately.
- Freeze a versioned project charter with the player outcome, non-negotiable checks, owner-only decisions, stop control and spending limits. Keep enforcement outside worker write access.
- Select one production item, a fixed team recipe, an independent plan reviewer and a final reviewer. Use the existing local board. Identify the authoritative record for each decision and effect.
- Set the pilot budget and review window before dispatch. Track actual provider quotas, local machine time, cash and human time separately. Evaluate 70/20/10 as a starting hypothesis.

**Evidence:** baseline report, approved trial manifest, identified gaps and a reproducible build. Record missing customer integrations in the relevant project backlog.

### v1.0 · Trustworthy delivery

- Deliver a real playable change from an approved plan through the factory. Record every assigned session including failures, separate new and returning players, and keep comprehension open until measured with people.
- Reject an incorrect player outcome against independently frozen expectations, an incomplete review and a stale approval. Preserve the accepted artifact, criteria version, checks and trace. Keep the unchanged-ID misplaced note as a regression control in the Assembled trial.
- Exercise pause, crash recovery, duplicate delivery, unavailable providers, spending reservations and a blocked decision alongside eligible work. No silent paid fallback. Verify an external observer detects missing delivery.
- Run paired healthy and faulty mystery shopper cases in isolation. Check security, dependencies, licenses and actual package contents. Exercise the factory on a clean account-free local setup with real open models and a playable example.

**Evidence:** independently reviewed results for the game and local path, fault reports, cost and restoration record. Failed controls or unknown required evidence keep the candidate in review. Revert to supervised execution on the affected route.

### v2.0 · Adaptive production

- Keep V1 checks green for promotion. Require Team Builder to propose stages, definitions of done, role assignments and a bounded escalation path for independent review before execution. Give Team Builder a reproducible recurring failure, a fixed baseline and a bounded improvement budget. Require diagnosis, a comparison, independent verification and reversal on regression.
- Demonstrate a useful change in team structure or model routing on real held-out work at equal quality. A deterministic routing rehearsal cannot qualify. Include missed secondary findings and repair rounds in the comparison. Measure accepted output per constrained resource, review time, owner interruptions and delayed defects. A correctly rejected change proves the guardrail only.
- Before stable V2, repeat on a second task class, exercise research and fresh review, compare retrieval strategies, and distinguish new from returning players. Add complexity only where justified. Verify recovery after a model or strategy change.

**Evidence:** paired trial records, adopted and rejected changes, restored baseline and follow-up measurements. One promising comparison qualifies for a candidate review only.

### v3.0 · Autonomous studio

**Preview entry:** the V1 and V2 candidate trials have passed, their evidence is independently accepted and a supervised pilot is authorized. A preview may precede long-duration validation. If stable V1 and V2 are required before any V3 execution, wait for both stable gates.

- Give the factory an unseen idea for a small second game with one playable mechanic. It drafts its own design, acceptance conditions and production plan. Record any human design or implementation help. An intervention invalidates the corresponding autonomy claim.
- Produce a playable alpha with an independently verified core loop, verify a player action and consequence, repair a seeded fault and retain the comparison. Switch back to Assembled and verify project isolation and correct resumption.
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
