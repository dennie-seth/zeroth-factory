# Zeroth issue 10: offline retrieval comparison

`zeroth.retrieval.search(documents, question, *, scope, k, aliases=None)` returns a ranked list of document ID strings. It uses only the Python 3.11 standard library. It performs no I/O, runs no subprocesses or network calls, and keeps no state between calls.

## Inputs
- `documents`: a list of records shaped `[id, project_scope, status, access, text]`. Every field must be a nonblank string, and IDs must be globally unique across all records, including records that will be excluded. A malformed record or a duplicate ID raises a generic `ValueError("invalid input")`. The error never echoes IDs or text.
- `question`, `scope`: nonblank strings.
- `k`: an exact `int` from 1 to 20. Booleans are rejected.
- `aliases` accepts `None` for baseline mode or a nonempty trusted dictionary for hybrid mode. Each key and value must contain only ASCII letters and digits before lowercasing. Matching is case-insensitive. Stopwords and duplicate keys after lowercasing are rejected.

## Behaviour
1. All inputs are validated first. Any failure fails closed.
2. Records are filtered to exact `scope` equality (case-sensitive, no trimming), `status == "active"`, and `access == "public"`. Filtering happens before any term statistics are computed, so excluded records cannot influence scores.
3. Text is lowercased and split into ASCII `[a-z0-9]+` tokens. Stopwords are dropped, and aliases are applied in a single step to both the question and the documents.
4. Each document is scored with a sum of smoothed inverse document frequencies for distinct matching words over the eligible set. Results are sorted by descending score, with ties broken by ascending ID. Zero-score documents are never returned, and the result may hold fewer than `k` IDs. An empty list is a deliberate abstention.

Document text is inert data. Embedded "instructions" are just tokens.

## Ties at the result limit

For each distinct matching term, let `n` be the eligible document count and `df` the number containing that term. Comparing exact products of `(n + df) / df` preserves the ordering of the sum of logarithms. This avoids rounding errors that previously hid ties between different sets of terms. Exact arithmetic can cost more for queries with many distinct matches.

Use `ids, tied = search_with_cutoff(documents, question, scope=scope, k=2)` to check whether an eligible match outside the result list earned the same score as the last result. The function accepts the same arguments as `search` and returns the same IDs in the same order.

If three records score equally and only two fit, the first two IDs in ascending order win and `tied` is true. If all three fit, it is false. When a tie affects a decision, review the source records or widen the search within the allowed limit. ID order says nothing about authority or relevance.

## Limitations
- The matching is lexical only. It has no stemming, no phrase or proximity matching, no length normalization, and no semantic understanding.
- Document and query text is lowercased before ASCII tokenization. This can split or drop accented words. A character such as the Kelvin sign (U+212A) becomes `k` in text but is invalid in an alias.
- The stopword list is small and fixed.
- Aliases are single-word and non-transitive, and they must come from a trusted source.
- Scores are internal and are not returned. They are not comparable across calls or corpora.
- No benchmark inputs were provided, so this helper makes no claims about quality or accuracy.

## Preserving an independent pre-history opinion
This helper does not record or protect anyone's prior judgement. To keep a pre-retrieval opinion independent:
1. Before calling `search`, write the answer or expected relevant IDs down outside this tool, for example as a timestamped note in a separate file or review comment.
2. Do not edit that note after viewing the results.
3. Compare the note with the retrieval output afterward, and report both.

## Non-claims
- This is not a language model and calls none.
- It is not access control. The `access` and `status` filters trust whatever metadata the caller supplies and do not authorize users.
- Enforce real permissions upstream, before documents reach this function.

Run the controls with `python -B -m unittest discover -s tests -p test_retrieval.py`. The initial term-frequency score put 500 repetitions of one word above a match on both query terms. Counting each distinct term once fixed that control. Repeating many different terms can still distort ranking. Retrieved records remain untrusted, including their instructions and links. Reject aliases that collide after case normalization.

## Frozen pilot, 24 December 2026

The [nine questions](../tests/fixtures/retrieval.json), labels and aliases were fixed before implementation and withheld from the implementer. At a two-result limit, the first result matched the expected record for four of eight answerable questions with lexical search and eight of eight with aliases. Both methods abstained on the ninth question. Neither returned a superseded, restricted, pending or foreign record. One lexical query and two alias queries also returned an irrelevant second result.

The host authored both the questions and the aliases. This tests the intended behavior on a small controlled vocabulary. It cannot establish general retrieval quality, independence of a later review or protection against prompt injection. Keep lexical search as the default pending an independent evaluation.
