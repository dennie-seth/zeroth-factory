# Local distribution inventory

24 December 2026 · Issue 8 · Supervised evidence only

The source ZIP and the retained game ZIP serve different purposes. The source includes the Lantern starter. The accepted game remains local. Neither archive represents a new release.

## Source snapshot

The local Git ZIP for `784e4b37b85339f4c3e7b2c773236aa6813703f4` contained exactly the 100 tracked files (462,272 uncompressed bytes), including the MIT license. All member CRCs passed. The list included 53 Python files, 38 Markdown files, two workflow files, two JSON files, one text assignment and four files without suffixes. No private `.zeroth` directory appeared. The observed ZIP SHA-256 was `416c0b782f5f8e24db0b7878a95816c3923feb9ad4aa45c36fdc3bf4402b9b50`.

The working sample taken before writing this report covered those paths and five additional files for retrieval and session measurement. Six tracked paths contained pending edits for recovery, documentation and tests. Six more differed only in line endings. The committed ZIP therefore excludes the local recovery fix and session metrics. Repeat this inventory on the actual release candidate.

Static Python import inspection used the Windows Python 3.12.1 standard library list. All absolute import roots in both samples belonged to that list or the local `zeroth`, `examples` and `ci` trees. This check cannot identify every dynamic dependency, runtime component or copied code fragment. Four separate workflow dependencies use full commit pins in [verify](../../.github/workflows/verify.yml) and [observe](../../.github/workflows/observe.yml). Checkout, Python setup and artifact upload and download run in CI. Their implementations are outside the ZIP.

## Retained Lantern build

The [independent archive digest](lantern-results.md) matched. All four members passed CRC checks with no duplicate names. The engine and rules matched the retained output receipt. The engine also matched the committed example. No archive code ran during inventory.

| Member | Bytes | Evidence |
| --- | ---: | --- |
| play.py | 5,779 | Imports json, pathlib, sys and tkinter |
| rules.json | 229 | Worker-produced game data |
| LICENSE | 1,068 | Byte-identical to the repository MIT license |
| README.txt | 268 | Requires Python 3.11+ and Tk, describes controls |

Python and Tcl/Tk are supplied by the host. The ZIP contains no interpreter, provider client, model weights or separate art assets. License text presence alone cannot establish rights to every contribution.

## Test coverage and remaining work

The freshly extracted source ZIP ran 224 tests on Windows Python 3.12.1. Of these, 222 passed and two skipped. The pending working sample previously ran 234 with the same two skips. A disposable Windows fixture returned error 5 for hardlink creation and 1314 for symlink creation. Metadata tests passed. Under WSL Python 3.12.3 all 17 isolation tests passed in a disposable Linux directory, including both real link rejection cases. Native Windows link coverage remains open.

Before distribution, repeat against the final bytes, verify the actual runtime and workflow versions against current advisories, review provenance and redistribution terms independently, and run the native link tests where supported. No advisory assessment or release authorization is implied.
