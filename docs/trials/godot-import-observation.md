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
