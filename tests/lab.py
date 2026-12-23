"""Start a private origin with a unique store and an OS-assigned loopback port."""

from contextlib import contextmanager
from pathlib import Path
import sys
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
    from labstack import Lab

    with Lab() as lab:
        base, _ = lab.worker()
        yield base, Path(lab.temp.name)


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
            "ready": True,
            "busy": 0,
            "log_errors": 0,
        }, status
        print("Legacy regression:", status)


if __name__ == "__main__":
    legacy()
