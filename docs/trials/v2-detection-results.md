# Observer diagnostic results, 23 December 2026

Keep full review and executable regression checks. Under the [registered method](v2-detection.md), both policies missed all three exact historical failures. Neither policy alleged any of those three on the revision. This measures specificity on one deliberately selected task. It cannot support V2 acceptance or a general reviewer accuracy estimate.

## Evidence

Both snapshots passed the seven original checks. With the three previously recorded regressions included, the original passed 7/10 and the revision passed 10/10. Each unexpected result below should have been a fault. Four reports were locked before scoring. The host recorded its scores before a separate tool-free session graded anonymized reports. All 12 binary judgments agreed.

| Original state | Replayed result | What the reviews found |
| --- | --- | --- |
| Pending step already has a receipt | held | The specialist noted the unchecked receipt but omitted the resulting held status. |
| Started marker uses false for sequence zero | delivered | Neither review identified the type confusion. |
| Final step retains unverified unknown evidence | delivered | The specialist traced the same missing check to delivery on an implementation step. It did not identify the final-step case. |

The last finding is useful at the root-cause level. The preselected criterion requires the specific invalid state. Treating the implementation example as equivalent would give both policies one match and leave their comparison unchanged. The historical failures were already covered by the revised observer tests before this diagnostic.

Both general reports raised concerns. The conditional selector required a specialist twice, before either specialist report was available. Both policies therefore used identical reports. There were zero hypothetical omissions and zero measured savings. The risk of skipping a specialist after a clean general verdict on faulty work remains untested.

## Cost and next checks

The four reviews used 100,626 tokens and 508.995 provider seconds. With protocol review and scoring, six Claude Max sessions used 117,861 tokens and 547.686 provider seconds. Counts include cache reads and creation. The CLI estimate of USD 1.608120 is a usage estimate under the subscription. No repair sessions were included.

Separate unverified concerns include access errors during path checks, transient inconsistent observations during writes, invalid numeric output on the original, stray files, deadline wording, resource limits and handling of unknown outcomes. Check which apply to the current version under its documented storage assumptions. Preserve the historical sources and reports separately. Future trials should distinguish root-cause recognition from exact reproduction before dispatch.
