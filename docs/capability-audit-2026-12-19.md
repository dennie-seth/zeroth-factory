# Zeroth capability audit · 19 December 2026

## Codex assessment before comparison

Scope is the tracked tree at 4f1a9d48ef58f82c38c91a423a9b565958c83a55. I also knew the earlier supervised sprint results. This assessment distinguishes behavior shipped in Zeroth from work performed by its operators.

| Capability | Evidence | Boundary |
|---|---|---|
| Record and replay a decision | [Journal](../zeroth/journal.py) and [trial](../zeroth/trial.py) correctly accept the healthy pair and flag the moved anchor on a fresh database. | Both observations are fabricated by the same package. |
| Coordinate work across interruptions | [Resume queue](../zeroth/resume.py) stores attempts, checkpoints, pause and recipient cooldown. | A host must wake a worker. Actor names and evidence notes depend on trusted operators. |
| Detect missed handoffs | [CI trial](../ci/delivery_trial.py) defines two mailbox cases. [Observer](../zeroth/observe.py) reads the mailbox work table. | Synthetic handoffs. The resume queue uses jobs and a different control schema. There is no shared production receipt. |
| Plan, implement, verify and repair a game change | [Operating model](architecture.md) describes the desired loop. | No tracked worker adapter produces a game artifact from a plan. No execution path binds a queue attempt to an independently checked build. |
| Adapt teams and retrieve knowledge | [Decisions](decisions.md) and operating model specify goals. | No production Team Builder, role selection, retrieval service or model routing in this revision. |

Windows Python unittest discovery passed 36/36. In an empty temporary directory I initialized a separate resume database, submitted a request for a playable artifact at the checked revision, claimed attempt 1 and finished it with the single word completed. The state was done. Only queue.sqlite existed. A separate journal run and replay passed on the fixture. This is expected queue behavior. Keep message completion separate from product acceptance.

The tracked Python tree contains 592 lines under zeroth, 477 under tests and 58 under ci, including comments and blanks. The implementation itself largely rehearses checks and records work. File sizes and commit subjects cannot establish time spent. The missing capability is execution. Cutting tests would not supply it.

**Recommendation.** Connect one approved task to one bounded local worker and an independent artifact check. Require a new player action that fails on the starting build and succeeds on the output. Interrupt between output and receipt. Resume without repeating a completed effect. If the pinned checkout can already do this without an operator stitching the steps together, the priority changes to reproducing that path from a clean environment.

## Independent Claude assessment and comparison

Assembled Lead relayed a fresh context review of the GitHub tree at the same commit, without inherited conversation or memory. The reviewer lacked local experiment logs, Assembled sources, commit history and CI run records. Its conclusions apply to the tracked snapshot. The Windows test result above was verified locally.

Both reviews found working isolated tools, no autonomous production loop and no reliable time allocation data. Claude counted about 650 implementation lines including the 58-line CI driver. The counts agree once grouped consistently. The CI observer reads synthetic mailbox receipts within one trust boundary.

Claude prioritized a reproducible two-client Assembled adapter because it would connect the repository to a real game and test the room mapping. The reviewer would prioritize local inference if that integration were already reproducible, or reliability if concurrent agents broke coordination.

I prioritize producing one new behavior first. A successful adapter could replay an existing build even if the factory had never produced a change. The later local pilot used endpoint configuration, supplied tokens and vocabulary grants. It did not establish unassisted delivery. Preserve the two-client trial as the first integration test on an existing project and require it for Assembled readiness. If the small example only exercises a prewritten solution or a mock worker, reject that demonstration.

## Test the investment hypothesis

For each work session record one primary purpose (factory implementation, game trial or independent evaluation), duration, operator minutes, known provider usage, unknown usage, accepted outcome and rework. Count a session once even when it spans repositories. Compare time through accepted delivery, including fixes, at the weekly review. If the first real trial exposes unreliable claims or missing receipts, repair that boundary before adding more workers. If execution works but requires a commercial account, prioritize the local model path. See the [roadmap](../ROADMAP.md).
