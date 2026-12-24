# ABED · Day 5 · Adaptive peer selection

ABED is a campus file delivery prototype. It measures how browser caching and opt-in peer transfers affect HTTP traffic while verifying each file against its published SHA-256 digest.

## Run the checkpoint

On the prepared computer run **.\run.cmd**, open http://127.0.0.1:8035 and leave the terminal running. Stop with Ctrl+C. To compare rankings use a separate fresh browser context for each sender and another one for the receiver. Select the same file in all three. Allow sharing and load once on both senders, then choose the diagnostic peer mode on the receiver. Read the selection table after completion. Automatic mode requires high demand and uses one sender with one alternate. Diagnostic mode also allows two simultaneous peers.

The paired pilot is the repeatable way to observe learning across uncached transfers and a known speed reversal. See the reproduction commands below.

## Implementation stages

| Branch | Scope |
| --- | --- |
| [day-01](https://github.com/Zreeeeraaagg/ABED/tree/day-01) | Build the versioned HTTP origin and baseline benchmarks |
| [day-02](https://github.com/Zreeeeraaagg/ABED/tree/day-02) | Add the verified browser cache and shared transfers |
| [day-03](https://github.com/Zreeeeraaagg/ABED/tree/day-03) | Detect demand bursts and coordinate peer sessions with Redis |
| [day-04](https://github.com/Zreeeeraaagg/ABED/tree/day-04) | Schedule WebRTC transfers and recover missing HTTP ranges |
| [day-05](https://github.com/Zreeeeraaagg/ABED/tree/day-05) | Learn from verified peer transfers, compare selectors and freeze the stable policy |

Each branch is a complete checkpoint. Clone the repository and use **git switch day-01** to start at the baseline. Run **git switch main** to return to the latest implementation. The tests generate local evidence in reports/. Use a fresh virtual environment when switching stages.

## Setup on Windows

Use Python 3.12 and run these commands in PowerShell at the root of the checkout.

Provide a trusted redis-server executable compatible with Redis 8.2.10 on PATH or set ABED_REDIS_EXE to its full path. No server binaries, Redis passwords or deployment secrets are in the checkpoint.

~~~powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --require-hashes --only-binary=:all: -r requirements-win.lock
& $py -m playwright install chromium --only-shell
& $py -m pip check
& $py labstack.py 8035
~~~

## Ranking and controls

The SDK ranks up to 16 consented, fresh, version-matched candidates with capacity. The tracker checks availability again when reserving a slot. In table order, **B R F L C S T** denote goodput, reliability, freshness, ping latency, capacity, stability and trend. Each normalized value is clipped, shaped and weighted. Unknown utilities start at 0.5, reliability at 0.75. The score penalizes jointly low reliability and stability. The history retains eight successful rates and uses a 0.25 exponential update. It expires after two minutes without observations. Goodput excludes channel setup.

AACE v1 orders by score. Probe tries unseen senders in a two-peer pool, excludes known scores below 0.35, and weighs the score by the square root of relative last goodput. A drop below half the previous rate prompts an alternate trial. The selection inspector reports why a peer was tried and how the observation changed its score. Cancellations, conflicts and unused reservations are neutral. HTTP rescue cannot improve a peer's reliability.

## Reproduce

Use the Python variable from setup. From a prepared checkpoint without a local virtual environment, set $py to the executable used by run.cmd.

~~~powershell
& $py verify.py --extended
& $py tools/check_ui.py
& $py tests/test_score.py
& $py -u -m bench.selector
& $py -m bench.freeze
~~~

The 180 pilot cells take tens of minutes. Fresh Chromium processes isolate policies. Each cell has two seeds, four receivers and twelve waves. Completed blocks in reports/day05/blocks are resumable. Compare pilot.csv with the paired random control. The freeze selects the lowest stable mean among first, random, v1 and probe. Two ablations measure the effect of exploration and the stability/trend terms. An independent pilot belongs in a new working copy with the original frozen files archived. The freeze refuses to overwrite a different result.

## Code and evidence

- abed/demand.py and abed/lua/detect.lua use Redis TIME and a half-open rolling window (t−10s, t]. Member deduplication lasts 120 seconds. Eight loads activate assistance. A one-second tick advances cooldown during silence. The test-only clock is never accepted from a network request.
- abed/tracker.py runs separate command and subscriber connections. abed/signal.py binds HELLO to a single-use signed enrollment, checks same origin, identifies the sender from the socket and routes by lease and worker. The SDK gathers ICE into SDP. Discovery returns at most ten candidates, rate-limited per session. The 32-session cap is shared across workers.
- abed/lua/lease.lua expires holder and owner state at 15 seconds, limits a sender to four slots and rejects stale renewal. static/sdk/control.js sends five-second heartbeats and renews an eight-second lease every three seconds. Liveness on crash relies on expiry. A lost control message can cause HTTP fallback.
- reports/index.html summarizes the local measurements. reports/day03 contains transitions.csv, reservations.json and workers.jsonl. Day 1 and 2 regression runners save their own evidence in reports/day01 and reports/day02. The workload CSV is a future schedule. No production throughput claim follows from these measurements.

### Day 4 delivery

- Automatic uses cache, then up to two senders in assisted mode, then only missing origin bytes. Diagnostic forces a peer lookup on a miss. Legacy preserves the one-credit sequential regression. Forced origin controls bypass cache reads. Use `sdk.load("timetable",{manual:true,consent:true,credit:4})` after joining the manifest to exercise the scheduler directly. Credits 1, 4 and 8 are supported.
- static/peers.js opens an ordered reliable abed.v1 channel per attempt. static/sdk/channel.js sends a 14-byte network-order envelope, checks lengths, indices, sequence and negotiated message limit, and pauses at 128 KiB until 32 KiB. The receiver binds a channel to a lease and version. static/sdk/scheduler.js estimates finish time as RTT plus (queued bytes + next bytes) divided by measured bytes per second. It invalidates generations before reassigning interrupted work.
- Discovery uses 150 ms. Setup has a shared 750 ms budget for two channels plus at most one replacement. No progress for 500 ms retires that attempt. Default deadlines depend on pinned size, 15 seconds through 1 MiB and 60 seconds above it through 8 MiB. Peer work is capped at 10 or 45 seconds to preserve time for repair.
- static/sdk/recovery.js merges contiguous holes, checks status, ETag, encoding and exact Content-Range and verifies the final SHA-256. A full 200 response to a range must independently match the pinned file. Overlapping payload counts as discarded. Origin and peer counters are accepted bytes. Attempt rows identify setup, first byte, verified indices, received bytes and outcome. The UI exports up to 200 recent terminal records plus 200 attempt rows. See reports/day04/attempts.jsonl for transport details.
- Run tests/browser_recovery.py for masks.csv, takeover.json, attempts.jsonl and recovery.png. Run tests/sweep.py for the 18-cell pilot. It starts new servers for 4096 and 8192 byte manifests. Keep one geometry per namespace. Run tests/transfer_limits.py for live renewal, slow takeover, 8 MiB transfers and cancellation. tests/handoff.py accepts chromium or firefox. Use separate browser installations for optional engines. A single timing per pilot cell cannot establish a production optimum.

## Engineering references

The project plan on pages 7–14 of ABED-Six-Day-Implementation-Plan.pdf supplies the acceptance thresholds. The demand script adapts the local master study attachment. The design uses [atomic Redis scripts](https://redis.io/docs/latest/develop/programmability/eval-intro/) and accounts for [Pub/Sub at-most-once delivery](https://redis.io/docs/latest/develop/pubsub/). The transport checks follow [data channel buffer notifications](https://developer.mozilla.org/en-US/docs/Web/API/RTCDataChannel/bufferedAmountLowThreshold) and [HTTP range requests](https://www.rfc-editor.org/rfc/rfc9110.html#section-14).
