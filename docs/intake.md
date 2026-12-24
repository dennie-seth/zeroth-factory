# Idea intake (planning only)

`zeroth/intake.py` turns a strict JSON idea brief into an immutable **draft** and a prospective alpha acceptance contract.

**Planning only.** A draft grants nothing. It is not authority, a build, an actual game, a phase transition, an approval or a preview. Silence grants nothing.

## Brief

The brief is JSON text. Unknown, missing or duplicate fields are rejected. Numbers that are booleans or non-finite values are also rejected.

| Field | Rule |
|---|---|
| `project_id`, `author`, `plan_reviewer`, `final_reviewer`, `lead` | Lowercase IDs. The author and the two reviewers must all be distinct. The lead must not be a `worker*` identity. |
| `source_revision` | Full lowercase Git object ID of 40 or 64 hexadecimal characters. |
| `charter_digest` | Hex SHA-256. |
| `mechanic`, `experience`, `action` | One trimmed, printable text each. The mechanic is a single mechanic, not a list. |
| `consequence` | `metric`, `unit`, `before`, `after`. The before and after values must differ. |
| `controls` | 1 to 20 unique texts. |
| `capacity` | `max_sessions` and `max_hours`, each an integer from 1 to 1000. |
| `expires_at` | Integer epoch seconds. |
| `interventions` | Disclosure list. An empty list explicitly means "none". |

## Use

1. `draft(text)` binds the canonical JSON, contract and schema version to a SHA-256 digest.
2. `revalidate(draft, trusted_digest=..., project_id=..., charter_digest=..., source_revision=..., now=..., paused=False)` must run before any use. It fails in these cases:
   * the stored content was tampered with;
   * the digest does not match the trusted digest;
   * the project is foreign, or the charter or revision is stale;
   * the draft has expired;
   * the pause state is paused or unknown.
3. `check_lead_handoff(ack, ...)` accepts only `kind == "lead_ack"` from the expected persistent lead, for the expected project and draft digest, by the deadline. Pin a fresh handoff_id for each message. The acknowledgment time must fall between sent_at and now inclusive. A temporary worker receipt is never a lead acknowledgment.

The host authenticates the lead, reviewers and evidence independently. The worker prefix only screens names. An acknowledgment records receipt of a specific message and carries no approval. The host tracks missing acknowledgments and validates the charter and current permissions separately. Human assistance must remain visible when assessing autonomy.

## Acceptance contract

Independent acceptance requires the following evidence:

* plan review and final review;
* a healthy run;
* a seeded fault with recovery;
* project isolation;
* the before/after measurement;
* a control comparison.

Human comprehension and enjoyment stay `unknown` until people test the game. Missing evidence holds the milestone.

These decisions belong to the owner only: charter, core concept, quality floor, spending ceilings, grants, publication and authority expansion.
