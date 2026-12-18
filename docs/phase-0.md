# Phase 0 · a delivery loop you can challenge

**Goal.** Run one local synthetic task, preserve its evidence across process exits, and make a false acceptance visible. The scenario comes from a game where two players communicate across sessions. A note that looks correct but appears at the wrong location must fail.

**Plan before implementation**

1. Freeze a versioned task with the required anchor, note identifier, template and two different synthetic identities. Keep the expected values separate from the simulated worker's output.
2. Write executable tests first. A valid observation passes. A misplaced note, missing result, wrong identity, wrong template and an empty measurement fail. The evaluator must identify the specific failed check.
3. Execute paired trials from a CLI with no accounts, external packages, remote model or network. Preserve contract, observed result, verdict and hashes atomically in a local SQLite journal. Reopen the journal in a new process and recompute checks. Tampering or missing records must yield a nonzero exit.
4. Review the evidence, publish reproducible instructions and create the backlog. Keep public claims limited to this fixture.

**Boundaries.** This is a deterministic rehearsal of an evaluation contract. The worker and evaluator share a process. The journal is local and writable by its owner. Hashes catch accidental drift, not a malicious replacement of the database. V1 requires independent witnesses, actual clients, server persistence, real local inference, resource controls and recovery trials. See the [roadmap](../ROADMAP.md).

**Reproduction.** Run the [quick start](../README.md) from a fresh checkout. Require both the positive result and the expected specific rejection. A syntax error, process failure or indiscriminate rejection cannot satisfy the trial.
