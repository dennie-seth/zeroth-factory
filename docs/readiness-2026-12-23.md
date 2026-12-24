# Factory readiness · 23 December 2026

**Keep supervised delivery and full independent review.** The [roadmap](../ROADMAP.md) defines acceptance. This index records local evidence and open questions. No version has been promoted.

## What can resume safely?

| Situation | Host action | Evidence |
| --- | --- | --- |
| Output and final approval survived a crash before queue completion | Use the retained approval only on the matching active lease, with independent output and acceptance pins and the expected reviewer. Check completion before invoking any producer. Hold expired or ambiguous attempts. | [Recovery](../zeroth/recovery.py) and [replay tests](../tests/test_recovery.py) |
| One provider is waiting for a reset | Preserve the verified reset time and consider unrelated eligible work. A scheduler must wake the host and recheck pause, grants and budget. | [Availability tests](../tests/test_availability.py) and [host responsibilities](supervised-host.md) |
| A started call lacks a receipt | Hold the reservation. Verify worker status and external effects before intervening. Never remove the start marker to force a retry. | [Process tests](../tests/test_supervised_process.py) |
| The observer returns a fault | Hold work. Preserve evidence. Recheck after writes settle because the ledger transaction excludes the evidence directory. Inaccessible paths can also cause a fault. Escalate unresolved discrepancies. | [Observer](../zeroth/audit_gate.py) and [regressions](../tests/test_audit_gate.py) |

The host supplies the scheduler, authenticated identities, a trusted clock and protected storage. A worker receipt does not establish that a persistent lead read a message. The [handoff check](intake.md) needs a matching acknowledgment.

## What remains open?

### V1 · Delivery

The [Lantern handoff](trials/lantern-handoff.md) covers one supervised change. Human playability and visual quality await review. The active-lease recovery tests above address one interruption described in that historical report. They do not establish recovery after lease expiry. Keep the account-free open-model run on the release checklist even while implementation is deferred. Independent package, security and player evidence must meet the [delivery gate](../ROADMAP.md).

### V2 · Adaptive production

[Team planning](../zeroth/team.py), [preflight](trial-preflight.md) and [bounded evaluation](case-runner.md) support experiments. The [first proposal](trials/v2-paired-stop.md) stopped before assignment. The [second comparison](trials/v2-paired-2-results.md) saved 33.2% of operational tokens on clean synthetic work. Execution order was A then B for one class and B then A for the other. Both blinded graders saw A first. The [independent assessment](trials/v2-paired-2-review.md) withheld acceptance.

The [historical diagnostic](trials/v2-detection-results.md) found zero exact matches for three reproduced failures under either policy. The specialist identified a related cause. Both general reviews triggered specialist review. A skipped specialist on faulty work remains untested. Preserve executable checks even when reviewers agree.

Next, source two independent production tasks with demand recorded before assignment. Freeze the baseline, resource ceilings and acceptance checks before dispatch. Score root causes separately from exact failures. Compare identical faulty inputs for detection and separate held-out assignments for production. Track repairs, delayed defects, review effort and interventions. Keep full review if a required check fails or the comparison remains inconclusive.

### V3 · Planning only

[Idea intake](intake.md) records a prospective contract. [Snapshot isolation](isolation.md) checks bytes. The [switch check](switch.md) also verifies project identity, charter, revision and expiry on each visit. Run the synthetic checks from the repository root.

~~~text
python -B -m unittest discover -s tests -p "test_switch.py"
~~~

These disposable visits establish no live project resumption. Preview requires independent acceptance of both earlier candidate trials and an authorized supervised pilot. The unseen idea, playable alpha, human tests and sustained operation remain ahead.
