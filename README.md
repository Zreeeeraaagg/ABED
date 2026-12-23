# ABED · Day 1 · Public origin and baseline

ABED is a campus file delivery prototype. It measures how browser caching and opt-in peer transfers affect HTTP traffic while verifying each file against its published SHA-256 digest.

## Implementation stages

| Branch | Scope |
| --- | --- |
| [day-01](https://github.com/Zreeeeraaagg/ABED/tree/day-01) | Build the versioned HTTP origin and baseline benchmarks |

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
& $py -m uvicorn server:app --host 127.0.0.1 --port 8031 --ws-max-size 32768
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
