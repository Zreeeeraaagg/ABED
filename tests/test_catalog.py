from hashlib import sha256
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from abed.catalog import CHUNK, LIMIT
from bench.fixtures import payload, SIZES
from bench.run import loads
from server import create_app

SCHEDULE = Path(__file__).resolve().parents[1] / "bench/day06-arrivals.csv"
TIMETABLE = "b8b640506fddf6401292a7de40ade3b4090bbabaae33c1303c7be4b209dd2ec4"


class CatalogTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.app = create_app(self.tmp)
        self.cat = self.app.state.catalog
        self.client = self.enterContext(TestClient(self.app))

    def test_known_manifest_and_legacy(self):
        get = self.client.get
        self.assertEqual(
            {i["rid"] for i in get("/v1/catalog").json()}, {"timetable", "notice"}
        )
        m = get("/v1/catalog/timetable").json()
        self.assertEqual(m, get("/api/manifest").json())
        self.assertEqual(
            (m["version"], m["size"], len(m["chunks"])), (TIMETABLE, 22238, 6)
        )
        self.assertEqual(get("/v1/catalog/notice").json()["size"], 262144)
        with patch(
            "abed.catalog.sha256", side_effect=AssertionError("hot path rehashed")
        ):
            for _ in range(3):
                self.assertEqual(get("/api/manifest").json(), m)

    def test_fixture_boundaries_and_full_integrity(self):
        for size in SIZES:
            with self.subTest(size=size):
                data = payload(size)
                rid = {1 << 20: "sample1m", 8 << 20: "sample8m"}.get(size, "notice")
                v = self.cat.publish(rid, data).version
                self.assertEqual(v, sha256(data).hexdigest())
                m = self.client.get("/v1/catalog/" + rid).json()
                self.assertEqual(
                    m["chunks"],
                    [
                        sha256(data[i : i + CHUNK]).hexdigest()
                        for i in range(0, size, CHUNK)
                    ],
                )
                self.assertEqual(self.client.get("/v1/objects/" + v).content, data)
                if size:
                    i = (size - 1) // CHUNK
                    self.assertEqual(
                        self.client.get(f"/assets/{v}/{i}").content, data[i * CHUNK :]
                    )
                self.assertEqual(
                    self.client.get(f"/assets/{v}/{len(m['chunks'])}").status_code, 404
                )
                self.assertEqual(
                    self.client.get(
                        "/v1/objects/" + v, headers={"Range": f"bytes={size}-"}
                    ).status_code,
                    416,
                )

    def test_size_cap_before_read_and_hash(self):
        self.cat.assets = self.tmp
        path = self.tmp / "notice.bin"
        with path.open("wb") as f:
            f.truncate(LIMIT + 1)
        old = self.cat.manifest("notice")
        with patch(
            "abed.catalog.sha256", side_effect=AssertionError("oversize hashed")
        ):
            with self.assertRaises(ValueError):
                self.cat.publish_file("notice")
            with self.assertRaises(ValueError):
                self.cat.publish("notice", bytes(LIMIT + 1))
        self.assertEqual(old, self.cat.manifest("notice"))

    def test_restricted_paths(self):
        for url in [
            "/v1/catalog/secret",
            "/v1/catalog/%2E%2E%2Fserver.py",
            "/assets/timetable.pdf",
            "/v1/objects/unknown",
            "/v1/objects/" + "0" * 64,
            "/.local/server.key",
            "/static/../server.py",
            f"/assets/{TIMETABLE}/-1",
            "/v1/catalog/sample8m",
        ]:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for name in [
            "../x",
            "http://example.invalid",
            "sample1m.bin",
            "CON",
            "server.py",
        ]:
            with self.assertRaises(KeyError):
                self.cat.publish_file(name)
        with self.assertRaises(ValueError):
            self.cat.publish("timetable", b"not pdf")

    def test_comparison(self):
        c = self.client
        whole = c.get("/v1/objects/" + TIMETABLE)
        self.assertEqual((whole.status_code, len(whole.content)), (200, 22238))
        self.assertEqual(c.get("/api/metrics").json()["origin_requests"], 1)
        parts = [c.get(f"/assets/{TIMETABLE}/{i}").content for i in range(6)]
        self.assertEqual([len(b) for b in parts], [4096] * 5 + [1758])
        self.assertEqual(whole.content, b"".join(parts))
        m = c.get("/api/metrics").json()
        self.assertEqual((m["origin_requests"], m["origin_bytes"]), (7, 44476))

    def test_ranges(self):
        link = "/v1/objects/" + TIMETABLE
        full = self.client.get(link)
        tag = full.headers["etag"]
        for spec, start, end in [
            ("0-0", 0, 1),
            ("4096-8191", 4096, 8192),
            ("12288-", 12288, 22238),
            ("-10", 22228, 22238),
            ("22237-99999", 22237, 22238),
            ("-30000", 0, 22238),
        ]:
            res = self.client.get(
                link, headers={"Range": "bytes=" + spec, "If-Range": tag}
            )
            self.assertEqual(res.status_code, 206)
            self.assertEqual(res.content, full.content[start:end])
            self.assertEqual(
                res.headers["content-range"], f"bytes {start}-{end - 1}/22238"
            )
        for spec in ["22238-", "-0", "9" * 800 + "-"]:
            r = self.client.get(link, headers={"Range": "bytes=" + spec})
            self.assertEqual(r.status_code, 416)
            self.assertEqual(r.headers["content-range"], "bytes */22238")
        for h in [
            {"Range": "bytes=0-0", "If-Range": '"old"'},
            {"Range": "bytes=0-5,10-12"},
            {"Range": "bad"},
        ]:
            self.assertEqual(self.client.get(link, headers=h).content, full.content)

    def test_rollover(self):
        old = self.cat.manifest("notice")
        path = "/v1/objects/" + old["version"]
        first = self.client.get(path, headers={"Range": "bytes=0-4095"}).content
        data = payload(262144)
        new = self.cat.publish("notice", data[:-1] + bytes([data[-1] ^ 1]))
        self.assertNotEqual(new.version, old["version"])
        self.assertEqual(
            self.client.get("/v1/catalog/notice").json()["version"], new.version
        )
        self.assertEqual(
            first + self.client.get(path, headers={"Range": "bytes=4096-"}).content,
            data,
        )
        self.cat.seed()
        self.assertEqual(self.cat.manifest("notice")["version"], new.version)

    def test_interrupted_publication(self):
        before = self.cat.manifest("notice")
        with patch("abed.catalog.os.replace", side_effect=OSError("interruption")):
            with self.assertRaises(OSError):
                self.cat.publish("notice", b"changed")
        self.assertEqual(before, self.cat.manifest("notice"))

    def test_parallel_publication(self):
        def publish(n):
            self.cat.publish("notice", bytes([n]) * 4097)
            m = self.cat.manifest("notice")
            return (
                sha256(self.cat.object(m["version"]).read_bytes()).hexdigest()
                == m["version"]
            )

        with ThreadPoolExecutor(5) as pool:
            self.assertTrue(all(pool.map(publish, range(50))))

    def test_schedule(self):
        data = list(loads(SCHEDULE))
        self.assertEqual(len(set(r["request_id"] for r in data)), 9300)
        self.assertEqual(sum(r["primary"] == "1" for r in data), 7200)

    def test_bad_event(self):
        self.assertEqual(
            self.client.post("/v1/events", json={"extra": "x"}).status_code, 422
        )
        self.assertEqual(
            self.client.post("/v1/events", content=b"x" * 2049).status_code, 413
        )

    def test_origin_header_is_required(self):
        from starlette.websockets import WebSocketDisconnect

        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                "/signal", headers={"origin": "https://untrusted.invalid"}
            ):
                pass
