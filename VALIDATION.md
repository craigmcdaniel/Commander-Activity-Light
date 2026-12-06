# Validation record

Original host tests, December 6, 2026. Summarized to exclude private paths, host identifiers, session details and raw tool logs.

| Test | Outcome |
| --- | --- |
| SDK connection and enumeration | Commander CORE: 69 LEDs, 1 channel |
| Native callback lifetime | Retaining callback across disconnect prevented observed native crash |
| Initial color test | SDK success; no visible response with LED brightness disabled |
| Retest after brightness adjustment | Visible amber and return to normal profile confirmed |
| Green breathing watcher | Visible activity and return to idle confirmed |
| Slow 12-second command | Active throughout, then release after tail |
| Existing persistent shell | Initial false positive; excluded pre-existing children |
| Scheduled task | Registered, running, active/idle transitions observed |
| Forced lighting worker termination | Replacement ready after approximately 4.5 seconds |
| Short resource sample | Combined working set 18.34 MiB; 0.138% host CPU |
| Rapid successive tool calls | Seven calls completed; user confirmed visible activity/idle response |

The call log recorded invocation before workload execution. Tool history recorded the initial call returning a running process before the workload actually completed. A call-history-only watcher therefore cannot track the full execution duration.

Not verified: physical LED restoration during forced exit, induced watchdog timeout, reboot/logon, or different hardware/configurations. The public installer is adapted to the checkout path and is not run against the already-working original task.
