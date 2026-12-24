# Snapshot isolation rehearsal

`zeroth/isolation.py` rehearses supervised A-B-A switching between two frozen local project snapshots that have different project IDs. It uses the Python 3.11 standard library only. It runs no subprocesses, makes no network calls and never changes the working directory.

## Model

- `Manifest(project_id, revision, charter_digest, files)`: `files` maps flat file names to SHA-256 hex digests. `digest()` hashes the canonical ASCII JSON of all four fields, so the digest is bound to the project, the revision, the charter digest and the exact file hashes.
- `Snapshot(root, manifest, pin)`: `pin` is the expected manifest digest. Supply it independently, for example from a reviewed config. Do not compute it from the snapshot you are checking.
- `rehearse(a, b, callback, paused=None, temp_base=None)` either returns a deterministic summary or raises `IsolationError(code)`.

## Checks (fail closed)

1. The project IDs differ and the pins differ.
2. Root A, root B and the temp base are real directories, not links or reparse points. They must not overlap: neither root may contain the other, and the temp base may not be inside a root. Overlap is checked by realpath and by (dev, inode).
3. Both originals are verified before any visit.
   - The pin must match the manifest digest.
   - The directory must hold the exact set of names, with no extras and none missing.
   - Each entry must be a regular file: not a symlink, not a reparse point, link count 1, no exec bits, and no executable magic (`#!`, `MZ`, ELF, Mach-O).
   - Files are limited to 256 per snapshot and 1 MiB each.
   - The reader uses no-follow where available and checks file identity before hashing. Magic bytes are a heuristic. Treat all files as data.
4. Each visit (A, then B, then A) works on a fresh private `mkdtemp` copy.
   - Every file is re-hashed while it is copied.
   - The copy is verified before the trusted callback `callback(label, workdir)` runs.
   - The callback may make disposable scratch changes in its copy.
   - Cleanup checks the resolved parent before removing the copy. Cleanup failures invalidate the run and can leave residue. The rehearsal's private parent directory must then be empty.
5. Restoration of A is proven: the second A visit must see byte-identical data to the first A visit and to the original, and no files unique to B.
6. Both originals are verified again after the visits and must be unchanged.
7. The private temp parent is removed, and every required check must have been recorded.

The process fails closed with a short code if any of these happen:
- a supplied pause probe returns anything except the boolean False or raises;
- the callback raises;
- an I/O error occurs;
- a check is incomplete.

Codes contain no paths or file contents.

## Names

File names must be flat, lowercase ASCII matching `[a-z0-9]([a-z0-9._-]{0,62}[a-z0-9])?`, and must not use a Windows reserved stem (`con`, `nul`, `com1`, and so on). This rules out case and trailing-dot aliases, as well as Unicode aliases.

## Summary

The summary contains the status, the sequence, the list of checks, and for each project its ID, revision, charter digest, manifest digest and file count. It never includes paths or contents. Serialise it with `json.dumps(summary, sort_keys=True)`.

Use full source revisions for real manifests. Short identifiers are supported for synthetic rehearsals. A trusted host must provide a live pause probe outside offline fixtures.

## Assumptions

- This is not a sandbox for hostile code. The callback is trusted host code and could reach anything the process can.
- All ancestor directories of the roots and of the temp base are trusted.
- Nothing else writes to the snapshots or temp directories during a rehearsal. Only identity re-checks reduce TOCTOU risk.
- Bind mounts or other aliases that hide nesting from both realpath and (dev, inode) are out of scope.
- No production integration, game or preview is included.
