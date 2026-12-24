# Paired V2 trial 1 · stopped before implementation

On 22 December 2026 the independent plan reviewer rejected the Team Builder proposal. The host closed the trial at Stage 0. No worker received an assignment. No product was scored and neither routing strategy has a measured productivity result. The fixed full review remains in effect. The local regression suite passed 146 tests after closure.

The review identified six gaps in the standalone proposal. The host had already rehearsed rollback and supplied additional constraints separately. The proposal still omitted checks that a future operator would need to reproduce the trial.

| Gap | Requirement for a future proposal |
|---|---|
| Missing preflight rehearsal | Verify baseline, conditional routing and restored baseline behavior against the same fixtures. Record all setup calls. |
| Incomplete checking of repairs | Review every initial and repaired source for safety, external access and clock use. Repeat isolated public checks, including mutation, determinism and exceptions. |
| Unknown decision evidence | Withhold comparison whenever any decision input is unknown. |
| Ambiguous general verdict | Require a unique final standalone verdict, complete evidence, passing checks and no adverse findings to skip the specialist. |
| Incomplete pins | Verify both the selector and check runner alongside all other inputs before work. |
| Uncited schedule | Cite the host sprint plan and its binding 23 December 23:30 Budapest cutoff. The reviewer lacked that source. The cutoff remains in force. |

Five shared trial calls consumed 298.845 provider seconds and 70,032 reported tokens including both cache fields. The CLI estimate was USD 1.001276. Actual billing is unknown. These totals exclude protocol drafting, host effort and scheduler gaps. There were zero operational calls. No private control or product checks ran. The private fixtures remain withheld.

The local plan digest was 5de42b553e70394f8c29d8660bbb10e51fc3bcb7a338f747aa153a046703efad. The verdict digest was 61a1e4666cbc1bcc3867bdffd099e96cdba298274c539d69f235d9a5acea70a6. Preserve the [preregistration](v2-paired.md) and the rejection. Any new trial needs its own budget, independent approval and evidence.
