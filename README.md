# ABED · Day 2 · Browser SDK and verified cache

ABED is a campus file delivery prototype. It measures how browser caching and opt-in peer transfers affect HTTP traffic while verifying each file against its published SHA-256 digest.

## Implementation stages

| Branch | Scope |
| --- | --- |
| [day-01](https://github.com/Zreeeeraaagg/ABED/tree/day-01) | Build the versioned HTTP origin and baseline benchmarks |
| [day-02](https://github.com/Zreeeeraaagg/ABED/tree/day-02) | Add the verified browser cache and shared transfers |

Each branch is a complete checkpoint. Clone the repository and use **git switch day-01** to start at the baseline. Run **git switch main** to return to the latest implementation. The tests generate local evidence in reports/. Use a fresh virtual environment when switching stages.

## Setup on Windows

Use Python 3.12 and run these commands in PowerShell at the root of the checkout.

~~~powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --require-hashes --only-binary=:all: -r requirements-win.lock
& $py -m playwright install chromium --only-shell
& $py -m pip check
& $py verify.py
& $py -m uvicorn server:app --host 127.0.0.1 --port 8032 --ws-max-size 32768
~~~

No activation, Redis, container service or cloud account is needed. requirements.txt is runtime-only. requirements-test.txt lists direct test dependencies. The hash lock is for the Windows CPython 3.12 lab. Run a single worker. verify.py starts isolated loopback servers on temporary ports and refreshes reports. Copy reports elsewhere first if preserving a particular run. Browser times are local observations and will vary.

## Demonstrate the checkpoint

1. Start with Weekly timetable and choose Origin · single GET. Open the verified PDF. The server issues 22,238 asset bytes in one response. Choose Origin · 4 KiB chunks and repeat. The same file now takes six asset GETs. The forced controls bypass cache and peer **reads** and can store a verified result.
2. Choose Campus notice. The deterministic 256 KiB binary downloads as notice.bin. Compare one whole GET with 64 chunks. Open session history and export the latest 200 terminal events. The server records its own issuance even if a browser cancels.
3. Set Automatic, opt in on the seed and load. In a second clean browser profile or private context, select the same item and opt in before loading. Check Peer and the origin delta. Reload to check Local cache. Sharing is off initially and resets when resources change.
4. Inspect reports/day01 for the six fresh-context comparisons, actual manifests, request waterfall, origin and terminal events, screenshot and counter checks. Each run ID groups one page session, request ID identifies a logical load and transfer ID links physical requests. Count asset rows for origin traffic. Terminal rows describe accepted client payload. Manifest fetches and signaling are excluded. Delivery time ends before the browser paints the link.

## Publish or change a resource

Run these commands inside the checkpoint in another PowerShell window, using the same Python environment. The server reads the new pointer without restarting. Reload the page to discover newly added IDs.

~~~powershell
& .\.venv\Scripts\python.exe -m tools.publish sample1m --fixture
& .\.venv\Scripts\python.exe -m tools.publish sample8m --fixture
& .\.venv\Scripts\python.exe -m tools.publish notice --fixture
~~~

On first startup the server seeds assets/timetable.pdf and a deterministic notice generated with random.Random(501).randbytes(262144). To update a real public file, place your approved copy at assets/notice.bin or assets/timetable.pdf and run python -m tools.publish notice or python -m tools.publish timetable with the selected interpreter. The publisher rejects unlisted IDs, symlinks, invalid PDF headers and files larger than 8 MiB. A valid header does not establish that a file is safe. Only trusted administrators should publish approved public data. There is no upload endpoint.

The default data directories are .runtime/catalog and .runtime/logs. If ABED_RUNTIME points elsewhere, pass --store <runtime>/catalog to the publisher. Old versions remain readable by digest. Maintain a separate store per checkpoint and review disk growth before long use. No automatic deletion or content revocation is implied. Keep the store and asset directory private to the operator.

## Scope and sources

Local review prototype. The manual single-worker signaling path is opt-in and is not authenticated for public deployment. Do not forward the ports. For the planned physical test, use lan_demo.py with the actual private Wi-Fi address, a trusted HTTPS origin and only the public test certificate. Never distribute .local private keys. Physical devices and Linux deployment remain separate checks.

See the project’s six-day plan, pp. 3–6. Protocol references include [HTTP ranges and If-Range](https://www.rfc-editor.org/rfc/rfc9110.html#section-14), [atomic replacement](https://docs.python.org/3/library/os.html#os.replace), [Windows file sharing modes](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [Web Crypto digest](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/digest) and [Cache Storage](https://developer.mozilla.org/en-US/docs/Web/API/Cache/put).

## SDK usage

Import from the application origin in a browser module. Create one Delivery instance per SDK owner. The app already creates its own. Default consent is off.

~~~js
import {Delivery, manifestFor} from "/static/sdk/client.js";
const sdk = new Delivery(crypto.randomUUID(), event => console.log(event));
const controller = new AbortController();
const result = await sdk.load("notice", {
  signal: controller.signal,
  policy: "auto",
  consent: false,
  deadlineMs: 60000,
  progress: (verified, total) => console.log(verified, total)
});
console.log(result.blob.size, result.version, result.source, result.timing);
console.log(sdk.diagnostics());
~~~

- Call controller.abort() to cancel just this subscriber. All subscribers canceling aborts the shared request. A new click is independent. The group key includes the pinned version, resource ID, policy and participating peer session. Distinct requests keep their own event IDs. One successful subscriber owns the issued transfer's accepted-byte charge. Other successful subscribers have shared=true and receive the blob and per-transfer bytes without a second debit.
- Sharing must follow an explicit user action. Call await sdk.join(await manifestFor("timetable")) before sdk.load("timetable", {consent:true}). Call sdk.leave() to withdraw. The UI does this for the checkbox. Peer transfers require opt-in. Local control and measurement requests still go to the origin. Unchecking removes the live holder but preserves a verified local copy.
- The normal-mode observation stub at POST /v1/loads accepts a logical demand event without activating Day 3 features. Its result never gates the current manual demo. Automatic here means verified cache first, then a manually enabled peer, then HTTP. Without participation an automatic miss uses a single GET. With participation it keeps the original sequential prefix fallback. Multi-peer scheduling, Redis routing and adaptive ranking are future checkpoints.
- A fresh catalog request pins each load. Offline manifest availability is not assumed. Only complete, verified objects enter the cache. A zero-byte hit also counts as local. Controls whole and chunks bypass local reads. A bogus or truncated object fails closed. The UI never renders binary fixtures as a PDF.
- The SDK retains at most two immutable Blobs and 16 MiB of file payload. Cache Storage is a separate best-effort two-entry store for this origin. Storage errors and timeouts allow a memory-only result. Keep each lab on its own port. Simultaneous writes in other tabs can affect browser eviction. A stored entry is verified again when read. Release memory withdraws the active holder, clears the memory LRU and revokes the view link while retaining browser storage. Browser storage, network buffers, DOM references, temporary copies and native allocations are distinct from the retained SDK budget.
- See [AbortSignal](https://developer.mozilla.org/en-US/docs/Web/API/AbortSignal/throwIfAborted) and [object URL cleanup](https://developer.mozilla.org/en-US/docs/Web/API/URL/revokeObjectURL_static).

## Repeat extended checks

Open reports/index.html for the offline summary. The normal verify.py command includes tests/browser_cache.py, tests/browser_edges.py and the Day 1 regressions. Other browser engines and the two-hour soak are separate to keep the main loop quick. Run the following inside this checkpoint using the clean interpreter.

~~~powershell
& $py -m playwright install firefox webkit
& $py tests/browser_cache.py --engine firefox
& $py tests/browser_cache.py --engine webkit
& $py tests/soak.py --seconds 7200 --interval 30
& $py -m tools.report
~~~

The Windows WebKit build did not expose WebRTC. The test checks the no-peer UI and origin path instead. It uses short-lived persistent profile directories for cache assertions and records how a separate private profile behaves. The browser runs do not represent testing on a physical iPhone or iPad.

The soak keeps a seed and SDK tab alive while each cycle opens a fresh receiver, cancels one of eight subscribers, verifies a cache hit and reconciles origin charges. It uses Chromium’s debugging protocol for sampled heap and DOM diagnostics. Its JSONL file is flushed each cycle. Preserve completed reports before rerunning. The smoke run and sustained run are distinct.



Run & $py tests/compare_paths.py for the 300-load paired pilot followed by & $py -m tools.report. The pilot uses 30 blocks, two resources, two manual controls and a cold, memory and storage sequence. It writes pilot.jsonl and pilot-summary.json. It is separate from the 9,300 scheduled future arrivals in bench/day06-arrivals.csv. The latter are validated inputs only.
