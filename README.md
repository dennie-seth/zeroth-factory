# Zeroth Factory

**Build worlds. Evolve the factory.**

> An engineer had one particularly ambitious idea.
> To build a machine that could build worlds.
>
> She gave it knowledge, curiosity, and the ability to question its own decisions.
>
> Then she went to work on Monday.

Zeroth Factory is an open-source project working toward autonomous game production. The goal is to take a design through playable alpha, beta and release preparation while the owner retains creative authority and controls publication.

**Phase 0 is a small, offline experiment.** Can a factory tell a correct delivery from a convincing mistake? The same note reaches the same player. In one trial it appears in the wrong room. The demo succeeds only if the checker accepts the healthy example and rejects the other specifically for its location.

## Try it

Use Python 3.11 or newer with SQLite support. No installation, model keys, subscriptions or network services are needed after checkout.

~~~sh
git clone https://github.com/dennie-seth/zeroth-factory.git
cd zeroth-factory
python -m zeroth demo
python -m zeroth verify
python -m unittest discover -s tests -v
~~~

Use `python3` if that is your interpreter name. The first command inside the repository writes one pair of simulated receipts to `.zeroth/trials.sqlite`. Each run adds a new pair. Use `--db PATH` with both commands to choose another journal. Verification opens it read-only, checks digests and re-evaluates every stored pair.

~~~json
{"checks": {"healthy": [], "misplaced": ["anchor"]}, "ok": true, "run_id": "<unique ID>"}
~~~

An empty journal, missing evidence or mismatched check fails verification. The demo uses a fixed fixture and a local evaluator. It has no live game server, AI provider, protected evidence store or autonomous worker. The [next factory milestone](ROADMAP.md#first-assignment-and-definition-of-done) requires a playable change. The [Assembled trial](docs/assembled.md) checks integration with an existing game.

Verification also checks the ordered manifest and retained head before each append. For a legacy journal, keep the original and select a new path with `--db` for both commands. Existing empty files are rejected because truncation can leave zero bytes. These checks cannot detect a coordinated rewrite or restoration of an entire older database. Use local storage with atomic file creation and SQLite locking.

Try the [offline review queue](docs/mailbox.md) to rehearse duplicate messages, timeouts and recovery with simulated roles.

See the [supervised pilot report](docs/pilot-2026-12-18.md) for integration evidence and remaining V1 checks.

See the [first supervised delivery](docs/trials/lantern-results.md) for an isolated playable change, its broken controls and the limits of the trial.

## Follow the work

- [22-23 December sprint handoff and resource totals](docs/sprint-2026-12-23.md)
- [Factory readiness, recovery and trial decisions](docs/readiness-2026-12-23.md)
- [Roadmap](ROADMAP.md) · [Milestones](https://github.com/dennie-seth/zeroth-factory/milestones) · [Backlog](https://github.com/dennie-seth/zeroth-factory/issues)
- [The Laws of Zeroth and the Factory Constitution](CONSTITUTION.md)
- [Architecture decisions](docs/decisions.md) · [Operating model](docs/architecture.md)
- [Phase 0 contract](docs/phase-0.md) · [Assembled lessons and reuse audit](docs/assembled.md)
- [Harness and security trials](docs/assurance.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

Original project code is available under the [MIT License](LICENSE). Users choose their own providers. An account-free local model path is a release requirement still to be demonstrated.

See [Resuming a local sprint](docs/resume.md) for durable handoffs, quota waits and recovery.
