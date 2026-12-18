# Operating model

Target architecture · The offline pilot covers [observation and replay](phase-0.md), [simulated handoffs and independent receipt checks](mailbox.md).

## One decision at a time

The Game Director defines an intended player decision and a way to recognize failure. The Executive Producer selects the next eligible outcome and reserves implementation and review capacity. Team Builder selects the smallest suitable team, drafts stage definitions of done and proposes an overall check. A reviewer independently maps those checks to the charter before execution.

Start with one active production item. For each stage retain the expected outcome, versioned inputs, actual observations, artifact hashes, verifier, failure reason, configuration and cost. Freeze a plan revision. Recheck affected stages when a dependency changes. A separate final verdict binds the exact artifact and criteria. Publishing a verdict and authorizing an external action are separate operations.

The intended loop is:

~~~text
eligible work -> reviewed plan -> reserved attempt -> isolated execution
    -> evidence -> independent decision -> accepted or bounded repair
~~~

The board exposes intent and owner decisions. A durable execution journal must own attempts, reservations and effects. Derive status from those records. Prove that concurrent claims, stale grants and delayed replies cannot bypass policy before connecting a live worker. A blocked item releases its work slot. Preserve any unresolved financial reservation.

## When a task fails

A missing permission goes to the decision queue. A missing dependency goes to the environment owner. An unchanged artifact with an identical failure needs a new diagnosis before another attempt. Conflicting obligations go back to planning. For a genuine capability gap compare an eligible stronger model, a different tool or a revised team recipe. Preserve the cumulative spending limit and independent review across changes. No implicit paid fallback.

## How the factory learns

Record positive and negative examples with their source, conditions of use, counterexample, date and superseding record. Keep shared knowledge distinct from game rules. Supply the goal, current stage, grants, mandatory obligations and last verified result by explicit ID. Optional retrieval follows role and project filters. After interruption revalidate this minimum context and reconcile external effects.

Investigate repeated failures and reserve exploratory time for alternatives. Periodically stop new assignments for a fresh assessment of the player outcome. Preserve a first judgment before exposing prior decisions. Consider simplifying or stopping work. New complexity must protect an obligation or show measurable benefit against a simpler control.

## Measure what arrived

Count a delivery when an independent reviewer can replay the player outcome. For research, count supported decisions to accept, change or discard a hypothesis. For production, recheck the integrated result after a week. Report cash, local compute, quota consumption, owner minutes, interventions, escaped defects and review delays separately. An empty sample is unknown.

Fresh virtual players receive ordinary controls and perceptible cues. Returning profiles retain individual experience. A separate analyst joins diaries with telemetry after play, including incomplete sessions. Compare builds with fixed agent versions. Recalibrate against people before drawing conclusions about the audience.
