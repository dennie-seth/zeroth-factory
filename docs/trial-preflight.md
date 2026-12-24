# Trial preflight (stage zero)

`zeroth.trial_preflight.preflight(record, trusted)` is a pure validator for paired trials. It returns a list of failures. `assert_ready` raises `PreflightError` if that list is not empty. The validator runs nothing, assigns nothing and changes no policy. Unknown, missing, extra or mistyped fields fail closed. A bool is never accepted where an integer is required.

## Trusted assumptions

- The host supplies `trusted` from sources that the planner cannot write. This covers the current time, the cutoff, the pause flag, the call cap, the plan and artifact pins, the reviewer roster, retired plan digests, the six attestations and the worker count.
- Times are integer UTC epoch seconds. The host converts local deadlines. For example, 23 Dec 2026 23:30 Budapest is 1798065000.
- Digests are lowercase SHA-256 hex. The approval digest is SHA-256 over canonical JSON (sorted keys, compact separators, ASCII) of decision (required value `approve`), planner, reviewer, plan_digest, pins_digest and approved_at.
- Supply `trusted["record_digest"]` from a protected copy of the complete record after independently checking the approval receipt, identities, timestamps, budget and evidence. Never derive the trusted value from an incoming candidate. Digests alone cannot authenticate reviewers.
- Rehearsal and control outcomes are recorded honestly by the host. The validator checks only their shape and consistency.

## Plan template (copy into each proposal)

1. **Rehearsal** — baseline A fails, conditional B passes and restored A fails, all on fixtures `<digest>`. Regressions are green (`<n>` passed, 0 failed). All `<k>` setup calls are counted in the budget.
2. **Repair review** — every initial and repaired source is reviewed for safety, external access and clock use. Isolated public checks are repeated, including mutation, determinism and exceptions.
3. **Unknown withholds** — if any decision input is unknown, no comparison is reported.
4. **Unique verdict** — the specialist is skipped only with a unique final standalone `NO CONCERN` verdict in conditional arm B, complete evidence, passing checks and no adverse findings.
5. **Full pins** — protocol, public contracts, sealed cases, settings, selector, runner and authority source are pinned and verified before work.
6. **Cited schedule** — cite the host sprint plan `<source id>` and its binding cutoff `<epoch>`.

The proposal also records the following items.

- Positive call counts for the limit, setup and worst-case remaining work. The host must independently verify the count against the recipe.
- A distinct planner and independent reviewer, plus the approval timestamp and digest.
- Negative controls for both classes keyed by `1` and `2`, independent of routing arms. Each must pass primary and fail secondary before any worker starts.

## Out of scope

Paired V2 trial 1 stays closed. Add its plan digest to `retired_plans`. A new trial needs its own budget, approval and evidence.
