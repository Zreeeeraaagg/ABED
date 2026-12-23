# ABED · Day 4 · WebRTC delivery and sparse recovery

ABED is a campus file delivery prototype. It measures how browser caching and opt-in peer transfers affect HTTP traffic while verifying each file against its published SHA-256 digest.

## Implementation stages

| Branch | Scope |
| --- | --- |
| [day-01](https://github.com/Zreeeeraaagg/ABED/tree/day-01) | Build the versioned HTTP origin and baseline benchmarks |
| [day-02](https://github.com/Zreeeeraaagg/ABED/tree/day-02) | Add the verified browser cache and shared transfers |
| [day-03](https://github.com/Zreeeeraaagg/ABED/tree/day-03) | Detect demand bursts and coordinate peer sessions with Redis |
| [day-04](https://github.com/Zreeeeraaagg/ABED/tree/day-04) | Schedule WebRTC transfers and recover missing HTTP ranges |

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
& $py labstack.py 8034
~~~

## Demo

Double-click **run.cmd** and open http://127.0.0.1:8034. Leave the terminal open. Stop with Ctrl+C. The launcher starts an authenticated loopback Redis and a single Uvicorn worker. The tracker is ephemeral. The public catalog and per-process logs persist in .runtime. Both checkpoints use independent origins, catalogs and tracker namespaces.

1. Open the timetable, opt into sharing and wait for Connected. Load once to seed the file. Only a verified in-memory copy is advertised.
2. Use another browser profile or a private window with a separate cache. Opt in and choose **Diagnostic · force peer** to bypass the demand threshold. A cached file still wins. To see transfer traffic, start with an empty profile.
3. For the automatic demo, start a new run and click Load eight times in ten seconds on the seed. Cache hits count. Load the same file with Automatic in a fresh opted-in profile while assisted. Switch to the notice to see an independent mode. The dashboard refreshes every 2.5 seconds. A quiet timetable returns to normal after the rolling count stays at three or below for 15 seconds.
4. Uncheck sharing or release memory to withdraw. Export JSONL from the history. Compare issued bytes with the terminal event. Browser storage can survive a reload. An opt-out keeps ordinary HTTP and verified cache available.

## Reproduce

Run PowerShell in this directory. Use the environment created above.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pip check
& $py verify.py
& $py verify.py --extended
& $py tools/check_ui.py
& $py -m tools.report
~~~

The normal suite includes unit, real Redis, legacy, automatic, browser, workload and integration checks. Extended adds the 15 two-worker trials with real idle waits and isolated worker and Redis loss. It also runs the credit sweep and long-transfer checks. These runs regenerate evidence, so keep a copy of reports before reproducing. The UI check requires the launcher port to be free. The source and measurements are local. No hosted service or device trust changes are needed.

For an existing private Redis instance, set ABED_REDIS_URL, a random ABED_SECRET shared across workers and a unique ABED_NAMESPACE in the server environment, then use python -m uvicorn server:app --host 127.0.0.1 --port 8034 --ws-max-size 32768. Without Redis, direct Uvicorn runs provide only the HTTP and cache paths. The launcher and test harness always allocate their own loopback services. Do not expose the lab server to the internet. Use a trusted secure origin with matching Host and Origin for a LAN trial. The signaling token binds an opted-in session, not a university identity. No TURN service is configured.

## Code and evidence

- abed/demand.py and abed/lua/detect.lua use Redis TIME and a half-open rolling window (t−10s, t]. Member deduplication lasts 120 seconds. Eight loads activate assistance. A one-second tick advances cooldown during silence. The test-only clock is never accepted from a network request.
- abed/tracker.py runs separate command and subscriber connections. abed/signal.py binds HELLO to a single-use signed enrollment, checks same origin, identifies the sender from the socket and routes by lease and worker. The SDK gathers ICE into SDP. Discovery returns at most ten candidates, rate-limited per session. The 32-session cap is shared across workers.
- abed/lua/lease.lua expires holder and owner state at 15 seconds, limits a sender to four slots and rejects stale renewal. static/sdk/control.js sends five-second heartbeats and renews an eight-second lease every three seconds. Liveness on crash relies on expiry. A lost control message can cause HTTP fallback.
- reports/index.html summarizes the local measurements. reports/day03 contains transitions.csv, reservations.json and workers.jsonl. Day 1 and 2 regression runners save their own evidence in reports/day01 and reports/day02. The workload CSV is a future schedule. No production throughput claim follows from these measurements.

### Day 4 delivery

- Automatic uses cache, then up to two senders in assisted mode, then only missing origin bytes. Diagnostic forces a peer lookup on a miss. Legacy preserves the one-credit sequential regression. Forced origin controls bypass cache reads. Use `sdk.load("timetable",{manual:true,consent:true,credit:4})` after joining the manifest to exercise the scheduler directly. Credits 1, 4 and 8 are supported.
- static/peers.js opens an ordered reliable abed.v1 channel per attempt. static/sdk/channel.js sends a 14-byte network-order envelope, checks lengths, indices, sequence and negotiated message limit, and pauses at 128 KiB until 32 KiB. The receiver binds a channel to a lease and version. static/sdk/scheduler.js estimates finish time as RTT plus (queued bytes + next bytes) divided by measured bytes per second. It invalidates generations before reassigning interrupted work.
- Discovery uses 150 ms. Setup has a shared 750 ms budget for two channels plus at most one replacement. No progress for 500 ms retires that attempt. Default deadlines depend on pinned size, 15 seconds through 1 MiB and 60 seconds above it through 8 MiB. Peer work is capped at 10 or 45 seconds to preserve time for repair.
- static/sdk/recovery.js merges contiguous holes, checks status, ETag, encoding and exact Content-Range and verifies the final SHA-256. A full 200 response to a range must independently match the pinned file. Overlapping payload counts as discarded. Origin and peer counters are accepted bytes. Attempt rows identify setup, first byte, verified indices, received bytes and outcome. The UI exports up to 200 recent terminal records plus 200 attempt rows. Day 5 can consume reports/day04/attempts.jsonl.
- Run tests/browser_recovery.py for masks.csv, takeover.json, attempts.jsonl and recovery.png. Run tests/sweep.py for the 18-cell pilot. It starts new servers for 4096 and 8192 byte manifests. Keep one geometry per namespace. Run tests/transfer_limits.py for live renewal, slow takeover, 8 MiB transfers and cancellation. tests/handoff.py accepts chromium or firefox. Use separate browser installations for optional engines. A single timing per pilot cell cannot establish a production optimum.

## Engineering references

The project plan on pages 7–10 of ABED-Six-Day-Implementation-Plan.pdf supplies the acceptance thresholds. The demand script adapts the local master study attachment. The design uses [atomic Redis scripts](https://redis.io/docs/latest/develop/programmability/eval-intro/) and accounts for [Pub/Sub at-most-once delivery](https://redis.io/docs/latest/develop/pubsub/). The transport checks follow [data channel buffer notifications](https://developer.mozilla.org/en-US/docs/Web/API/RTCDataChannel/bufferedAmountLowThreshold) and [HTTP range requests](https://www.rfc-editor.org/rfc/rfc9110.html#section-14).
