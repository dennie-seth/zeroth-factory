# Assembled · first customer and reuse audit

Engineering review of [Assembled](https://github.com/dennie-seth/assembled/tree/b784ba47a625b4cc755fe37b3a74310c5cdef91a) at b784ba47. This source review did not rebuild the game. The local board remains in place. Zeroth has no live access to it.

## What we learned

- A moving silhouette used most of a frame-change budget simply by walking. Compare the image with the intended pose. Test frozen clips and swapped limbs as well as an approved walk. See [motion controls](https://github.com/dennie-seth/assembled/blob/b784ba47a625b4cc755fe37b3a74310c5cdef91a/docs/character-motion-negative-controls-T0361.md).
- Ignored scratch files disappeared with a temporary checkout. Preserve a small set of decisive inputs and failures before cleanup. See [evidence promotion](https://github.com/dennie-seth/assembled/blob/b784ba47a625b4cc755fe37b3a74310c5cdef91a/docs/assets/evidence-promotion.md).
- A correct digest establishes file identity. It cannot establish that a checker actually scanned the file, accepted its format or imported it into the game. Require all three receipts.
- After verdicts moved into an archive, reading only the current card text could return an empty sample. Reconcile event counts across storage changes. A missing observation must never produce a healthy score.
- In a [simulation helper](https://github.com/dennie-seth/assembled/blob/b784ba47a625b4cc755fe37b3a74310c5cdef91a/tools/sim/src/sim/run_inv14.py), an empty sample and two populations with equal medians but different spreads both returned a positive median-stability verdict. A helper can measure less than the game promises. Test the gap explicitly.

## Reuse decisions

The board is a Node application. Paths below are relative to [tools/board/src](https://github.com/dennie-seth/assembled/tree/b784ba47a625b4cc755fe37b3a74310c5cdef91a/tools/board/src). Start with behavioral contracts and regression examples. No board code or private traces have been copied.

| Existing component | Reuse | Boundary to test before adoption |
|---|---|---|
| runner/admissionDecision.js and launchReservation.js | Budget windows and reservation identities | Concurrent manual and automatic dispatch against one allowance |
| runner/runLog.js, runState.js and orphanReaper.js | Attempt history, heartbeat and recovery cases | Differentiate quiet work from abandoned work. Reconcile before dispatch |
| runner/usageLedger.js and costEstimator.js | Distinction between known and censored cost | Missing price must remain unknown across providers |
| runner/claudeCliRunner.js and verdictCrossCheck.js | Provider-specific event correlation | Keep CLI details inside adapters. Require artifact coverage independently of tool calls |
| runner/verifyRouter.js | Mapping of changes to required checks | Project paths, commands and agent names belong in the game adapter |
| lib/verdictArchive.js and runner/selfImprovementTrigger.js | Historical workload and recurring failure analysis | Verify coverage after migration and preserve denominators |
| lib/evidencePromotion.js | Capture evidence before worker disposal | Open evidence from a fresh environment without access to the original worker |

## First real trial

Freeze the expected location independently of returned data. On a test server with isolated state, player A leaves an allowed note at Ground Relay using the real client and disconnects. A different player B enters later with a fresh profile. Check database persistence, identity, location and visible text. Deliberately move the note without changing its ID or text. Require a location failure even if B sees it elsewhere.

Randomize fresh recipients between neutral wording and a useful hint. Hold the remaining conditions fixed. Record whether each note was visible, opened, understood and acted upon. Keep every assigned session and ask people what they understood after the choice. A valid experiment can yield an inconclusive design result.

The Phase 0 fixture supplies two fabricated observations. It does not run these steps.
