import unittest
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from server import create_app


class DecisionTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.client = self.enterContext(TestClient(create_app(tmp)))
        self.query = dict(
            request_id="q1",
            rid="notice",
            version=self.client.get("/v1/catalog/notice").json()["version"],
            cache_state="unknown",
            consent=False,
        )

    def test_day2_normal_stub(self):
        for consent in [True, False]:
            r = self.client.post("/v1/loads", json={**self.query, "consent": consent})
            self.assertEqual(
                r.json(),
                {"mode": "normal", "mode_epoch": 0, "window_count": 0, "peers": []},
            )
        self.assertEqual(self.client.get("/api/metrics").json()["origin_bytes"], 0)

    def test_bad_control(self):
        for invalid in [
            dict(rid="private"),
            dict(request_id="x" * 500),
            dict(version="x"),
            dict(sdp="not accepted"),
            dict(consent="yes"),
        ]:
            r = self.client.post("/v1/loads", json={**self.query, **invalid})
            self.assertEqual(r.status_code, 422)
        self.assertEqual(
            self.client.post(
                "/v1/loads", json={**self.query, "version": "0" * 64}
            ).status_code,
            404,
        )
