# Plan binding guard (opt-in)

`zeroth.binding` stops duplicate delivery when two distinct Gate ledgers share one `plan_id`. Each registered plan is pinned to one ledger and one evidence folder within a single protected registry. All dispatch must go through this wrapper. Core modules are unchanged.

## API
- `create(path)` exclusively provisions a dedicated SQLite registry. It refuses existing paths and never resets or overwrites a registry.
- `bind(path, plan_id, ledger, folder)` immutably registers a 64 lowercase hex plan with a ledger and an evidence folder. Supply both paths as absolute canonical strings, for example with `os.path.realpath`. Paths must exist and must neither coincide nor nest with other bindings or the registry. The ledger must hold that plan with no steps, and the folder must be empty. Plan, ledger and folder are each unique across bindings. A repeat of the identical tuple, including device/inode, is a no-op. Conflicting registrations are refused. SQLite triggers forbid UPDATE and DELETE.
- `wake(path, avail, items, now, providers, probe)` takes ordinary availability items with `ledger` and an independently expected `plan_id` instead of `gate`. It reads the registry read-only and closes it before any callback. It opens only gates whose plan, ledger, folder and device/inode all match, and it calls `availability.wake` once. Opened gates are closed even when that call raises. Pause, clock and exception behaviour come from `availability`.
- Neither `bind` nor `wake` creates a missing registry. Both raise `ValueError` instead.

## Skip reasons
Skip reasons are fixed strings and never echo paths or errors:
- `malformed`: the item has a `gate` key or a bad plan_id, ledger or folder.
- `unbound`: no binding exists for the plan.
- `conflicting plan`: more than one item in the wake names this plan_id.
- `binding mismatch`: the ledger, folder or opened plan differs from the binding.
- `identity changed`: the device/inode differs from the one recorded.
- `missing`: the ledger or folder does not exist.
- `unreadable ledger`: the bound ledger could not be opened.

A skipped item keeps its id in place, so duplicate ids are still reported as `duplicate id` and are never filtered into a unique dispatch.

## Limits
- **Trust model:** The guard assumes trusted explicit host calls, one scheduler, stable protected local storage and exclusive host control of paths and callbacks. There are no guarantees against a hostile filesystem, path races, inode reuse or backup rollback. Where `st_ino` is 0, only paths are checked.
- **Live approvals:** Binding is not approval. Plan review, live quota, identity and reviewer independence remain host and gate preflight duties. They are re-checked at reserve time.
- **Plan hash changes:** A changed task, catalog or policy yields a new `plan_id`. The new plan needs a new pristine ledger, a new empty folder and a new binding. Old bindings are never rebound or deleted. Reconcile outstanding work before authorizing a different hash. Different plan hashes can otherwise repeat the same logical task. Existing work is never adopted autonomously.

## Safe deployment
1. Create the registry once on protected storage.
2. Bind each new run right after `Gate.create` and before its first wake.
3. Route every item through `binding.wake`. Never also pass the same ledgers to plain `availability.wake`.

## Crash handling
- **During create:** A crash can leave an unusable file that is refused later. Stop and verify there were no registered runs before provisioning a new path. Never delete a registry that holds bindings.
- **During bind:** A crash commits the row atomically or not at all. Re-run the identical `bind` before any wake.
- **During wake:** Wakes never write the registry. Recover the gate and evidence through `audit_gate` and the supervised host procedure.
- **Restored registry:** Treat suspected loss or rollback as a stop condition. A replacement registry could accept a second ledger. Reconcile all plans and external effects independently before resuming.
