"""Live HTTP, offline publication and multi-process Windows pointer stress."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import subprocess
import sys
import unittest
import urllib.request

from tests.lab import ROOT, isolated, events
from abed.catalog import Catalog
from bench.fixtures import payload


def get(url, headers=None):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers=headers or {}), timeout=6
    ) as r:
        return r.read()


class LiveTest(unittest.TestCase):
    def test_switch_while_in_progress(self):
        with isolated() as (origin, tmp):
            path = origin + "/v1/catalog/notice"
            obj = origin + "/v1/objects/"
            before = json.loads(get(path))
            first = get(obj + before["version"], {"Range": "bytes=0-4095"})
            data = payload(262144)
            new = data[:-1] + bytes([data[-1] ^ 1])
            Catalog(tmp / "catalog", ROOT / "assets").publish("notice", new)
            after = json.loads(get(path))
            self.assertNotEqual(before["version"], after["version"])
            self.assertEqual(
                first + get(obj + before["version"], {"Range": "bytes=4096-"}), data
            )
            self.assertEqual(get(obj + after["version"]), new)

    def test_real_parallel_readers(self):
        with isolated() as (url, tmp):
            cat = Catalog(tmp / "catalog", ROOT / "assets")

            def publish():
                for n in range(120):
                    cat.publish("notice", bytes([n]) * 4097)

            def read():
                for _ in range(35):
                    m = json.loads(get(url + "/v1/catalog/notice"))
                    data = get(url + "/v1/objects/" + m["version"])
                    self.assertEqual(len(data), m["size"])
                    self.assertEqual(sha256(data).hexdigest(), m["version"])

            with ThreadPoolExecutor(6) as workers:
                futures = [workers.submit(read) for _ in range(5)] + [
                    workers.submit(publish)
                ]
                for future in futures:
                    future.result()
            self.assertEqual(len(events(tmp)), 175)

    def test_publish_cli_and_event_retries(self):
        with isolated() as (url, tmp):
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "tools.publish",
                    "sample1m",
                    "--fixture",
                    "--store",
                    str(tmp / "catalog"),
                ],
                cwd=ROOT,
            )
            v = json.loads(result)["version"]
            self.assertEqual(get(url + "/v1/objects/" + v), payload(1 << 20))
            event = dict(
                run_id="abc",
                request_id="test",
                transfer_id="test",
                rid="notice",
                version="unknown",
                policy="whole",
                source="None",
                outcome="failed",
                scheduled_ms=0.0,
                elapsed_ms=1.0,
                origin=0,
                peer=0,
                cache=0,
                discarded=0,
            )

            def post(n):
                req = urllib.request.Request(
                    url + "/v1/events",
                    data=json.dumps(event).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=5) as response:
                    self.assertEqual(response.status, 200)

            with ThreadPoolExecutor(6) as workers:
                list(workers.map(post, range(30)))
            self.assertEqual(sum(r["kind"] == "terminal" for r in events(tmp)), 1)
