"""Private loopback Redis and one or more independent Uvicorn workers."""

import os
import sys
import subprocess
import secrets
import time
import socket
import tempfile
import json
import shutil
from pathlib import Path
from urllib.request import urlopen
import redis

ROOT = Path(__file__).resolve().parent


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(fn, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = fn()
            if value:
                return value
        except (OSError, redis.RedisError):
            pass
        time.sleep(0.05)
    raise TimeoutError("Service did not become ready")


def get(base, path="/api/metrics"):
    with urlopen(base + path, timeout=2) as r:
        return json.load(r)


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        proc.wait(6)


class Lab:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="abed34-")
        self.children = []
        self.port = port()
        self.password = secrets.token_hex(24)
        self.url = f"redis://:{self.password}@127.0.0.1:{self.port}/0"
        self.env = {
            **os.environ,
            "ABED_REDIS_URL": self.url,
            "ABED_SECRET": secrets.token_hex(32),
            "ABED_NAMESPACE": secrets.token_hex(8),
            "ABED_RUNTIME": self.temp.name,
        }

    def __enter__(self):
        try:
            self.redis()
        except BaseException:
            self.__exit__()
            raise
        return self

    def redis(self):
        exe = (
            os.getenv("ABED_REDIS_EXE")
            or shutil.which("redis-server")
            or str(
                Path(os.getenv("LOCALAPPDATA", Path.home()))
                / "ABED-Lab/redis-8.2.10/redis-server.exe"
            )
        )
        self.server = subprocess.Popen(
            [exe, "-"],
            cwd=self.temp.name,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
        )
        self.children.append(self.server)
        self.server.stdin.write(
            f'bind 127.0.0.1\nport {self.port}\nrequirepass {self.password}\nsave ""\nappendonly no\n'.encode()
        )
        self.server.stdin.close()
        wait(redis.Redis.from_url(self.url, socket_connect_timeout=0.2).ping)

    def worker(self, p=None, persistent=False):
        p = p or port()
        url = f"http://127.0.0.1:{p}"
        env = self.env.copy()
        if persistent:
            env["ABED_RUNTIME"] = str(ROOT / ".runtime")
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "server:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(p),
                "--loop",
                "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
                "--ws-max-size",
                "32768",
                "--log-level",
                "warning",
            ],
            env=env,
            cwd=ROOT,
        )
        self.children.append(proc)
        wait(lambda: get(url)["ready"])
        assert proc.poll() is None
        return url, proc

    def __exit__(self, *args):
        for child in reversed(self.children):
            stop(child)
        self.temp.cleanup()


if __name__ == "__main__":
    with Lab() as lab:
        url, proc = lab.worker(int(sys.argv[1]), True)
        print("Open", url, "and press Ctrl+C here to stop.", flush=True)
        try:
            proc.wait()
        except KeyboardInterrupt:
            pass
