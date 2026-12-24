# Lantern review · 19 December 2026

**Accept the individual change. Keep the factory supervised.** The worker supplied three states of game logic. The operator supplied the game engine, graphics, constraints, independent behavior checks and orchestration. A fresh Claude session reviewed the evidence without executing it. No release, paid fallback, new assignment or change to Assembled.

## What to try

Extract the local Lantern.zip and run play.py with Python 3 and Tk. Walk right six times. The player should stop one tile before the gate. Go up, then left twice to collect the key. Return to the gate, win and press R. Confirm the key and lock return. Esc closes the window. Human playability and visual quality await review.

## Evidence since acceptance

- [Accepted trial](lantern-results.md) records one worker call and a supervised restart. A clean temporary extraction on Windows Python 3.12.1 matched the four expected archive members, license, CRCs and pinned game bytes. The packaged engine passed 441 headless observations including 440 transitions across 88 states. The last UI test used generated keys in a hidden window.
- [Reusable example](../../examples/lantern/README.md) separates production from verification and names the host responsibilities. We checked input hashes and role changes. We did not run another production job through this example.
- [Five additional recovery tests](../../tests/test_delivery_recovery.py) and [four existing delivery tests](../../tests/test_delivery.py) passed on synthetic data in temporary directories. The earlier 43-test suite already included the four. A lost output receipt blocked completion until the exact saved bytes were restored. Two concurrent requests allowed one producer. An exit after saving acceptance but before closing the queue still needs manual reconciliation.
- Local evidence under .zeroth/evening includes clean-zip.log, synthetic-recovery.log, synthetic-approval.log and the original receipts. No independently protected ledger, local model inference, automated recovery after lease expiry or second project was established.

## Resource check

The proposed 70/20/10 split concerns weekly work time. Active time by category was not measured. Gaps between scheduled checks are not working time.

| Purpose | Weekly target | Observed Claude CLI elapsed | CLI estimate, USD |
|---|---:|---:|---:|
| Factory implementation | 70% | Unmeasured | Unknown |
| Game change | 20% | 1.532 s | 0.011600 |
| Independent plan and final reviews | 10% | 39.894 s | 0.152448 |

Of 41.426 recorded CLI seconds, about 96% went to the two reviews. This excludes Codex engineering, operator oversight and local testing. The aggregate estimate of USD 0.164048 is not a verified invoice. The weekly hypothesis remains untested. Next time record active minutes by purpose, manual interventions, failed attempts and time through accepted repair.

## Decision for review

Keep the full independent checks. Prioritize reconciling the final receipt gap and protecting approvals outside the worker's write scope before increasing concurrency. A second assignment needs separate authorization after the pause.
