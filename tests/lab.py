"""Start a private origin with a unique store and an OS-assigned loopback port."""

from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def metrics(url):
    with urllib.request.urlopen(url + "/api/metrics", timeout=3) as response:
        return json.load(response)


@contextmanager
def isolated():
    with tempfile.TemporaryDirectory(prefix="abed-test-") as tmp:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "server:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
                "--ws-max-size",
                "32768",
            ],
            env=dict(os.environ, ABED_RUNTIME=tmp, PYTHONUTF8="1"),
            cwd=ROOT,
        )
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Test origin failed to start")
                try:
                    metrics(base)
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("No origin")
            yield base, Path(tmp)
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def events(tmp):
    return [
        json.loads(line)
        for path in (tmp / "logs").glob("*.jsonl")
        for line in path.read_text(encoding="utf8").splitlines()
        if line.endswith("}")
    ]


def legacy():
    from browser_demo import run

    with isolated() as (url, tmp):
        run(url)
        for _ in range(50):
            status = metrics(url)
            if not status["holders"] and not status["sessions"]:
                break
            time.sleep(0.1)
        assert status == {
            "holders": 0,
            "sessions": 0,
            "origin_bytes": 58522,
            "origin_requests": 16,
            "log_errors": 0,
        }, status
        print("Legacy regression:", status)


if __name__ == "__main__":
    legacy()
