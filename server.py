"""ABED local campus lab. One worker per instance until the distributed tracker."""

from collections import OrderedDict
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
from abed.catalog import Catalog, DIGEST
from abed.origin import serve
from abed.telemetry import Ledger, Result, Observation

ROOT = Path(__file__).resolve().parent


def create_app(runtime=None, assets=ROOT / "assets"):
    runtime = Path(runtime or os.environ.get("ABED_RUNTIME", ROOT / ".runtime"))
    catalog = Catalog(runtime / "catalog", assets)
    peers, holders = {}, {}
    seen = OrderedDict()

    @asynccontextmanager
    async def lifespan(app):
        catalog.seed()
        app.state.ledger = Ledger(runtime / "logs")
        yield

    app = FastAPI(lifespan=lifespan)
    app.state.catalog = catalog
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/")
    async def home():
        return FileResponse(
            ROOT / "static/index.html", headers={"Cache-Control": "no-store"}
        )

    @app.get("/v1/catalog")
    def listing():
        return JSONResponse(
            [{"rid": row["rid"], "size": row["size"]} for row in catalog.active()],
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/v1/catalog/{rid}")
    def manifest(rid: str):
        try:
            return JSONResponse(
                catalog.manifest(rid), headers={"Cache-Control": "no-store"}
            )
        except KeyError:
            raise HTTPException(404, "Unknown resource") from None

    @app.get("/api/manifest")
    def legacy():
        return manifest("timetable")

    @app.get("/api/metrics")
    async def metrics():
        return {
            **app.state.ledger.snapshot(),
            "holders": len(holders),
            "sessions": len(peers),
        }

    @app.get("/v1/objects/{version}")
    def whole(version: str, request: Request):
        return serve(catalog, app.state.ledger, request, version)

    @app.get("/assets/{version}/{index}")
    def chunk(version: str, index: int, request: Request):
        return serve(catalog, app.state.ledger, request, version, index)

    @app.post("/v1/loads")
    async def observe(body: Observation):
        # Day 2 observation stub. No automatic peer selection until Day 3.
        try:
            catalog.object(body.version)
        except KeyError:
            raise HTTPException(404, "Unknown version") from None
        return {"mode": "normal", "mode_epoch": 0, "window_count": 0, "peers": []}

    @app.post("/v1/events")
    async def terminal(request: Request):
        data = bytearray()
        async for part in request.stream():
            if len(part) + len(data) > 2048:
                raise HTTPException(413, "Event too large")
            data.extend(part)
        try:
            event = Result.model_validate_json(data)
        except ValidationError:
            raise HTTPException(422, "Invalid result") from None
        key = (event.run_id, event.request_id)
        if key not in seen:
            seen[key] = True
            if len(seen) > 10000:
                seen.popitem(last=False)
            await run_in_threadpool(
                app.state.ledger.record, "terminal", **event.model_dump()
            )
        return {"ok": True}

    @app.websocket("/signal")
    async def signal(ws: WebSocket):
        scheme = "https" if ws.url.scheme == "wss" else "http"
        if (
            ws.headers.get("origin") != f"{scheme}://{ws.headers.get('host')}"
            or len(peers) >= 32
        ):
            await ws.close(code=1008)
            return
        key = uuid4().hex
        peers[key] = ws
        try:
            await ws.accept()
            await ws.send_json({"type": "ready"})
            while True:
                raw = await ws.receive_text()
                if len(raw) > 32768:
                    await ws.close(code=1009)
                    return
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    continue
                kind = msg.get("type")
                version = msg.get("version")
                if (
                    kind == "have"
                    and isinstance(version, str)
                    and DIGEST.fullmatch(version)
                ):
                    try:
                        catalog.object(version)
                    except KeyError:
                        continue
                    holders[key] = version
                elif kind == "withdraw":
                    holders.pop(key, None)
                elif kind == "find":
                    if version is None:
                        version = catalog.manifest("timetable")["version"]
                    target = next(
                        (p for p, v in holders.items() if v == version and p != key),
                        None,
                    )
                    await ws.send_json({"type": "found", "id": target})
                elif kind in ("offer", "answer"):
                    target, sdp = msg.get("to"), msg.get("sdp")
                    if (
                        not isinstance(target, str)
                        or not isinstance(sdp, str)
                        or len(sdp) > 24000
                    ):
                        continue
                    sender = target if kind == "offer" else key
                    if sender not in holders or (
                        version is not None and holders[sender] != version
                    ):
                        continue
                    other = peers.get(target)
                    if other and other is not ws:
                        try:
                            await other.send_json(
                                {"type": kind, "from": key, "sdp": sdp}
                            )
                        except (RuntimeError, WebSocketDisconnect):
                            pass
        except (ValueError, WebSocketDisconnect, KeyError):
            pass
        finally:
            peers.pop(key, None)
            holders.pop(key, None)

    return app


app = create_app()
