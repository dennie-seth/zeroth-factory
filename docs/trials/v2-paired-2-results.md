# Paired V2 trial 2 · Conditional specialist review

22–23 December 2026 · Local supervised evaluation · **Candidate review only**

The host accepted two products under each policy. Conditional review used four operational calls versus six for fixed review. It saved 11,849 operational tokens (33.2%). Including half the shared overhead per policy reduces the token saving to 11.9%. **Fixed full review remains the default.**

The two pairs used real model-generated Python implementations and synthetic assignments. Neither pair exposed a product defect. We learned what it cost to review clean submissions. We still need evidence that conditional review catches subtle defects on independent production work.

## What changed

The [first trial](v2-paired-stop.md) stopped before assignment. For [trial 2](v2-paired-2.md), the host froze the procedure before separate sessions designed the public contracts and sealed the private checks. Team Builder attributed recurring omissions to attention to primary outputs, weak boundary coverage, type confusion and incomplete evidence bindings. The independent reviewer rejected the first proposal for incorrect digest abbreviations, incomplete pins and a circular approval step. The single permitted revision used a full host-supplied digest annex and separated review from preflight. A fresh reviewer approved the revised proposal before worker assignment.

A required a general reviewer and a specialist. B kept the general reviewer and skipped the specialist only with complete authenticated evidence, safe source, passing public checks, no adverse findings and one final standalone `NO CONCERN`. The host checked each verdict against the actual review. Neither policy changed mandatory approval or release requirements.

Each implementation pair received byte-identical prompts in separate tool-free Claude Max sessions. Codex inspected source safety, ran bounded disposable processes and checked receipts. The host made no edits to measured products. Each task allowed one repair per submission. Neither required one.

| Task and order | A calls | B calls | A / B missed secondary IDs | Result |
|---|---:|---:|---:|---|
| Room-visit learning report, A then B | 3 | 2 | 0 / 0 | Both accepted |
| Milestone readiness diagnostic, B then A | 3 | 2 | 0 / 0 | Both accepted |

Each product passed four public cases and 14 sealed cases. The harness ran each case twice to check repeatability, mutation and exceptions. Private checks began after all four final hashes were locked. The host checked initial and final versions separately even though their bytes matched. Both blinded graders evaluated seven obligations per product, with 28 of 28 marked met. A separate static review 14,408.866 seconds after the last lock found no delayed defect. These checks cannot prove exception safety for every possible input.

## Resource accounting

The trial used 19 of 25 permitted calls. Nine were shared across both arms, including six setup calls, two blinded graders and one delayed reviewer. Review seconds below count general and specialist calls only. Each arm had zero repairs and zero owner interruptions.

| Resource | A operational | B operational | Shared | A with half shared | B with half shared |
|---|---:|---:|---:|---:|---:|
| Calls | 6 | 4 | 9 | 10.5 | 8.5 |
| Input tokens | 12 | 8 | 18 | 21 | 17 |
| Cache read | 1,969 | 0 | 0 | 1,969 | 0 |
| Cache creation | 20,642 | 14,632 | 81,742 | 61,513 | 55,503 |
| Output | 13,042 | 9,176 | 46,300 | 36,192 | 32,326 |
| Total tokens | 35,665 | 23,816 | 128,060 | 99,695 | 87,846 |
| Provider seconds | 118.3510 | 79.8530 | 398.1690 | 317.4355 | 278.9375 |
| Review seconds | 83.274 | 38.466 | 0.000 | 83.274 | 38.466 |
| Host minutes | 4.144 | 2.708 | 14.220 | 11.254 | 9.818 |
| CLI estimate USD | 0.4264178 | 0.3006080 | 1.5800080 | 1.2164218 | 1.0906120 |

Each token category is counted once. CLI estimates are informational. Actual billing and the provider model identity are unknown. Fractional calls represent accounting allocations. The same two accepted products form each numerator.

| Accepted products per unit | A operational | B operational | A with half shared | B with half shared |
|---|---:|---:|---:|---:|
| Call | 0.3333333 | 0.5 | 0.1904762 | 0.2352941 |
| Token | 5.607739e-05 | 8.397716e-05 | 2.006119e-05 | 2.276712e-05 |
| Provider second | 0.01689889 | 0.02504602 | 0.006300493 | 0.007170065 |

The ledger spans 45,362.737 seconds from the first setup interval through delayed review. It includes 725.034 minutes of scheduler gaps. Host time subtracts provider time from measured Windows intervals and includes 465.364 shared seconds of controls and preparation. Timing is approximate. An initial inventory interval of about 62 seconds during context recovery remains in the gap. About 80 seconds of closing work, including rollback verification, followed the ledger. The scheduling cadence and four-hour follow-up delay limit conclusions about delivery speed.

Outside this comparison, registration took about 1.2 host minutes. The first trial used five calls, 70,032 tokens and 298.845 provider seconds (CLI estimate USD 1.001276). Its protocol drafting used one call, 7,192 tokens and 46.311 seconds (USD 0.120564). The remaining 13 earlier calls used 297,097 tokens and 1,854.206 seconds (USD 5.147748). Three direct coordination interactions were reserved separately with unknown usage.

## Controls and limits

- One deliberately faulty stand-in per class passed a primary check and failed a secondary check. This shows that the sealed tests can detect selected defects. The reviewers never saw these controls.
- On the same five fixtures, only B skipped a specialist on clean evidence. Failed checks, concern, missing review and ambiguity required one. Restoring default A required a specialist on all five. The host retired both trial plans.
- Before and after rollback, 188 Windows tests passed with two link-related skips. The Linux isolation suite passed all 17 checks both times, including those two.
- Both random label draws put A first. Separate fresh contexts reduced carryover, but the same provider, shared contracts and common ordering could correlate errors. One sample per class and policy cannot establish equal defect detection. Public checks omitted some malformed inputs and duplicate errors.
- B met the registered limits on review seconds, tokens, active host time, repairs, missed findings and interruptions. Each B submission took the clean path. The trial gives no measured repair-path comparison.

The next review should assess whether the workloads satisfy the [roadmap](../../ROADMAP.md) requirement for real held-out work and whether a follow-up should include submissions with independently confirmed defects. No policy adoption, stable V2 claim or V3 preview follows from this result.

## Local evidence

The host retained the raw receipts, source locks, sealed diagnostics, grades and rollback logs privately. The following SHA-256 values identify the records used for this summary. They allow comparison with local copies. The summary alone cannot reproduce the private checks.

| Record | SHA-256 |
|---|---|
| v2b-ledger.jsonl | `2d148a4a53eca08a9160b8b7db2a8ee9c20dd3db0ebbac268f721aa25b5f2499` |
| v2b-final.json | `17b80c9bbcb4eef6f032f5f17e1031b453cd202b6e4e286fae31391e937a23dd` |
| v2b-e2.json | `2808141c36cf84b53573edc3550aa3b8374a8a7d1f7a8c9f2e4d06527860e82c` |
| v2b-prior.json | `be9d4114368632463d76ec5d3f06d8229a125ab9b5d9055023c00dcf437eebd7` |
| v2b-retired.json | `c63362fdf0f3d8d58628d7437dc7fdd7c009ae36394958600a292b4d41eee2ec` |
