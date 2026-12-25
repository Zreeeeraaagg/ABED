# Campus release · engineering log

Started 24 December 2026, 19:59 UTC. Base commit e9b5687. Work in this separate directory.

1. Build request lifetime tracking and connect the SDK, portal and two-worker gateway.
2. Build the dedicated operator website, real browser management and matched HTTP versus ABED comparison.
3. Test boundary conditions, real payloads, concurrent clients, stop/restart, presentation layouts, theme changes and LAN configuration.
4. Run sustained browser tests and archive the handoff and results.

## Decisions

- The threshold is strictly exceeded. With the default 8, eight concurrent requests stay normal and the ninth activates assistance. Configure 1–11 so the 12-receiver demonstration can exceed any selectable value.
- Two temporary, opt-in senders are additional to the 12 receiving browsers. Each client is a real isolated browser context on the host. A simulated client is distinct from a separate physical device.
- Two matched arms only. The direct arm downloads over HTTP and verifies the digest with Web Crypto. The ABED arm uses the SDK and the Redis tracker. Both use the same resource, queue discipline and receiver count. Report seed costs separately.
- The launcher owns local services. LAN access requires a trusted certificate and explicit bind address. Keep operator commands on loopback.
- Retain the prior Day 6 benchmark in the original checkpoint. Its rolling window and results belong to that version.

## 24 December · UTC

- 20:05 · Implemented gateway admission, Redis Lua detector, isolated browser roles, comparison control and payload accounting.
- 20:11 · First matched comparison verified 24 downloads. Direct used 3 MiB. ABED used 1 MiB at receivers plus 512 KiB of sender preparation.
- 20:13 · Started long repeated trials across the default and custom thresholds. First run survived the chat interruption. Evidence accumulates in reports/campus-soak.jsonl.
- 20:19 · Passed portal, both themes, presentation, enlarged charts, manual crossing, cancellation, matched comparison and recovery. Separate visible browser run passed.
- 20:22 · Passed the launcher smoke test and cross-origin TLS portal test. The latter uses isolated loopback certificates without changing the operating system trust store.
- 20:25 · Added per-worker counters, trial sender isolation, persistent milestones, rate chart and tracker recovery checks. Three new accounting, concurrency and control protocol tests passed.
- 20:27 · Browser regression passed with full-page screenshots, chart switching and live dashboard reload during a burst.
- 20:29 · Cancellation passed at launch, sender preparation, boundary, transfer and cooldown. Verified 28-second timed continuation.
- 20:32 · All extended Day 6 checks passed, including the 395-second two-worker exercise and three 512-observation surge cycles.
- 20:33 · Started the long-lived sender and dashboard test across natural SDK session renewals. Peer alias updates now follow signaling session changes.
- 20:34 · An additional 13 trials with the worker counts and candidate checks passed. The longer matrix is at 50 completed trials.
- 21:34 · 192 matrix trials passed. Both recipients still verified a file from the persistent sender after an hour.
- 23:30 · 468 matrix trials complete with 5,538 verified receiver downloads.

## 25 December · UTC

- 00:29 · Began the combined final validation on the current source, including both sites and the complete Day 6 suite.
- 00:37 · Persistent sender and dashboard passed 50 cycles across four credential renewals, with 101 verified files including the initial seed. No system trust changes or real-device assumptions.
- 00:43 · A repeat of the historical worker-restart test timed out waiting for disconnected sessions to clear. Added owner-checked, bounded retries on transient cleanup failures and a test for the retries. Preserved the original test timeout.
- 00:45 · Targeted repetitions found an intermittent origin fallback immediately after reconnect. Retired stale idle Redis command connections and verified command readiness after subscription recovery.
- 00:54 · All 20 consecutive focused restart cycles passed after the change. These exercise worker loss, expiration of old holders, HTTP delivery during Redis loss, renewed peer delivery and final session cleanup.
- 00:55 · Repeated browser UI, HTTPS and WebRTC checks after the Redis pool change. All passed.
- 01:00 · Combined validation passed all nine groups, including 28 unit tests and all 19 extended regression stages.
- 01:03 · Endurance completed 686 trials, 8,127 verified receiver downloads and 115 matched comparisons at the default settings. The evidence summary keeps the long run, the separate 13-trial matrix and the visible-window test distinct.
