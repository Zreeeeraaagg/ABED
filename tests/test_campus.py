"""Concurrent detector and operator protocol invariants with a real private Redis."""

import asyncio
import math
import unittest
from unittest.mock import patch
from aiohttp import ClientSession, WSServerHandshakeError
from redis.asyncio import Redis
from labstack import Lab, port, stop
from ops.campus import services
from ops.measure import Sample
from ops.studio import finite
from abed.demand import concurrent
from abed.tracker import Tracker
from unittest.mock import AsyncMock


class Accounting(unittest.TestCase):
    def test_disconnect_cleanup_retries_transient_pool_failure(self):
        async def run():
            tracker = Tracker()
            tracker.call = AsyncMock(
                side_effect=[ConnectionResetError(), TimeoutError(), 1]
            )
            self.assertEqual(await tracker.leave("visitor", "worker:epoch"), 1)
            self.assertEqual(tracker.call.await_count, 3)
            for call in tracker.call.await_args_list:
                self.assertEqual(call.args, ("leave", "visitor", "worker:epoch"))

        asyncio.run(run())

    def test_latency_and_bytes(self):
        s = Sample()
        s.charge(262144, 0, True)
        s.charge(262144, 0.15, False, 1)
        for ms in range(1, 21):
            s.complete(
                dict(duration=ms, response=ms * 0.5, peer=100, origin=0, cache=0),
                {"one": 100},
            )
        v = s.summary()
        self.assertEqual(
            [
                v[k]
                for k in (
                    "delivery",
                    "p95",
                    "queue",
                    "contributors",
                    "peer",
                    "seedBytes",
                    "gets",
                    "workers",
                )
            ],
            [10.5, 19, 150, 1, 2000, 262144, 1, [0, 1]],
        )
        for x in [math.nan, math.inf, False, -1, 120001, "1", None]:
            self.assertFalse(finite(x))
        self.assertTrue(finite(0))

    def test_strict_boundary_and_concurrent_release(self):
        async def run(lab):
            async with Redis.from_url(lab.url, decode_responses=True) as db:

                def demand(action="status", name=""):
                    return concurrent(db, "t:", "notice", action, name)

                rows = await asyncio.gather(*(demand("open", str(i)) for i in range(8)))
                self.assertEqual(sorted(r["active"] for r in rows), list(range(1, 9)))
                self.assertEqual({r["mode"] for r in rows}, {"normal"})
                self.assertEqual((await demand("open", "7"))["active"], 8)
                self.assertEqual((await demand("open", "8"))["mode"], "assisted")
                self.assertEqual((await demand("reset"))["mode"], "assisted")
                self.assertEqual((await concurrent(db, "t:", "timetable"))["active"], 0)
                await asyncio.gather(*(demand("close", str(i)) for i in range(6)))
                self.assertGreater((await demand())["cooldown_ms"], 0)
                self.assertIsNone((await demand("open", "again"))["cooldown_ms"])
                await demand("close", "again")
                await db.hset(
                    "t:inflight:notice:state",
                    "below",
                    (await demand())["server_ms"] - 15001,
                )
                state = await demand()
                self.assertEqual(
                    (state["active"], state["mode"], state["mode_epoch"]),
                    (3, "normal", 2),
                )
                await asyncio.gather(*(demand("close", str(i)) for i in range(9)))
                self.assertEqual((await demand())["active"], 0)
                await concurrent(db, "t:", "notice", "open", "expires", ttl=5)
                await asyncio.sleep(0.03)
                self.assertEqual((await demand())["active"], 0)

        with Lab() as lab:
            asyncio.run(run(lab))

    def test_portal_and_operator(self):
        with Lab() as lab, patch.dict("os.environ", {"ABED_LAN_IP": ""}):
            asyncio.run(self.protocol(lab), loop_factory=asyncio.SelectorEventLoop)

    async def protocol(self, lab):
        async with services(lab, port(), port()) as s, ClientSession() as session:

            async def command(payload, status=409, origin=None):
                async with session.post(
                    s.desk + "/control/run",
                    json=payload,
                    headers={"Origin": origin or s.desk},
                ) as resp:
                    self.assertEqual(resp.status, status, await resp.text())

            async def post(name, body, expected):
                async with session.post(
                    s.origin + "/campus/" + name,
                    json=body,
                    headers={"Origin": s.origin},
                ) as resp:
                    self.assertEqual(resp.status, expected, await resp.text())
                    if expected == 200:
                        return await resp.json()

            await command({"action": "compare"}, 403, s.origin)
            with self.assertRaises(WSServerHandshakeError):
                await session.ws_connect(s.desk + "/control/live", origin=s.origin)
            for data in [
                {"action": "burst", "threshold": 0},
                {"action": "burst", "threshold": True},
                {"action": "burst", "count": 13},
                {"action": "burst", "count": 8},
                {"action": "focus", "rid": []},
                {"action": "next"},
                [],
                {},
            ]:
                await command(data)
            await command({"action": "threshold", "threshold": 7}, 200)
            ws = await session.ws_connect(s.origin + "/campus/session", origin=s.origin)
            auth = (await ws.receive_json())["secret"]
            body = dict(secret=auth, sdk=True, rid="notice")
            await post("begin", dict(body, secret="missing"), 403)
            job = await post("begin", body, 200)
            await post("begin", body, 409)
            await command({"action": "compare"})
            await post("finish", dict(secret=auth, id="incorrect", result=None), 409)
            await post(
                "finish", dict(secret=auth, id=job["id"], result={"duration": -1}), 400
            )
            self.assertEqual(s.live["notice"]["sdk"].failures, 1)
            await post("begin", body, 200)
            await ws.close()
            async with asyncio.timeout(3):
                while s.jobs or (await s.track("notice"))["active"]:
                    await asyncio.sleep(0.02)
            stop(lab.server)
            async with asyncio.timeout(5):
                while s.online:
                    await asyncio.sleep(0.1)
            await command({"action": "burst"})
            w = await session.ws_connect(s.origin + "/campus/session", origin=s.origin)
            auth = (await w.receive_json())["secret"]
            job = await post("begin", dict(body, secret=auth, sdk=False), 200)
            await post("finish", dict(secret=auth, id=job["id"], result=None), 200)
            await asyncio.to_thread(lab.redis)
            async with asyncio.timeout(10):
                while not s.online:
                    await asyncio.sleep(0.1)
            self.assertEqual((await s.track("notice"))["threshold"], 7)
            await w.close()
            await command({"action": "reset"}, 200)


if __name__ == "__main__":
    unittest.main()
