# What Godot actually loaded

24 December 2026 · Local headless experiment for [import evidence](engine-needs.md)

Godot loaded a texture with two incorrect pixels after a deliberate cache substitution. The source PNG, its import metadata, resource path and dimensions all stayed the same. All six engine processes exited successfully. This demonstrates a blind spot in a check based on source identity and process status alone.

## Reproduce

Run `python3 -I -B tests/godot_import_probe.py` on Linux with the pinned Godot 4.7.1 build at `/usr/local/bin/godot`. The [manual probe](../../tests/godot_import_probe.py) creates two disposable projects with separate home directories and empty import caches. It writes no customer files. The probe prints observations. Its exit status alone cannot establish a match.

Each project imports a 3 × 2 PNG. In row order the intended colors are red, green, blue, yellow, magenta and cyan, all opaque. The second source exchanges the last two colors. A new engine process loads `res://sample.png` through ResourceLoader on every observation. The probe reads all six pixels from the resulting CompressedTexture2D.

| Observation | Source | Generated texture | Last two pixels | Mismatches against source |
| --- | --- | --- | --- | ---: |
| First import | First | First | Magenta, cyan | 0 |
| Second import | Second | Second | Cyan, magenta | 0 |
| Substitution in first project | First | Second | Cyan, magenta | 2 |
| Original texture restored | First | First | Magenta, cyan | 0 |

The host froze the expected pixels and source digests before import. It checked the logs against that record separately. The substitution changed only the disposable generated texture. The restored file matched the original digest. No spontaneous engine failure was observed.

This measures texture readback. Rendered appearance, independent scan evidence, a production caller and automatic rejection before replay remain unverified. These public controls must stay separate from hidden assessment cases.

## A failed import can leave an old texture on disk

25 December 2026 · Follow-up with the same headless build

We repeated the import in three disposable projects. To reproduce this variation manually, use the probe's project and script with the first PNG. For a broken input, keep only the first 33 bytes of that PNG, through the end of the header chunk. For the warm cache, import the intact file first, then overwrite the source with those 33 bytes without clearing the cache. Run the headless import and the load script in separate processes. Compare source bytes before and after each step and inspect the generated texture directory.

| Input | Import exit | Cached texture | Load script exit | Pixels returned |
| --- | ---: | --- | ---: | ---: |
| Intact, empty cache | 0 | Present | 0 | 6 |
| Truncated, empty cache | 0 | Absent | 2 | 0 |
| Truncated, warm cache | 0 | Same digest as the intact control | 2 | 0 |

All source files stayed byte-identical during import and loading. The load script explicitly returns 2 when it cannot obtain a texture. Both broken runs reached that branch. The old file survived on disk but the loader refused it. Checking only the import exit code and file presence would have accepted the warm-cache failure. A preflight needs to verify that the current resource loads and that its pixels match the expected source before replay.

## Which import produced this observation?

27 December 2026 · Review of the captured process records

The second project loaded its own texture correctly. The first project loaded that same texture after substitution. Both load processes recorded identical arguments, exit code, standard output and standard error. Only the first project had the wrong pixels for its source. The clean and restored loads also produced identical records.

Hashing those fields alone cannot identify the attempt. The manual probe relies on the order of a single experiment. Keep its complete log and frozen expectations together. A detached load record cannot establish that a particular import succeeded.

For a future [import check](engine-needs.md#import-evidence), the host should capture the following evidence outside the writable project.

1. Before import, assign a run ID, project instance ID and import attempt ID. Record the build, engine and probe digests, resource path, source digest, expected dimensions and independently established pixels.
2. Record the import invocation, exit status, diagnostics and resulting metadata and texture digests for that attempt. Preserve earlier attempts separately, including failures.
3. Give each load its own ID and link it to the exact import attempt. Check the source and generated files again at load time. Retain the invocation, exit status, diagnostics and readback. Never pair a load with the most recent import in another project.

| Evidence | Decision before replay |
| --- | --- |
| Missing or ambiguous link, failed import, changed files or multiple readbacks | Hold and investigate. Keep all records. |
| Old texture on disk, load failed or no image returned | Hold. The current pixels are unmeasured. |
| Linked load returned the wrong resource, type, dimensions or pixels | Reject the mismatch and retain both expected and observed values. |
| One linked, successful load matches all frozen expectations and file identities | Record a match for this texture and attempt only. |

The manual experiment does not enforce these checks. A matching readback still leaves file scanning, rendered appearance and gameplay to separate checks.
