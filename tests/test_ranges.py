"""Independent reference using byte runs over a known six-part asset."""

import unittest
import hashlib
import re
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from server import create_app


def expected(mask):
    return [
        (m.start() * 4096, min(m.end() * 4096, 22238) - 1)
        for m in re.finditer("0+", format(mask, "06b")[::-1])
    ]


class Ranges(unittest.TestCase):
    def test_masks(self):
        with TemporaryDirectory() as root, TestClient(create_app(root)) as client:
            v = client.get("/api/manifest").json()["version"]
            url = "/v1/objects/" + v
            full = client.get(url).content
            for mask in range(64):
                data = bytearray(full)
                for lo, hi in expected(mask):
                    data[lo : hi + 1] = bytes(hi - lo + 1)
                    res = client.get(
                        url, headers={"Range": f"bytes={lo}-{hi}", "If-Range": f'"{v}"'}
                    )
                    self.assertEqual(res.status_code, 206)
                    self.assertEqual(
                        res.headers["Content-Range"], f"bytes {lo}-{hi}/22238"
                    )
                    self.assertEqual(len(res.content), hi - lo + 1)
                    data[lo : hi + 1] = res.content
                self.assertEqual(hashlib.sha256(data).hexdigest(), v)
