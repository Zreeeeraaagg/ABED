# ABED Campus · final review guide

[Launch and installation](README.md) · [Measured dashboard](reports/campus/results.png) · [Presentation preview](reports/campus/presentation.png) · [Engineering log](PROGRESS.md)

## Start the two sites

~~~powershell
Set-Location -LiteralPath 'C:\Users\recov\Documents\ChatGPT\Project ABED\Campus'
.\run.cmd
~~~

The launcher starts a disposable Redis instance, two Uvicorn workers, the portal on [8036](http://127.0.0.1:8036/) and the local operator dashboard on [8037](http://127.0.0.1:8037/). Keep the command window open. Use Ctrl+C there when finished.

## Results from this laptop

The [endurance log](reports/campus-soak.jsonl) covers 686 trials in roughly 4 hours 50 minutes, including 229 comparisons, 115 stepped demonstrations and 342 automatic bursts. All 8,127 receiver downloads verified. The table summarizes only the 115 headless comparisons with threshold 8, 12 receivers and a shared 512 KiB/s origin limit. Time entries are medians of the per-run means, rounded to milliseconds.

| Metric | Direct HTTP | ABED |
| --- | ---: | ---: |
| Response | 3,313 ms | 663 ms |
| Verified delivery | 3,317 ms | 822 ms |
| Delivery on peer-served requests | N/A | 539 ms |
| Receiver payload from peers | 0 MiB | 2 MiB |
| All-in origin payload | 3 MiB | 1.5 MiB |

The 50% origin saving includes sender setup. Running visible windows adds rendering overhead. The separate [visible test](reports/campus-visible.jsonl) took 2,770 ms for ABED mean delivery, with the same origin saving. These are controlled measurements on one machine, not general network performance guarantees.

The long run began during development. The [additional 13 trials](reports/campus-final.jsonl) include worker accounting and observed detector states. A [persistent dashboard test](reports/campus-persistent.jsonl) kept one sender across 50 rounds and four signaling renewals. The [final validation log](reports/campus/extended.txt) covers nine passing groups and the full regression run, including 28 unit tests. A transient cleanup failure after Redis restart led to a pool-readiness fix and bounded owner-checked cleanup retries. Twenty additional restart cycles passed. See the [engineering log](PROGRESS.md) for the sequence.

## Rehearsal in three minutes

1. **Show a real file.** In the university portal leave Direct HTTP selected. Download the class timetable. Show the SHA-256 result and click Preview PDF or Save verified file. The other three files are synthetic transfer samples. No ABED delivery SDK is imported on a fresh direct-only visit.
2. **Show a cache hit.** Select ABED + SDK. Download Campus notice twice in this tab. The first retrieval populates the verified cache. The second can show Local cache, with no extra origin object GET. Selecting Direct HTTP stops sharing. Caches are local to each profile. A direct download bypasses the SDK even when a previous ABED copy exists.
3. **Set the stage.** Switch to the dashboard. Click Reset. Use threshold 8, 12 receivers and Headless. Press Present. Enlarge any graph with its expand icon. Close it with Close ×. Exit presentation with the top button or Escape. Either site has a theme switch.
4. **Demonstrate the exact boundary.** Click Start 8 requests. Wait for At threshold. Eight requests are open for the same notice and the Redis state is still normal. Click Add request 9. After 28 seconds the demonstration advances automatically if left alone. Watch Flash crowd detected, then the final three receivers. In one-click mode Trigger flash crowd performs the entire progression automatically.
5. **Explain delivery.** The service releases the transfers together. Redis tracks active loads and free peer capacity. AACE ranks eligible senders. When verified peer data arrives, the mitigation milestone lights up. Scroll to Browser participation. Read a receiver row, the candidates in rank order, and the check on the sender that supplied verified bytes. Scores are unitless and include the exploration policy. A high score does not guarantee a reservation. Each sender has four concurrent slots. Missing chunks go to the origin.
6. **Show recovery.** The detector remains assisted during the cooldown. With the default settings, at most three active requests must persist for 15 continuous seconds. If demand rises above three, the timer clears. The cooldown may begin while the last files are downloading. Wait for normal and Run complete. The event log and milestones retain the crossing, verified mitigation and recovery. Stop cancels the cohort. Reset clears the notice view for a fresh run.
7. **Compare the two arms.** Press Run comparison. It runs Direct HTTP first with the ABED SDK and Redis coordination bypassed, then the complete ABED path. Give it about 35–60 seconds on this laptop. Point to the purple direct curve and teal ABED curve, the threshold line, worker GET counts, verified split, mean response, delivery, p95, peer delivery, success rate and all-in origin bytes. Use Rate under Bandwidth usage to view approximate one-second payload rates. Explain variability using the actual table on screen.
8. **Show the browsers if useful.** Change Headless to Visible and run a burst. Switch back to the operator tab if a client takes focus. A receiver is one isolated browser context, not a separate physical computer. The two sender sessions are additional, so 12 receivers plus two senders plus one open portal tab can read as 15 connected browsers. The dashboard itself is excluded. The count falls as contexts exit. Closed rows remain available for review.

## What the measurements prove

- The detector counts overlapping application downloads per resource, from admission to the completion receipt or disconnect. Each admitted load gets one expiring Redis entry. Retries, individual chunks, browser tabs and seed warm-up do not increment that count. The direct arm is counted separately by the gateway. The chart shows both arms, and only the teal ABED series drives the Redis transition.
- The step control keeps actual portal admission requests pending. This makes the eighth and ninth requests observable on a fast loopback network. No code injects a detected state. The Redis script enters assisted mode strictly above the configured threshold. Its recovery limit is the smaller of three and half the threshold rounded down.
- Both arms fetch the same 256 KiB notice through a shared FIFO origin queue limited to 512 KiB/s during the demonstration. The limit is a controlled experimental condition. Ordinary user downloads are unshaped. The simulated clients run sequential arms, on the same computer, in separate browser contexts. The ABED receivers bypass cache and never advertise, keeping the set of source peers controlled. Two real sender downloads warm up the peer side before the ABED arm.
- Response measures time from admission release to the first observed payload response, accepted peer chunk or cache result. Delivery ends after verification and applicable SDK work. The comparison excludes the deliberate staging wait and sender setup time. Mean peer delivery covers complete verified requests with a peer contribution. p95 uses nearest rank. Bandwidth reports file payload only. Rates derive from changes in issued origin and verified peer/cache bytes, so verification can cause visible bursts. CPU, metadata, signaling and transport overhead are outside the byte ledger.
- Receiver offload is (peer bytes + cache bytes) / verified receiver bytes. All-in savings compare direct origin bytes with ABED receiver origin bytes plus sender setup. For example, if eight of twelve 256 KiB files arrive from peers, the offloaded payload is 66.7%. The origin still sends four receiver files and both seed copies, giving 50% all-in savings. The actual mix may change. Small trials can cost more than the baseline.
- AACE considers throughput, reliability, freshness, RTT, spare capacity, stability and trend. Fresh profiles begin without individual transfer history. A cold demo demonstrates selection, capacity and fallback, not convergence. The comparison measures the combined effect of Redis coordination and the SDK under this workload. It cannot attribute the improvement to either independently.

## Operator notes

- For ordinary downloads after a trial, click Reset to release the held results and monitor the portal again. The reset does not erase the browser cache. Change Monitoring to inspect another file. The generated demo always uses Campus notice.
- With no portal visitors and no running trial, the browser count should return to zero. Sender counts distinguish current WebRTC links and unique suppliers that contributed verified data.
- Keep other traffic low when capturing times. Use the same receiver count and threshold across repetitions. No fixed latency improvement is asserted.
- Visible mode needs Chromium or Edge. If a managed browser closes mid-run, choose Stop if needed, Reset and start again. If Redis is offline, controls are disabled until the tracker reconnects. Ordinary direct downloads can continue. A lost dashboard connection reconnects to the running trial.
- The firewall, local certificate, Wi-Fi client isolation and device browser permissions determine physical LAN reachability. See [Wi-Fi setup](README.md#optional-wi-fi-portal). The LAN test uses two browser origins with a private test certificate on one host. It does not certify a particular router or phone.
