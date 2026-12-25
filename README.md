# ABED Campus

[Review walkthrough](HANDOFF.md) · [Progress and assumptions](PROGRESS.md) · [Portal preview](reports/campus/portal.png) · [Dashboard results](reports/campus/results.png)

This checkpoint contains the two-site upgrade. The original six-day release remains in the sibling ABED and Day-06 folders of the development workspace. The [Day 6](DAY6.md) rolling-window experiment and its Docker Compose deployment are historical. Use the Campus launcher below for both websites. The older measurements do not describe Campus.

## Start on this Windows laptop

Double-click **run.cmd** in this folder, or run the following in PowerShell.

~~~powershell
Set-Location -LiteralPath 'C:\Users\recov\Documents\ChatGPT\Project ABED\Campus'
.\run.cmd
~~~

Keep that console open. The launcher starts an isolated loopback Redis process, two workers, the portal gateway, the dashboard and the two browser tabs. If tabs are blocked, use [the resource site](http://127.0.0.1:8036/) and [the dashboard](http://127.0.0.1:8037/). Stop with Ctrl+C in that console. Stop a previous ABED launch first if it already owns port 8036. A separate check, **.\run.cmd --check**, starts the stack, verifies the sites in automated Chromium and exits.

## Setup on Windows

The supplied launcher looks first in .venv and then in %LOCALAPPDATA%\ABED-Lab\release. No extra install is needed on the prepared project laptop. On a fresh machine provide Python 3.12 and a trusted Redis 8.2.10 server executable on PATH or set ABED_REDIS_EXE to its full path. The local fallback is %LOCALAPPDATA%\ABED-Lab\redis-8.2.10\redis-server.exe.

~~~powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --require-hashes --only-binary=:all: -r requirements-win.lock
& $py -m playwright install chromium
& $py -m pip check
.\run.cmd --check
.\run.cmd
~~~

Headless tests use Chromium's headless shell. For visible clients, the launcher selects installed Chromium or falls back to Microsoft Edge if only the shell is installed. On other systems use Python 3.12, the appropriate lock file, Redis and **python -m ops.campus --open**. Custom ports are supported, for example **python -m ops.campus --open --portal-port 8136 --dashboard-port 8137**.

## Optional Wi-Fi portal

Use a trusted private network with client isolation disabled. Choose the computer's private Wi-Fi IPv4 address. Stop the normal launch before this command. The dashboard and the managed simulation stay on the presenting laptop. No public network or public Redis listener is required.

~~~powershell
$py = if (Test-Path '.\.venv\Scripts\python.exe') { '.\.venv\Scripts\python.exe' } else { "$env:LOCALAPPDATA\ABED-Lab\release\Scripts\python.exe" }
$ip = (Get-NetIPAddress -InterfaceAlias 'Wi-Fi' -AddressFamily IPv4 | Where-Object AddressState -eq Preferred | Select-Object -First 1).IPAddress
& $py -B lan_demo.py $ip
~~~

If the adapter uses another name, assign its private address to $ip. The helper creates a 30-day demo server certificate under .local on first use. It prints the HTTPS portal URL and path to the public demo root. Use only on authorized test devices. A browser must trust the issuing certificate to use secure-context browser features. Prefer an existing trusted certificate when available. Never share the private key or copy .local into a submission. No firewall, device trust or Wi-Fi settings are changed by the project. If using the temporary CA, verify its provenance before trusting it and remove it from devices after testing. For a renewed certificate, archive the old .local address folder first and update trust.

For an already trusted server certificate set ABED_LAN_IP, ABED_CERT and ABED_KEY to the private IP, PEM certificate chain path and key path before running run.cmd. ABED_LAN_PORT defaults to 8443. The certificate needs a matching IP subject alternative name. Only the portal is exposed on this listener. The demo uses local ICE connectivity, with no external relay. A restrictive Wi-Fi network can prevent peer delivery. The SDK can recover from the origin. The browser cohort launched from the dashboard works on the laptop without any LAN configuration.

## Architecture

| File | Responsibility |
| --- | --- |
| ops/campus.py, labstack.py | Local service lifecycle, private credentials, TLS and port binding |
| ops/gateway.py | HTTP and signaling distribution across two workers, controlled demo origin queue and issued payload accounting |
| ops/studio.py, ops/measure.py | Same-origin portal sessions, admissions, verified delivery receipts, ledger and dashboard snapshots |
| ops/trial.py, ops/clients.py | Isolated Playwright clients, readiness, warm-up, synchronized downloads, cancellation and cleanup |
| abed/demand.py, abed/lua/concurrent.lua | Atomic active-request tracking, strict threshold, hysteresis and expiry |
| static/campus/portal.* | Northbridge University example portal, delivery mode, verification, save and PDF preview |
| static/campus/board.*, graphs.js | Local control website, metrics, charts, presentation and reconnect |
| static/sdk, static/peers.js, abed/signal.py | Verified cache, AACE ranking, WebRTC, reservations and HTTP repair |

The dashboard uses same-origin WebSockets to receive snapshots at approximately five per second. Its control endpoint accepts only a fixed local demo cohort and the notice resource. No user-supplied load target is accepted. The origin and zone checks are intended for a trusted classroom lab. Browser receipts are application telemetry, not independent or tamper-proof measurements. Never expose the stack to the public Internet.

## Reproduce validation

From Campus in PowerShell, with both default ports free, run the following for the combined release checks. The log is written to [reports/campus/extended.txt](reports/campus/extended.txt). Other than the launcher, the tests allocate temporary ports.

~~~powershell
$py = if (Test-Path '.\.venv\Scripts\python.exe') { '.\.venv\Scripts\python.exe' } else { "$env:LOCALAPPDATA\ABED-Lab\release\Scripts\python.exe" }
& $py -B -m ops.verify_campus --extended
~~~

For individual tests, visible windows or a timed matrix, use these commands.

~~~powershell
$py = if (Test-Path '.\.venv\Scripts\python.exe') { '.\.venv\Scripts\python.exe' } else { "$env:LOCALAPPDATA\ABED-Lab\release\Scripts\python.exe" }
$env:PYTHONUTF8='1'
.\run.cmd --check
& $py -B -m unittest discover -s tests -p test_campus.py -v
& $py -B -m ops.check_ui
& $py -B -m ops.check_lan
& $py -B -m ops.check_stop
& $py -B -m ops.check_restart --cycles 5
& $py -B -m ops.check_long
& $py -B -m ops.check --visible
& $py -B -m ops.check --matrix --seconds 180 --log reports/recheck.jsonl
& $py -B -m ops.evidence reports/recheck.jsonl
& $py -B verify.py --extended
~~~

The matrix repeats complete browser trials until the duration is reached. Each trial checks its normal boundary, first assisted count, peak, final recovery, sender attribution, actual gateway bytes and cleanup. A comparison also verifies the HTTP control. The original Day 6 tests retain their rolling detector. Campus services explicitly enable the concurrent detector.

The endurance settings used for this release were **ops.check --matrix --seconds 17400** and **ops.check_long --seconds 14600**. The second run keeps one sender and one dashboard open and introduces new receivers every five minutes. Both commands accept **--log** with a fresh output path. [Measured comparisons](reports/campus/summary.json) separate the extended, supplemental and visible-client trials.
