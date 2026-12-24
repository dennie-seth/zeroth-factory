# Lantern · first supervised delivery · 19 December 2026

**One accepted game change. Factory releases remain on hold.** A fresh Claude Code worker supplied the complete rules for a collectible key, a locked exit and victory. The [starter](../../examples/lantern/starter.json) had no pickup or victory. Codex wrote the [engine](../../examples/lantern/play.py), visual interface, [independent reference](../../examples/lantern/check.py), delivery code and supervisory scripts. No operator edited the worker's game rules. The narrow state-table format made this simpler than authoring a game from a design document.

## Evidence

| Check | Observation |
|---|---|
| Plan | Conditional approval before dispatch. The operator fixed bounds, worker instructions, strict data validation, recheck rules and final rejection policy in the [amended plan](lantern.md) and [assignment](../../examples/lantern/assignment.txt). The operator verified the original hash. No second plan review. |
| Worker | One claim, one subscription-backed CLI call, no model tools. Plain JSON, three states. Only validated data entered the build alongside the frozen engine. |
| Interruption | Python deliberately called immediate exit after retaining the package and before closing the task. PowerShell reported failure. A separate process observed the active attempt and checked the previously printed receipt digest. Recovery never called the worker. |
| Behavior | 88 reachable combinations of player state and room, 440 action transitions plus the initial observation. Both unchanged starter and open exit failed at the initial view. |
| Faults that initially look correct | Six right presses exposed the bypassed lock. Pickup exposed a disabled transition. Restart after pickup exposed a retained key. All three failed independently. |
| UI | Hidden Windows Tk window with generated events. Checked player drawing and labels through a blocked step, pickup, victory and restart. No human session or pixel review. |
| Final verdict | A fresh Claude session read the code, rules, controls and receipts and approved this specific result. It did not execute the tests or independently calculate the digests. A separate operator step verified the bindings and completed the task. |
| Post-review | Parser tests cover malformed data and duplicate keys. ZIP replay rejected wrong digests, unexpected code, extra paths and oversized members. The extracted game passed the same 441 checks. Windows Python 3.12 passed 43/43 tests. |

## Reproduce the behavioral check

From the repository root with Python 3.11 or newer, run the following with the locally retained package. The ZIP contains the approved engine, rules, license and instructions. It is not published. The [replay command](../../examples/lantern/replay.py) uses the local trusted engine, rejects different engine bytes and treats rules strictly as data.

~~~sh
python -m examples.lantern.replay .zeroth/evening/Lantern.zip 6e4538ad485dd9a948f578a17ff2fe55cfbd860b8f44ad485727a858e5a4b5f9
python -m unittest discover -s tests
~~~

Play locally with Python and Tk by running python .zeroth/evening/build/play.py. Move with the arrow keys, restart with R and close with Escape. The standalone starter under examples/lantern has no solution. Use the starter for rollback.

## Accounting and limitations

Three Claude Max sessions used 16.228, 1.532 and 23.666 seconds respectively. The CLI reported a combined USD 0.164048 usage estimate. Actual billing was not independently measured. No paid fallback or extra purchase was requested. No owner intervention during execution. Codex selected the runtime and format, fixed an initial queue initialization bug (four failing delivery tests), launched the stages, reconciled the interrupted attempt, requested review and packaged the result. The owner did not playtest it during the trial.

The [delivery API](../../zeroth/delivery.py) expects trusted callers to freeze inputs, supply a bounded worker, enforce permissions and authenticate reviewers. Records on a single writable machine do not protect against deliberate rewriting. A receipt is retained before queue completion, so a crash in that final gap still needs manual reconciliation. This trial covers process interruption with an active lease only. No machine power failure, live quota exhaustion, hostile worker, long-duration operation or account-free generation was demonstrated.

Keep the Assembled integration test separate. The next factory improvement is a reusable supervised adapter with independently protected approval and a local inference option. Require a second, different assignment before claiming generality.

## Local receipt index

Files below are relative to the ignored .zeroth/evening directory. The parent revision is 4f1a9d48ef58f82c38c91a423a9b565958c83a55 plus the exact local inputs listed in the manifest.

| Record | SHA-256 |
|---|---|
| freeze.json | c6e39416fea63a95f764736ac1e946a24d3a93b713f2aba8e664f2352e267291 |
| output.json | 5650895d7aa3b9f52f5c1a0267084e5dfe7c3b018ef2d663a553c58f7948075d |
| checks.json | d459bd0c96cd8fbd55a47ab5503a9676fd7a765db46017a5f7bb9163eaa36140 |
| acceptance.json | ceb688b3ce6056a53a73965c8d9c84fff094b2996bc613d82707522074391e56 |

The provider adapter and per-run supervision scripts remain local. No credentials are required to replay a retained archive.
