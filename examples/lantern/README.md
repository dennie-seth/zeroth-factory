# Supervised Lantern adapter

[supervised.py](supervised.py) shows how to connect a trusted host to the [delivery API](../../zeroth/delivery.py). It is a follow-up example, separate from the historical [accepted run](../../docs/trials/lantern-results.md). It has no provider defaults, executable entry point or automatic retries.

The host pins its code, dependencies, revision, project, approval and spending limits independently. Compute manifest(inputs(), revision, maker_id, reviewer_id) in a trusted preparation step and record the approved digest outside worker control. Use an empty private directory per assignment. Call the following functions from a trusted host with explicit callbacks.

~~~python
from zeroth.delivery import Delivery
from examples.lantern.supervised import produce, finish

task = Delivery(private_directory, "lantern", maker_id, revision, approved_digest)
task.prepare()
attempt = task.step("claim")["attempt"]
output = produce(task, attempt, reviewer_id, policy, worker)
record_independently(task.key, attempt, output)

# A separate host process can continue here with the same task and active lease.
output = read_independent_record(task.key, attempt)
result = finish(task, attempt, output, reviewer_id, policy, reviewer)
~~~

- policy(task, stage) must raise on an unapproved input, incorrect checkout, pause, unavailable capacity, expired grant or missed cutoff. It can be called repeatedly. Reserve actual costs once per invocation in the provider adapter.
- worker(prompt_bytes) returns only UTF-8 JSON bytes. It receives the assignment and starter. No checker, expected verdict, credentials or execution capability is passed through the prompt.
- reviewer(request_bytes) receives the rules, source, checks and binding digests. A separate authenticated adapter must return a JSON-compatible dict with actor, output, checks, verdict and reasons. Only APPROVE for the expected reviewer and digests may complete the assignment. Identity strings alone do not authenticate anyone.
- The callbacks are trusted host code. Isolate model sessions, restrict their access and enforce deadlines outside this example. Validate pinned code before importing it. Keep provider receipts and usage outside the work directory.

If a reservation exists without durable output, hold for reconciliation. Never call produce again to recover. After verification or review starts, retained files prevent automatic repetition. Reconcile partial receipts manually. If the lease has expired, stop and consult the [queue recovery guide](../../docs/resume.md). Keep the starter untouched for rollback.
