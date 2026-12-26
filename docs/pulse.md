# Minute watchdog

Return diagnostic codes in a list, tuple, set or frozenset. Use an empty collection for a successful observation with no signals. A bare string, mapping or other unsupported result records an observer failure and breaks continuous coverage.

Use the operating system to call `zeroth.pulse.tick(path, now, observe)` once a minute in an unprivileged session. Give the observation a hard timeout shorter than one interval. The callback returns short diagnostic codes from a trusted adapter. Keep raw messages, personal data, commands and credentials out of these codes. The watchdog uses SQLite and the standard library. It does not contact a model or start a worker.

Each invocation commits a start before sampling. An overlap within the 90 second tolerance skips the callback. After a longer gap the next invocation marks an unfinished observation interrupted and starts a fresh read. A late result cannot overwrite the newer tick. Only observations are safe to repeat. Keep dispatch receipts separate.

Read `summary(path, int(time.time()))` from a separate process. Check the age against the current clock even if a cached report looks healthy. Treat failure, interruption, a stale sample and missing data as unknown coverage. A change flag means a new signal set or a gap. The first observation establishes the baseline. Matching adjacent samples provide estimates grouped by signal set. Those estimates cannot prove that a worker was idle throughout an interval.

For a 24-hour trial, require at least 86,400 continuous observed seconds, independently test recovery, and inspect the adapter and OS action for any path to model calls. A simulated day only tests arithmetic. A sleeping machine cannot monitor itself. Configure missed runs to resume at login or wake, and use a separate trusted observer if outage warnings are needed while the host is offline.

Stop the schedule before archiving the private database. Removing the task leaves the journal intact.

## Independent observation

Run `zeroth.sentinel.inspect(path, now)` in another process. It reads the journal even when the minute task has stopped updating its cached report. Use a separate journal for this process. Only send a local alert for a persistent condition and rate-limit repeated alerts. Two jobs using one OS scheduler share its failure modes. An optional independent host can inspect a minimal last-seen timestamp, with the owner's permission.

Pass only a login flag and timezone-aware expiration to `login_signal`. Check the expected provider and account type locally before doing so. An apparently current login says nothing about remaining capacity. When a window resets, request a fresh reading before dispatch. Never retain a raw account response.

## Exercise a local handoff

Run `python -m examples.orchestrator_host` for an offline quota reset and two simulated jobs. For a real watchdog journal, run the following command with your first accepted tick in Unix seconds and a new destination directory.

```sh
python -m zeroth.monitor_trial pulse.sqlite trial-001 --start 1798187407 --pause PAUSE
```

The host binds just two local read operations to a separate store with a two-unit budget. The first computes observed coverage from the given baseline. Its completion triggers the health check without waiting for the next timer. The report folder retains the store and both results. The pause file blocks launch. An existing destination is never reused.

A true `coverage_day` only describes elapsed observation time. Review interruptions, active alerts and model usage separately before accepting a trial. Login freshness is independent of quota. The observer cannot renew credentials or decide to spend money.
