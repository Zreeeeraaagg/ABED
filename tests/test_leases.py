import asyncio
import json
import unittest
import websockets
import httpx2
from labstack import Lab, ROOT


class Reservations(unittest.TestCase):
    def test_endpoints(self):
        with Lab() as lab:
            asyncio.run(exercise(lab.worker()[0]))


async def exercise(url):
    async with httpx2.AsyncClient(
        base_url=url, headers={"Origin": url}, trust_env=False, timeout=8
    ) as c:
        wsurl = url.replace("http:", "ws:") + "/v1/signal"

        async def connect(token=None, ready=True):
            if not token:
                token = (await c.post("/v1/enroll", json={"consent": True})).json()[
                    "token"
                ]
            sock = await websockets.connect(wsurl, origin=url, proxy=None)
            await sock.send(json.dumps(dict(type="HELLO", token=token)))
            if not ready:
                await asyncio.wait_for(sock.wait_closed(), 2)
                return
            info = json.loads(await sock.recv())
            assert info["type"] == "READY"
            return sock, info, token

        assert (await c.post("/v1/enroll", json={"consent": False})).status_code == 403
        try:
            await websockets.connect(wsurl, origin="https://wrong.invalid", proxy=None)
        except websockets.exceptions.InvalidStatus:
            pass
        else:
            raise AssertionError()
        await connect("bad", False)
        bad, _, tok = await connect()
        await connect(tok, False)
        await bad.send("x" * 32769)
        await asyncio.wait_for(bad.wait_closed(), 2)
        seed, h, _ = await connect()
        recv, r, token = await connect()
        auth = {"Authorization": "Bearer " + token}
        v = (await c.get("/api/manifest")).json()["version"]
        await seed.send(json.dumps(dict(type="HAVE", version=v)))
        query = dict(
            rid="timetable",
            request_id="one",
            version=v,
            cache_state="memory",
            consent=True,
        )

        async def observe(**args):
            return await c.post("/v1/loads", json={**query, **args}, headers=auth)

        rows = await asyncio.gather(*(observe() for _ in range(64)))
        assert all(
            x.json()["window_count"] == 1 and not x.json()["peers"] for x in rows
        )
        for i in range(11):
            res = await observe(cache_state="unknown")
            if i < 10:
                (peer,) = res.json()["peers"]
                assert 0 <= peer.pop("age_ms") < 15000
                assert peer == dict(
                    peer_id=h["peer_id"],
                    session_epoch=h["session_epoch"],
                    free=4,
                    active=0,
                    version=v,
                    consent=True,
                )
            else:
                assert res.status_code == 429
        batch = {
            "attempts": [
                dict(attempt_id="trial1", request_id="test", payload=512, success=True)
            ]
        }
        replies = await asyncio.gather(
            *(c.post("/v1/events/batch", json=batch, headers=auth) for _ in range(16))
        )
        assert sum(x.json()["accepted"] for x in replies) == 1
        base = dict(
            peer_id=h["peer_id"],
            session_epoch=h["session_epoch"],
            request_id="one",
            version=v,
        )

        async def lease(i, op="", **args):
            return await c.post(
                "/v1/reservations" + op,
                json={**base, "attempt_id": str(i), **args},
                headers=auth,
            )

        assert (await lease(1, peer_id=r["peer_id"])).status_code == 409
        assert (await lease(1, session_epoch="old")).status_code == 409
        assert (await lease(1, version="0" * 64)).status_code == 404
        attempts = await asyncio.gather(*(lease(i) for i in range(64)))
        wins = [i for i, x in enumerate(attempts) if x.status_code == 200]
        assert len(wins) == 4 and sum(x.status_code == 409 for x in attempts) == 60
        assert (await lease(wins[0], "/renew")).status_code == 200
        for _ in range(2):
            assert (await lease(wins[1], "/release")).status_code == 200
        assert (await lease(wins[1], "/renew")).status_code == 409

        # Only a live lease may route. A forged receiver field cannot redirect a reply.
        def offer(idx):
            return json.dumps(
                dict(
                    type="OFFER",
                    receiver="forged",
                    sdp="route",
                    reservation=dict(**base, attempt_id=str(idx)),
                    lease_id=attempts[idx].json()["lease_id"],
                )
            )

        await recv.send(offer(wins[1]))
        await recv.send(offer(wins[0]))
        routed = json.loads(await asyncio.wait_for(seed.recv(), 1))
        assert routed["receiver"] == r["peer_id"] and routed["reservation"][
            "attempt_id"
        ] == str(wins[0])
        await seed.send(json.dumps(dict(routed, type="ANSWER", sdp="ack")))
        assert json.loads(await asyncio.wait_for(recv.recv(), 1))["sdp"] == "ack"
        await asyncio.sleep(8.1)
        assert (await lease(wins[0], "/renew")).status_code == 409
        assert (await lease(99)).status_code == 200
        await seed.send('{"type":"WITHDRAW"}')
        await asyncio.sleep(0.1)
        assert (await lease(99, "/renew")).status_code == 409
        others = [await connect() for _ in range(30)]
        try:
            await connect(ready=False)
        except websockets.exceptions.InvalidStatus as err:
            assert err.response.status_code == 403
        assert (await c.get("/api/metrics")).json()["sessions"] == 32
        await asyncio.gather(
            *(x.close() for x in [seed, recv, *[s for s, _, _ in others]])
        )
        (ROOT / "reports/day03/reservations.json").write_text(
            json.dumps(
                dict(
                    duplicates=len(rows),
                    observations=1,
                    statuses=[x.status_code for x in attempts],
                    accepted=wins,
                    live_cap=32,
                    discovery_per_second=10,
                    expired_renewal=409,
                ),
                indent=2,
            )
        )
