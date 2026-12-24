"""Signed single-use enrollment. Redis is authoritative for both endpoints."""

import asyncio
import hmac
import time
import json
import secrets
from contextlib import suppress
from fastapi import Request, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .telemetry import Observation, Identifier
from .tracker import OFFLINE
from .demand import detect


def nonce():
    return secrets.token_hex(16)


class Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    attempt_id: Identifier
    request_id: Identifier
    payload: int = Field(ge=0, le=8388608)
    success: bool


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    attempts: list[Attempt] = Field(min_length=1, max_length=4)


class Reservation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: Identifier
    attempt_id: Identifier
    version: str = Field(pattern="^[0-9a-f]{64}$")
    peer_id: Identifier
    session_epoch: Identifier


def same(req):
    scheme = "https" if req.url.scheme in ("https", "wss") else "http"
    return req.headers.get("origin") == scheme + "://" + req.headers.get("host", "")


def install(app, t, catalog):
    def sign(data):
        return hmac.digest(t.secret, data.encode(), "sha256").hex()

    def identity(token, age=3600):
        try:
            i, e, b, s = token.split(".")
            if (
                not hmac.compare_digest(s, sign(".".join([i, e, b])))
                or not 0 <= time.time() - int(b) < age
            ):
                raise ValueError
            return i, e
        except (ValueError, AttributeError, TypeError):
            raise HTTPException(403, "Invalid enrollment") from None

    def auth(req):
        if not same(req):
            raise HTTPException(403, "Origin rejected")
        return identity(req.headers.get("authorization", "").removeprefix("Bearer "))[0]

    def key(i, b):
        return sign(i + ":" + ":".join(b.model_dump().values()))

    def valid(v):
        try:
            catalog.object(v)
        except (KeyError, TypeError):
            raise HTTPException(404, "Unknown version") from None

    @app.post("/v1/events/batch")
    async def batch(req: Request, body: Batch):
        i = auth(req)
        accepted = 0
        try:
            if not t.ready or not await t.db.exists(t.prefix + "owner:" + i):
                raise HTTPException(403)
            for row in body.attempts:
                if await t.db.set(
                    t.prefix + "attempt:" + i + ":" + row.attempt_id,
                    "1",
                    nx=True,
                    ex=120,
                ):
                    await asyncio.to_thread(
                        app.state.ledger.record, "attempt", **row.model_dump()
                    )
                    accepted += 1
        except OFFLINE:
            raise HTTPException(503) from None
        return {"accepted": accepted}

    @app.post("/v1/enroll")
    async def enroll(req: Request, body: dict):
        if not same(req) or body.get("consent") is not True:
            raise HTTPException(403)
        if not t.ready:
            raise HTTPException(503)
        raw = f"{nonce()}.{nonce()}.{int(time.time())}"
        return JSONResponse(
            dict(token=raw + "." + sign(raw)), headers={"Cache-Control": "no-store"}
        )

    @app.get("/v1/status/{rid}")
    async def status(rid: str):
        try:
            m = catalog.manifest(rid)
        except KeyError:
            raise HTTPException(404) from None
        try:
            a, b, c = await t.call("stats", version=m["version"])
            return dict(
                ready=True,
                sessions=a,
                holders=b,
                busy=c,
                **await detect(t.db, t.prefix, rid),
            )
        except OFFLINE:
            return dict(ready=False)

    @app.post("/v1/loads")
    async def load(body: Observation, req: Request):
        try:
            if catalog.manifest(body.rid)["version"] != body.version:
                raise KeyError
        except KeyError:
            raise HTTPException(404, "Unknown version") from None
        plain = dict(mode="normal", mode_epoch=0, window_count=0, peers=[])
        if not t.url:
            return plain
        i = auth(req) if body.consent else ""
        try:
            result = await detect(t.db, t.prefix, body.rid, i + ":" + body.request_id)
            peers = []
            if i and body.cache_state != "memory":
                rows = await t.call("find", i, version=body.version, lease=nonce())
                if rows == -1:
                    raise HTTPException(403)
                if rows == -2:
                    raise HTTPException(429)
                peers = [
                    dict(
                        peer_id=a,
                        session_epoch=b,
                        free=c,
                        age_ms=d,
                        active=4 - c,
                        version=body.version,
                        consent=True,
                    )
                    for a, b, c, d in rows
                ]
            return dict(**result, peers=peers)
        except OFFLINE:
            return plain

    @app.post("/v1/reservations")
    @app.post("/v1/reservations/{op}")
    async def reserve(req: Request, body: Reservation, op: str = "reserve"):
        if op not in ("reserve", "renew", "release"):
            raise HTTPException(404)
        i = auth(req)
        valid(body.version)
        k = key(i, body)
        try:
            ok = await t.call(
                op, i, "", body.version, body.peer_id, body.session_epoch, k
            )
        except OFFLINE:
            raise HTTPException(503) from None
        if not ok and op != "release":
            raise HTTPException(409)
        return dict(lease_id=k, ttl_ms=8000 if op != "release" else 0)

    @app.websocket("/v1/signal")
    @app.websocket("/signal")
    async def socket(ws: WebSocket):
        if not same(ws) or not t.ready or len(t.local) >= 32:
            await ws.close(1008)
            return
        await ws.accept()
        q = asyncio.Queue(32)

        async def read():
            raw = await asyncio.wait_for(ws.receive_text(), 16)
            if len(raw.encode()) > 32768:
                raise ValueError
            msg = json.loads(raw)
            if not isinstance(msg, dict):
                raise ValueError
            return msg

        async def send():
            while True:
                await asyncio.wait_for(ws.send_json(await q.get()), 2)

        task = None
        try:
            hello = await asyncio.wait_for(read(), 3)
            if hello.get("type") != "HELLO":
                raise ValueError
            i, e = identity(hello.get("token"), 30)
            owner = t.worker + ":" + e
            if not await t.call("join", i, t.worker, epoch=e):
                raise ValueError
            t.local[i] = q
            task = asyncio.create_task(send())
            q.put_nowait(dict(type="READY", peer_id=i, session_epoch=e))
            while not task.done():
                m = await read()
                identity(hello["token"])
                kind = m["type"]
                if kind in ("HAVE", "HEARTBEAT", "WITHDRAW"):
                    op = {"HAVE": "have", "HEARTBEAT": "beat", "WITHDRAW": "withdraw"}[
                        kind
                    ]
                    v = m.get("version", "") if op == "have" else ""
                    if op == "have":
                        valid(v)
                    if not await t.call(op, i, owner, v):
                        raise ValueError
                    if op == "beat":
                        q.put_nowait(dict(type="PONG"))
                    continue
                if kind not in ("OFFER", "ANSWER", "ICE"):
                    raise ValueError
                body = Reservation.model_validate(m["reservation"])
                back = i == body.peer_id
                if (kind == "ANSWER" and not back) or (kind == "OFFER" and back):
                    raise ValueError
                receiver = m["receiver"] if back else i
                k = key(receiver, body)
                if k != m["lease_id"]:
                    continue
                dest = await t.call(
                    "route",
                    receiver,
                    "",
                    body.version,
                    body.peer_id,
                    body.session_epoch,
                    k,
                    "back" if back else "out",
                )
                if not dest:
                    continue
                target = receiver if back else body.peer_id
                data = dict(
                    type=kind,
                    reservation=body.model_dump(),
                    receiver=receiver,
                    lease_id=k,
                    sdp=m["sdp"],
                )
                if not isinstance(data["sdp"], str) or len(data["sdp"]) > 24000:
                    raise ValueError
                await t.db.publish(t.prefix + dest, json.dumps([target, data]))
        except (
            ValueError,
            ValidationError,
            TypeError,
            KeyError,
            RuntimeError,
            HTTPException,
            WebSocketDisconnect,
            asyncio.QueueFull,
            *OFFLINE,
        ):
            pass
        finally:
            if task:
                t.local.pop(i, None)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                with suppress(*OFFLINE):
                    await t.call("leave", i, owner)
            with suppress(RuntimeError, WebSocketDisconnect, OSError):
                await ws.close(1008)
