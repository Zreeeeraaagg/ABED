"""Single external origin, two HTTP/WebSocket backends. No SDP or auth logging."""

import asyncio
import os
import ssl
import sys
import itertools
import json
import time
from pathlib import Path
from aiohttp import (
    web,
    ClientSession,
    TCPConnector,
    ClientError,
    ClientConnectorError,
    ConnectionTimeoutError,
    ClientTimeout,
    WSMsgType,
)


def gateway(backends, rate=0, events=None, campus=None):
    app = web.Application(client_max_size=32768)
    if not backends:
        raise ValueError("No workers")
    cycle = itertools.cycle(range(len(backends)))
    lock = asyncio.Lock()
    pending = 0
    retry_at = [0.0] * len(backends)
    traffic = {"bytes": 0, "gets": 0, "socket_enrollments": [0] * len(backends)}
    socket_cycle = itertools.cycle(range(len(backends)))
    if campus:
        campus.mount(app)

    async def setup(app):
        nonlocal session
        session = ClientSession(
            connector=TCPConnector(keepalive_timeout=3),
            timeout=ClientTimeout(total=12, sock_connect=0.35),
            auto_decompress=False,
        )
        try:
            yield
        finally:
            await session.close()

    session = None
    app.cleanup_ctx.append(setup)

    async def relay(src, dst):
        async for msg in src:
            if msg.type != WSMsgType.TEXT:
                break
            await dst.send_str(msg.data)

    async def proxy(req):
        nonlocal pending
        if req.path == "/gateway/metrics":
            return web.json_response(dict(**traffic, queue=pending))
        if req.method not in ("GET", "POST"):
            raise web.HTTPMethodNotAllowed(req.method, ["GET", "POST"])
        ws = req.path in ("/signal", "/v1/signal")
        body = await req.read()
        initial = next(socket_cycle if ws else cycle)
        # Tests bind the two WebSocket endpoints explicitly. The ordinary route round-robins.
        if os.getenv("ABED_LAB") == "1" and req.headers.get("X-Lab-Route") in (
            "0",
            "1",
        ):
            initial = int(req.headers["X-Lab-Route"])
        headers = {
            k: v
            for k, v in req.headers.items()
            if k.lower()
            in (
                "host",
                "origin",
                "content-type",
                "authorization",
                "range",
                "if-range",
                "x-abed-request-id",
                "x-abed-run-id",
                "x-abed-transfer-id",
            )
        }
        headers["X-Forwarded-Proto"] = req.scheme
        headers["X-ABED-Gateway"] = "1"
        route = [(initial + k) % len(backends) for k in range(len(backends))]
        now = time.monotonic()
        # Prefer healthy workers, retaining a last resort if all have failed.
        route.sort(key=lambda i: retry_at[i] > now)
        for offset, worker in enumerate(route):
            path = backends[worker] + req.raw_path
            try:
                if ws:
                    async with session.ws_connect(
                        path, headers=headers, max_msg_size=32768
                    ) as upstream:
                        socket = web.WebSocketResponse(max_msg_size=32768)
                        await socket.prepare(req)
                        traffic["socket_enrollments"][worker] += 1
                        jobs = [
                            asyncio.create_task(relay(a, b))
                            for a, b in [(socket, upstream), (upstream, socket)]
                        ]
                        try:
                            await asyncio.wait(
                                jobs, return_when=asyncio.FIRST_COMPLETED
                            )
                        finally:
                            for job in jobs:
                                job.cancel()
                            await asyncio.gather(*jobs, return_exceptions=True)
                            await socket.close()
                        return socket
                async with session.request(
                    req.method, path, headers=headers, data=body, allow_redirects=False
                ) as res:
                    data = await res.read()
                    response_headers = {
                        k: v
                        for k, v in res.headers.items()
                        if k.lower()
                        in (
                            "content-type",
                            "cache-control",
                            "etag",
                            "accept-ranges",
                            "content-range",
                            "content-disposition",
                            "last-modified",
                        )
                    }
                    response_headers["X-ABED-Worker"] = str(worker)
                    status = res.status
                if req.path.startswith(("/v1/objects/", "/assets/")) and status in (
                    200,
                    206,
                ):
                    start = time.monotonic()
                    request_id = req.headers.get("x-abed-request-id")
                    limit = campus.rate_for(request_id) if campus else rate
                    if limit:
                        if pending >= 32:
                            raise web.HTTPServiceUnavailable()
                        pending += 1
                        try:
                            async with lock:
                                if campus and not campus.rate_for(request_id):
                                    raise web.HTTPGone()
                                queued = time.monotonic() - start
                                await asyncio.sleep(len(data) / limit)
                        finally:
                            pending -= 1
                    else:
                        queued = 0
                    traffic["bytes"] += len(data)
                    traffic["gets"] += 1
                    if campus:
                        campus.charge(request_id, len(data), queued, worker)
                    if events:
                        with Path(events).open("a") as f:
                            print(
                                json.dumps(
                                    dict(
                                        request_id=req.headers.get("x-abed-request-id"),
                                        issued=len(data),
                                        worker=worker,
                                        queue_ms=1000 * queued,
                                        status=status,
                                    )
                                ),
                                file=f,
                            )
                return web.Response(body=data, status=status, headers=response_headers)
            except (ClientConnectorError, ConnectionTimeoutError):
                retry_at[worker] = time.monotonic() + 3
                # A failed connection sent no bytes. Never replay a possibly committed POST.
                if offset + 1 == len(backends):
                    raise web.HTTPBadGateway() from None
            except (ClientError, TimeoutError, OSError):
                if ws and "socket" in locals() and socket.prepared:
                    return socket
                if req.method != "GET" or offset + 1 == len(backends):
                    raise web.HTTPBadGateway() from None

    app.router.add_route("*", "/{tail:.*}", proxy)
    return app


if __name__ == "__main__":
    context = None
    if os.getenv("ABED_CERT"):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(os.environ["ABED_CERT"], os.environ["ABED_KEY"])
    web.run_app(
        gateway(
            os.environ["ABED_WORKERS"].split(","),
            int(os.getenv("ABED_RATE", "0")),
            os.getenv("ABED_METER"),
        ),
        # Match the workers on Windows. The gateway runs no subprocesses.
        loop=asyncio.SelectorEventLoop() if sys.platform == "win32" else None,
        access_log=None,
        host=os.getenv("ABED_BIND", "127.0.0.1"),
        port=int(os.environ["ABED_PORT"]),
        ssl_context=context,
        print=None,
    )
