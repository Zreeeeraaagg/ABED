"""ABED local campus lab. One worker per instance until the distributed tracker."""

from collections import OrderedDict
from contextlib import asynccontextmanager

import os
from pathlib import Path
from abed.tracker import Tracker, OFFLINE
from abed.signal import install
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
from abed.catalog import Catalog
from abed.origin import serve
from abed.telemetry import Ledger, Result

ROOT = Path(__file__).resolve().parent


def create_app(runtime=None, assets=ROOT / "assets"):
    runtime = Path(runtime or os.environ.get("ABED_RUNTIME", ROOT / ".runtime"))
    catalog = Catalog(runtime / "catalog", assets)
    tracker = Tracker()
    seen = OrderedDict()

    @asynccontextmanager
    async def lifespan(app):
        catalog.seed()
        app.state.ledger = Ledger(runtime / "logs")
        await tracker.start()
        try:
            yield
        finally:
            await tracker.stop()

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
    async def metrics(request: Request):
        try:
            sessions, holders, busy = await tracker.call("stats")
        except OFFLINE:
            sessions = holders = busy = 0
        return {
            **app.state.ledger.snapshot(),
            **(
                {"gateway": True}
                if request.headers.get("x-abed-gateway") == "1"
                else {}
            ),
            "holders": holders,
            "sessions": sessions,
            "busy": busy,
            "ready": tracker.ready,
        }

    @app.get("/v1/objects/{version}")
    def whole(version: str, request: Request):
        return serve(catalog, app.state.ledger, request, version)

    @app.get("/assets/{version}/{index}")
    def chunk(version: str, index: int, request: Request):
        return serve(catalog, app.state.ledger, request, version, index)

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

    install(app, tracker, catalog)
    return app


app = create_app()
