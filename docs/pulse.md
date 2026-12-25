# Minute watchdog

Use the operating system to call `zeroth.pulse.tick(path, now, observe)` once a minute in an unprivileged session. Give the observation a hard timeout shorter than one interval. The callback returns short diagnostic codes from a trusted adapter. Keep raw messages, personal data, commands and credentials out of these codes. The watchdog uses SQLite and the standard library. It does not contact a model or start a worker.

Each invocation commits a start before sampling. An overlap within the 90 second tolerance skips the callback. After a longer gap the next invocation marks an unfinished observation interrupted and starts a fresh read. A late result cannot overwrite the newer tick. Only observations are safe to repeat. Keep dispatch receipts separate.

Read `summary(path, int(time.time()))` from a separate process. Check the age against the current clock even if a cached report looks healthy. Treat failure, interruption, a stale sample and missing data as unknown coverage. A change flag means a new signal set or a gap. The first observation establishes the baseline. Matching adjacent samples provide estimates grouped by signal set. Those estimates cannot prove that a worker was idle throughout an interval.

For a 24-hour trial, require at least 86,400 continuous observed seconds, independently test recovery, and inspect the adapter and OS action for any path to model calls. A simulated day only tests arithmetic. A sleeping machine cannot monitor itself. Configure missed runs to resume at login or wake, and use a separate trusted observer if outage warnings are needed while the host is offline.

Stop the schedule before archiving the private database. Removing the task leaves the journal intact.
