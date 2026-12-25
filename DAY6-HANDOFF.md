# ABED · Release handoff

> Historical handoff for the original rolling-window version. See [Campus](HANDOFF.md) for the concurrent-request release.

[Evaluation and figures](docs/evaluation/README.md) · [Setup](README.md#setup-on-windows) · [Deployment](ops/README.md)

## 1 · Start here

Follow the Windows setup in the README first. From the repository root, start the gateway, two application workers and a private Redis instance.

~~~powershell
.\run.cmd
~~~

Leave the console running and open the [flash crowd monitor](http://127.0.0.1:8036/static/demo.html) in Edge or Chrome. Stop the launcher with Ctrl+C.

For an automated rehearsal, use this command from the repository root. It starts a temporary HTTPS cluster with a browser-specific certificate pin, writes a recording and updates screenshots and the trace under reports/day06/. This does not change OS trust settings.

~~~powershell
.\.venv\Scripts\python.exe demo.py --headless --record
~~~

## 2 · Give the live demonstration

1. Keep the flash monitor in the foreground. Close other tabs generating notice traffic. The button waits for a quiet start. Select **Run live demo** once. This temporarily enables a verified seed and four receivers in this browser.
2. A real 256 KiB notice arrives from HTTP. The second request hits local memory and adds no asset GET. The activity chart shows the last minute of samples. Its vertical axis is distinct requests in the preceding ten seconds.
3. The generator schedules 24 cold requests at 250 ms intervals. The server counts unique loads including the two warm-up calls. At **8 in 10 seconds**, the mode epoch increases and **Flash detected** records the observed count. The **Mitigation active** badge requires verified peer bytes. Watch the peer bar rise while the quiet timetable stays normal.
4. The seed withdraws after the surge. Watch the sender count drop and **Flash · HTTP fallback** appear. The next file must pass hash verification from the origin. The detector stays assisted until demand is at most three for 15 continuous seconds. A timer shows the remaining hold. Nothing needs to be reset.
5. Show **Normal**, 27 verified loads and zero senders. Both recorded runs detected at 3.77 s, showed mitigation at 4.03 s, switched to fallback at about 10 s and finished around 34 s. Each delivered 19 peer copies, 7 origin copies and 1 cache hit. Times and source counts can vary. Select **Run again** to repeat. **Stop** cancels and withdraws the temporary sessions.
6. Open [Compare senders](http://127.0.0.1:8036/static/compare.html). Run AACE with probing. The two temporary senders trade 1 ms and 8 ms read delays after wave six. The chart shows the actual selected peer for all 12 transfers. The table identifies the winning score, alternatives, normalized features, outcome and update. Repeat with Random or First available. The demonstration deliberately controls the per-chunk read delay. The paired research pilot separately delayed each outgoing binary message.
7. In the [resource lab](http://127.0.0.1:8036/), load the timetable twice to show HTTP then cache. Enable sharing and load the same resource in a fresh browser profile with sharing on and **Diagnostic · force peer**. Check the source and selection inspector. Disable sharing to withdraw. Use **Export JSONL** to inspect local history. The chunked origin and legacy one-credit modes remain available as controls.
8. **Rollback** by disabling sharing and selecting **Origin · single GET**. Load again and show the new HTTP GET. Resource verification remains enabled. For a clean restart, stop the launcher, restart it and use a fresh browser profile. Browser cache may survive a server restart.

If a new run is blocked, stop other notice loads and wait for the rolling window and cooldown. “Tracker offline” disables the generator while the resource lab can still use HTTP. A browser without WebRTC can demonstrate cache and HTTP only. The demo fails visibly if real verified peer delivery never occurs.

## 3 · What changed and how it was tested

- **Day 5.** The SDK measures setup, RTT and active verified goodput. It filters ineligible candidates, ranks up to 16, keeps a bounded two-minute history, reserves slots and reacts to rejection. Reliability updates once per attempt. Cancellations and conflicts are neutral. HTTP rescue does not repair the failed sender's score. The inspector and signed deduplicated telemetry connect the ranking to actual delivery. The pilot concurrently exercised four receivers in each of 180 policy cells. All 8,640 transfers verified. The four-policy rule selected probe for stable links. The two ablations were diagnostic only. Random had lower mean latency under reversal and unpredictable delay.
- **Day 6.** The gateway serves the integrated application and relays WebSockets between isolated workers. The live monitor reads the same detector that controls delivery. The launcher, fault injection, stress and evaluation harnesses use disposable services. A fixed schedule, seed policy, build hashes, and separate browser, gateway and server records support the comparison.
- **Fixes verified.** Catalog access now serializes replacement and open on Windows. Fresh pilot browser processes isolate connections. The gateway retries failed connects on a surviving worker without replaying uncertain POSTs. Redis shutdown during a timed write, stale holder expiry, temporary tracker loss, reconnect and rollback are tested. The Windows gateway uses a selector loop and retires idle upstream sockets before the workers. The live status consumes the decision response immediately and rejects older polls. A logged exception fails regression even if a process exits successfully.
- **Functional tests.** Day 5 passed 22 unit tests and ten groups. Day 6 passed 24 unit tests and all 19 extended groups, including five scoring-kit controls, browser cache races, damaged chunks, sparse repair, saturation, two senders, cancellation, multi-worker failures, demo cancellation, three stress cycles and rollback. Chromium and Firefox passed idle handoff. WebKit passed HTTP/cache without WebRTC. The 18-setting sweep, 15 idle intervals and 320/390/1280 px application checks are recorded under reports. The review page also passed a playback and link check.
- **Stress.** Each of three cycles submitted 512 observations with 128 unique IDs. The first cycle also counted the two seed loads. All 24 simultaneous-wave downloads used verified peer bytes. Recovery took 25.64–26.30 s from the start of the waves. Run the extended suite to generate the stress timeline in reports/day06/stress.json.

## 4 · Results and limitations

The primary comparison ran 30 pairs with 155 arrivals per arm, two seed contexts, four receivers and a serialized 1 MiB/s origin. Automated trials pin the lab certificate only for the child browser. Synthetic calls force cache misses, keep receivers from becoming seeds and bypass merging. Normal operation retains cache and coalescing.

| Measure | Whole HTTP | Assisted |
|---|---:|---:|
| Verified by deadline | 4,649 / 4,650 | 4,650 / 4,650 |
| Verified burst loads | 3,600 / 3,600 | 3,600 / 3,600 |
| Burst payload before seed charge | 900 MiB | 22.5 MiB |
| Burst origin GETs before seed charge | 3,600 | 90 |
| Overall scheduled-to-frame p95 among successes | 993.4 ms | 326.5 ms |
| Overall invocation-to-frame p95 among successes | 981.4 ms | 309.5 ms |
| Overall decision p95 among observed controls | 8.1 ms | 6.9 ms |

Charging both warm-up fetches in every assisted arm reduces the burst savings from **97.50% to 95.83%**. The hot median paired p95 ratio was 0.381 with a one-sided 95% upper bound of 0.416, below 1.10. These are paired estimates, distinct from pooled percentiles. See [scorecard](docs/evaluation/scorecard.json) and [cross-check](docs/evaluation/crosscheck.json).

**Retained deadline misses.** Whole HTTP had one timeout outside the burst, with all 262,144 issued bytes still charged. The separate reversal challenge had 17 assisted deadline misses after an observed 13.35 s gap. Dispatch lag reached 13.39 s before the scheduled reversal. The precise cause is unproven. All three [HTTP](docs/evaluation/whole-replays.json) and three [reversal](docs/evaluation/reversal-replays.json) replays verified 155/155 each, including all affected arrivals. None of the six timing monitors observed a pause above 250 ms. No original result was replaced. The extra reversal effect remains inconclusive. The other five extra profiles and smoke verified every request. With unthrottled HTTP the single-pair p95 favored HTTP, 74.4 ms versus 257.9 ms. Cold start produced no peer savings.

**Deployment boundary.** The measured results apply to this Windows host. No Docker engine, physical mobile Safari, campus Wi-Fi pair or independent human sign-off was available. The Linux amd64 lock resolved in dry-run mode and the Compose configuration validated. Container startup remains untested. Keep the gateway on loopback for this demo. For an approved LAN trial use [deployment instructions](ops/README.md) with a trusted hostname, private Redis and no exposed worker ports.

## 5 · Reproduce the checks

Run from the repository root after setup. The extended suite starts disposable local services. The final command runs the sustained test for at least 4 hours and 15 minutes.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py verify.py --extended
& $py tools/check_ui.py
& $py tests/endurance.py --seconds 15300
~~~

See [benchmark instructions](README.md#reproduce) for the full scheduled trial. Each measured arm has its own browser and tracker state. Keep challenge profiles and diagnostic replays separate from the primary results.

## Sustained test · Pass

The HTTPS stress run lasted 4.26 hours. Its 295 complete burst cycles included 7,965 verified load results. A separate timetable request followed each cycle. The long-lived holder renewed 4 times and supplied 295 of 295 timetable checks through WebRTC. All 8,261 terminal records, including the seed, had unique request IDs and successful outcomes. Origin, gateway and browser byte totals agreed across 2,066 asset GETs. Final state had zero active sessions, zero busy slots and no browser exceptions. After forced collection, event listeners ranged from 16 to 16 and heap usage from 2.30 to 2.77 MiB. These measurements bound this test run only.

[Endurance summary](docs/evaluation/endurance.json)
