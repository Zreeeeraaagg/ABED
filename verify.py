"""Reproduce this checkpoint's evidence in reports/ using disposable origins."""

from pathlib import Path
import os
import subprocess
import sys
import re
import time

root = Path(__file__).parent.resolve()
day2 = (root / "tests/browser_cache.py").exists()
out = root / "reports" / "day04"
out.mkdir(parents=True, exist_ok=True)
tasks = [
    ("tests", ["-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"]),
    ("legacy", ["tests/lab.py"]),
    ("comparison", ["tests/browser_origin.py"]),
    ("workload", ["-m", "bench.run"]),
]
if day2:
    tasks.append(("browser", ["tests/browser_cache.py"]))
    tasks.append(("edges", ["tests/browser_edges.py"]))
tasks.append(("automatic", ["tests/automatic.py"]))
tasks.append(("recovery", ["tests/browser_recovery.py"]))
tasks.append(("learning", ["tests/learning.py"]))
tasks.extend(
    [
        ("kit", ["bench/reference/test_scorecard.py"]),
        ("gateway", ["tests/gateway.py"]),
        ("live-demo", ["demo.py", "--headless"]),
        ("compare-demo", ["tests/compare_demo.py"]),
    ]
)
if "--extended" in sys.argv:
    tasks.append(("workers", ["tests/workers.py"]))
    tasks.extend(
        [("sweep", ["tests/sweep.py"]), ("limits", ["tests/transfer_limits.py"])]
    )
    tasks.append(("launcher", ["tests/launcher.py"]))
    tasks.append(("surge", ["tests/surge.py"]))
tasks.append(("report", ["-m", "tools.report"]))
for label, command in tasks:
    start = time.monotonic()
    print("Running", label, flush=True)
    proc = subprocess.run(
        [sys.executable, *command],
        cwd=root,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf8",
        timeout=600,
    )
    (out / (label + ".txt")).write_text(proc.stdout, encoding="utf-8")
    logged_error = re.search(
        r"(?m)^(?:Traceback \(most recent call last\)|Exception in callback|ERROR:|WARNING:|.*(?:Runtime|Resource|Deprecation)Warning:)",
        proc.stdout,
    )
    if proc.returncode or logged_error:
        print(proc.stdout)
        raise SystemExit(proc.returncode or 1)
    print(f"PASS {label} ({time.monotonic() - start:.1f}s)", flush=True)
