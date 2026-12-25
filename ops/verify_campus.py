"""Run both release suites sequentially. All logs remain local."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import time
from labstack import ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Include Day 6 regressions and load tests",
    )
    args = parser.parse_args()
    out = ROOT / "reports" / "campus"
    out.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "ABED_LAN_IP": "",
    }
    python = [sys.executable, "-B"]
    stages = [
        ("Dependencies", python + ["-m", "pip", "check"]),
        (
            "Launcher",
            ["cmd.exe", "/d", "/c", "run.cmd", "--check"]
            if os.name == "nt"
            else python + ["-m", "ops.campus", "--check"],
        ),
        (
            "Detector and admissions",
            python
            + [
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-p",
                "test_campus.py",
                "-v",
            ],
        ),
        ("Two websites", python + ["-m", "ops.check_ui"]),
        ("TLS and WebRTC", python + ["-m", "ops.check_lan"]),
        ("Cancellation", python + ["-m", "ops.check_stop"]),
        ("Live browser clients", python + ["-m", "ops.check_long"]),
        ("Matched trial", python + ["-m", "ops.check"]),
    ]
    if args.extended:
        stages.append(("Regression", python + ["verify.py", "--extended"]))
    path = Path(out) / ("extended.txt" if args.extended else "checks.txt")
    with path.open("w", encoding="utf8") as f:

        def report(msg):
            print(msg, flush=True)
            print(msg, file=f, flush=True)

        report(f"Started {datetime.now(timezone.utc).isoformat()}")
        for name, cmd in stages:
            start = time.monotonic()
            report(f"Running {name}")
            result = subprocess.run(
                cmd,
                env=env,
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf8",
                errors="replace",
                timeout=2400 if name == "Regression" else 360,
            )
            report(result.stdout.strip())
            if result.returncode or any(
                marker in result.stdout
                for marker in (
                    "Traceback (most recent call last)",
                    "Exception in callback",
                    "RuntimeWarning:",
                    "ResourceWarning:",
                    "DeprecationWarning:",
                    "ERROR:",
                    "WARNING:",
                )
            ):
                raise SystemExit(result.returncode or 1)
            report(f"PASS {name} ({time.monotonic() - start:.1f}s)")
        report(
            f"All {len(stages)} checks passed at {datetime.now(timezone.utc).isoformat()}"
        )


if __name__ == "__main__":
    main()
