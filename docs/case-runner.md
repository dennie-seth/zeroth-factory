# Case runner

`zeroth.case_runner` is a pure harness. It runs data-only cases against a trusted callable `fn(data)`. That callable must already have passed a manual safety review.

## API

- `case_digest(cases) -> str` validates the cases. It returns the SHA-256 hex digest of their canonical JSON. That JSON is compact, uses ASCII escapes, has no NaN and keeps the supplied key order. Invalid cases raise `CaseError(code)`.
- `run_cases(fn, cases, *, expected_digest) -> str` returns a JSON report. The digest must be pinned externally, for example in reviewed config. Do not compute it from the same untrusted input at run time.

## Case format

The cases must be a nonempty list of dicts. Each dict has exactly the keys `id`, `input`, `expected` and `covers`.

- **`id`:** a unique string matching `[A-Za-z0-9_.:-]{1,64}`.
- **`covers`:** a nonempty list of unique obligation IDs that use the same pattern.
- **Allowed values:** only the exact native types `dict` (string keys), `list`, `str`, `int`, `float` (finite), `bool` and `None`. Tuples, subclasses, non-string keys, NaN and infinity are rejected.
- **Limits:** depth 64, 100,000 nodes in total, strings up to 65,536 characters each and 1,000,000 characters combined per tree including keys, no surrogate code points, |int| ≤ 2^63.

## Semantics

1. Validation and the digest check both happen before any call. A failure returns `{"pass": false, "error": code, "results": [], ...}`, and `fn` is never called.
2. All cases run once, in supplied order, and then all cases run again. Every call gets a fresh deep copy of the input, with the dict order unchanged.
3. Input mutation is checked after every call, including calls that raised. This check is strict and order-sensitive.
4. Outputs must be valid, bounded JSON values. The two runs must agree with each other and with `expected`. The comparison is strict about type: `True`, `1` and `1.0` all differ, and so do `0.0` and `-0.0`. Key order in JSON objects is ignored, but list order is not.
5. There is no short circuit. Every case is evaluated.

## Report

The report has these keys, serialized with sorted keys:

- `pass`
- `digest`
- `error`
- `results`: a list of `{id, pass, reasons}`
- `obligations`: maps each ID to a boolean. An obligation passes only if every case that covers it passes.

The reason codes are `ok`, `exception`, `input_mutated`, `output_invalid`, `nondeterministic` and `mismatch`. The report never contains raw inputs, actual or expected values, exception messages or tracebacks.

## Host responsibilities

Use a separate process with time and memory limits. The harness calls reviewed code in process and catches ordinary exceptions. The host must treat interruption or a missing report as incomplete evidence. Two samples can expose state changes but cannot establish purity. Input comparisons cover observable changes at return. Shared references become separate JSON values. The harness compares sorted output digests across passes and records mismatches even when the function also mutates its input.
