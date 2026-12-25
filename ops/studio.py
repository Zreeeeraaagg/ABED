"""Live portal sessions, HTTP admissions and operator-only monitoring."""

import asyncio
from collections import deque
from dataclasses import dataclass, field
import math
import secrets
import os
import time
from pathlib import Path
from aiohttp import web, WSMsgType
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from abed.demand import concurrent
from abed.tracker import CheckedConnection
from ops.measure import Sample
from ops.trial import Trial

FILES = Path(__file__).resolve().parents[1] / "static"
SIZES = {"notice": 262144, "timetable": 22238, "sample1m": 1048576, "sample8m": 8388608}
RATE = 524288


@dataclass
class Client:
    socket: web.WebSocketResponse
    name: str
    role: str
    agent: str
    ticket: str
    state: str = "Online"
    rid: str = "notice"
    peer: str = ""
    links: set = field(default_factory=set)
    progress: int = 0
    job: str = ""
    source: str = ""
    duration: float | None = None
    armed: bool = False
    ready: bool = False
    sent: int = 0
    ranking: list = field(default_factory=list)

    def public(self):
        return dict(
            name=self.name,
            role=self.role,
            agent=self.agent,
            state=self.state,
            rid=self.rid,
            progress=self.progress,
            source=self.source,
            duration=self.duration,
            sent=self.sent,
            connected=not self.socket.closed,
            ranking=self.ranking,
        )


@dataclass
class Job:
    client: Client
    sample: Sample
    sdk: bool
    rid: str
    opened: float
    seed: bool
    simulated: bool


def same_site(req):
    return req.headers.get("Origin") == f"{req.scheme}://{req.host}"


def finite(value):
    return type(value) in (int, float) and 0 <= value <= 120000 and math.isfinite(value)


class Studio:
    def __init__(self, lab, origin, desk):
        self.origin, self.desk = origin, desk
        self.prefix = lab.env["ABED_NAMESPACE"] + ":"
        self.db = Redis.from_url(
            lab.url,
            connection_class=CheckedConnection,
            decode_responses=True,
            socket_timeout=0.35,
            socket_connect_timeout=0.2,
            retry=Retry(NoBackoff(), 0),
        )
        self.clients = {}
        self.next_client = 0
        self.jobs = {}
        self.operators = set()
        self.threshold = 8
        self.focus = "notice"
        self.events = deque(maxlen=24)
        self.series = deque(maxlen=300)
        self.live = {rid: {"direct": Sample(), "sdk": Sample()} for rid in SIZES}
        self.status = {}
        self.trial = Trial(self)
        self.online = False
        self.last_state = {}
        self.detector_lock = asyncio.Lock()

    def note(self, text):
        self.events.appendleft(dict(time=time.strftime("%H:%M:%S"), text=text))

    def mount(self, app):
        hosts = {self.origin, self.origin.replace("127.0.0.1", "localhost")}
        if ip := os.getenv("ABED_LAN_IP"):
            hosts.add(f"https://{ip}:{os.getenv('ABED_LAN_PORT', '8443')}")

        @web.middleware
        async def restrict(req, handler):
            if f"{req.scheme}://{req.host}" not in hosts:
                raise web.HTTPForbidden()
            if req.path.startswith(("/control", "/ui/", "/gateway/", "/api/")):
                raise web.HTTPNotFound()
            return await handler(req)

        app.middlewares.append(restrict)

        async def index(req):
            return await self.page("campus/portal.html")

        app.router.add_get("/", index)
        app.router.add_get("/campus/session", self.session)
        app.router.add_post("/campus/begin", self.begin)
        app.router.add_post("/campus/finish", self.finish)

    async def page(self, name):
        return web.FileResponse(FILES / name, headers={"Cache-Control": "no-store"})

    def dashboard(self):
        @web.middleware
        async def guard(req, handler):
            if req.host not in (
                self.desk.split("//")[1],
                self.desk.replace("127.0.0.1", "localhost").split("//")[1],
            ):
                raise web.HTTPForbidden()
            if req.path.startswith("/control") and not same_site(req):
                raise web.HTTPForbidden()
            return await handler(req)

        app = web.Application(middlewares=[guard], client_max_size=2048)

        async def board(req):
            return await self.page("campus/board.html")

        app.router.add_get("/", board)
        app.router.add_static("/ui/", FILES / "campus")
        app.router.add_get("/control/live", self.stream)
        app.router.add_post("/control/run", self.command)
        return app

    async def stream(self, req):
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=1024)
        await ws.prepare(req)
        self.operators.add(ws)
        try:
            async for _ in ws:
                break
        finally:
            self.operators.discard(ws)
        return ws

    async def command(self, req):
        if req.content_type != "application/json":
            raise web.HTTPBadRequest()
        try:
            data = await req.json()
            if type(data) is not dict:
                raise ValueError("Invalid options")
            async with self.trial.lock:
                await self.trial.command(data)
            return web.json_response({"ok": True})
        except (ValueError, RedisError, OSError) as exc:
            msg = str(exc) if isinstance(exc, ValueError) else "Tracker unavailable"
            return web.json_response({"error": msg}, status=409)

    async def session(self, req):
        if not same_site(req) or len(self.clients) >= 96:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=12, max_msg_size=4096)
        await ws.prepare(req)
        secret = secrets.token_hex(16)
        ticket = req.query.get("client", "")
        identity = self.trial.tickets.pop(ticket, None)
        if ticket and (identity is None or req.host != self.origin.split("//")[1]):
            await ws.close()
            return ws
        if identity:
            name, role = identity
        else:
            self.next_client += 1
            name, role = f"Visitor {self.next_client:02}", "Visitor"
        ua = req.headers.get("User-Agent", "")
        agent = next(
            (
                label
                for token, label in [
                    ("Edg/", "Edge"),
                    ("Firefox/", "Firefox"),
                    ("Chrome/", "Chromium"),
                    ("Safari/", "Safari"),
                ]
                if token in ua
            ),
            "Browser",
        )
        client = Client(ws, name, role, agent, ticket)
        self.clients[secret] = client
        try:
            await ws.send_json(
                dict(
                    type="hello",
                    secret=secret,
                    name=name,
                    role=role,
                    dashboard=self.desk
                    if req.host == self.origin.split("//")[1]
                    else None,
                )
            )
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                data = msg.json()
                if type(data) is not dict:
                    break
                kind = data.get("type")
                if kind == "ready":
                    client.ready = True
                    if client.role == "Sender":
                        client.state = "Sharing"
                    elif not client.job:
                        client.state = "Ready"
                    client.peer = str(data.get("peer", ""))[:96]
                    if data.get("rid") in SIZES:
                        client.rid = data["rid"]
                elif kind == "identity" and not ticket:
                    client.peer = str(data.get("peer", ""))[:96]
                elif kind == "error" and ticket:
                    self.trial.fault = f"{name} could not prepare a verified session"
                elif kind == "link" and client.job:
                    peer = str(data.get("peer", ""))[:96]
                    if data.get("open") and len(client.links) < 4:
                        client.links.add(peer)
                    else:
                        client.links.discard(peer)
                elif kind == "progress" and client.job and finite(data.get("percent")):
                    client.progress = min(100, int(data["percent"]))
        except (ValueError, TypeError, ConnectionError):
            pass
        finally:
            self.clients.pop(secret, None)
            if client.job:
                await self.end(client, None)
            if ticket and self.trial.running and not self.trial.closing:
                self.trial.fault = f"{name} disconnected"
        return ws

    async def identify(self, req):
        if not same_site(req) or req.content_type != "application/json":
            raise web.HTTPForbidden()
        try:
            data = await req.json()
            client = self.clients.get(str(data.get("secret")))
        except (ValueError, AttributeError):
            raise web.HTTPBadRequest() from None
        if not client:
            raise web.HTTPForbidden()
        return client, data

    async def track(self, rid, op="status", key=""):
        async with self.detector_lock:
            state = await concurrent(self.db, self.prefix, rid, op, key)
            self.status[rid] = state
            if rid == self.focus:
                if (
                    state["mode"] == "assisted"
                    and self.last_state.get(rid) != "assisted"
                ):
                    self.note(
                        f"Flash detected at {state['active']} concurrent requests"
                    )
                if (
                    state["mode"] == "normal"
                    and self.last_state.get(rid) == "assisted"
                    and op != "reset"
                ):
                    self.note("Recovered automatically · demand is normal")
                self.last_state[rid] = state["mode"]
            return state

    async def begin(self, req):
        c, data = await self.identify(req)
        rid = data.get("rid")
        sdk = data.get("sdk")
        if type(rid) is not str or rid not in SIZES or type(sdk) is not bool or c.job:
            raise web.HTTPConflict()
        simulated = bool(c.ticket)
        seed = c.role == "Sender"
        if simulated:
            if (
                not self.trial.running
                or not c.armed
                or rid != "notice"
                or sdk != (self.trial.arm == "sdk")
            ):
                raise web.HTTPConflict()
            c.armed = False
            sample = self.trial.samples[self.trial.arm]
        else:
            if (self.trial.running or self.trial.lock.locked()) and rid == "notice":
                raise web.HTTPConflict(
                    text="The notice is reserved during a comparison. Choose another file."
                )
            sample = self.live[rid]["sdk" if sdk else "direct"]
            if not self.trial.running and not self.trial.review:
                if self.focus != rid:
                    self.series.clear()
                self.focus = rid
        key = secrets.token_hex(16)
        c.job = key
        c.state = "Queued"
        c.progress = 0
        c.source = ""
        c.ranking = []
        c.duration = None
        c.rid = rid
        self.jobs[key] = Job(c, sample, sdk, rid, time.monotonic(), seed, simulated)
        try:
            if sdk and not seed:
                try:
                    await self.track(rid, "open", key)
                except (RedisError, OSError):
                    if simulated:
                        raise web.HTTPServiceUnavailable() from None
            c.state = "Admitted"
            if not seed:
                sample.peak = max(
                    sample.peak,
                    sum(j.sample is sample and not j.seed for j in self.jobs.values()),
                )
            if simulated and not seed:
                await asyncio.wait_for(self.trial.release.wait(), 42)
            if c.job != key or (simulated and self.trial.closing):
                raise web.HTTPConflict()
            c.state = "Receiving"
            peers = (
                [p.peer for p in self.trial.participants if p.role == "Sender"]
                if simulated and sdk
                else []
            )
            return web.json_response(dict(id=key, peers=peers))
        except BaseException:
            if c.job == key:
                await self.end(c, None)
            raise

    def rate_for(self, key):
        job = self.jobs.get(key)
        return RATE if job and job.simulated else 0

    def charge(self, key, size, queued, worker):
        job = self.jobs.get(key)
        if job:
            job.sample.charge(size, queued, job.seed, worker)

    async def finish(self, req):
        c, data = await self.identify(req)
        if not c.job or c.job != data.get("id"):
            raise web.HTTPConflict()
        result = data.get("result")
        if result is not None:
            if not self.valid(c, result):
                await self.end(c, None)
                raise web.HTTPBadRequest()
        await self.end(c, result)
        return web.json_response({"ok": True})

    def valid(self, c, r):
        if not isinstance(r, dict) or not all(
            finite(r.get(k)) for k in ("duration", "response")
        ):
            return False
        if r["response"] > r["duration"]:
            return False
        counts = [r.get(k) for k in ("origin", "cache", "peer")]
        if (
            not all(type(x) is int and x >= 0 for x in counts)
            or sum(counts) != SIZES[c.rid]
        ):
            return False
        if not self.jobs[c.job].sdk and r["origin"] != SIZES[c.rid]:
            return False
        if self.jobs[c.job].simulated and c.role == "Receiver":
            allowed = {s.peer for s in self.trial.participants if s.role == "Sender"}
            if (
                type(r.get("sources", {})) is not dict
                or not set(r.get("sources", {})) <= allowed
            ):
                return False
        choices = r.get("choices", [])
        if (
            not isinstance(choices, list)
            or len(choices) > 3
            or not all(
                isinstance(p, dict)
                and isinstance(p.get("peer"), str)
                and finite(p.get("score"))
                and p["score"] <= 1
                for p in choices
            )
        ):
            return False
        sources = r.get("sources", {})
        return (
            isinstance(sources, dict)
            and len(sources) <= 3
            and all(type(x) is int and x >= 0 for x in sources.values())
            and sum(sources.values()) == r["peer"]
        )

    def alias(self, peer):
        return next(
            (c.name for c in self.clients.values() if c.peer == peer), "Other peer"
        )

    async def end(self, c, result):
        key = c.job
        job = self.jobs.pop(key, None)
        if not job:
            return
        c.job = ""
        c.links.clear()
        if result is None:
            c.state = "Interrupted"
            if not job.seed:
                job.sample.failures += 1
        else:
            c.state = "Sharing" if job.seed else "Verified"
            c.progress = 100
            c.duration = round(result["duration"], 1)
            c.source = " + ".join(
                k.title() for k in ("origin", "peer", "cache") if result[k]
            )
            if not job.seed:
                sources = {}
                for peer, size in result.get("sources", {}).items():
                    alias = self.alias(peer)
                    sources[alias] = sources.get(alias, 0) + size
                c.ranking = [
                    dict(
                        name=self.alias(p["peer"]),
                        score=round(p["score"], 3),
                        bytes=result.get("sources", {}).get(p["peer"], 0),
                    )
                    for p in result.get("choices", [])
                ]
                if result["peer"] and not job.sample.peer:
                    self.note("Mitigation active · first verified WebRTC payload")
                for sender in self.clients.values():
                    sender.sent += sources.get(sender.name, 0)
                job.sample.complete(result, sources)
        if job.sdk and not job.seed:
            try:
                await self.track(job.rid, "close", key)
            except (RedisError, OSError):
                pass
        if job.simulated and not job.seed:
            self.trial.completed += 1

    def snapshot(self):
        rid = self.focus
        active = self.status.get(rid, {})
        players = list(self.clients.values())
        t = self.trial
        samples = t.samples if t.review else self.live[rid]
        arm = t.arm if t.review else "sdk"
        senders = {p for c in players if c.rid == rid for p in c.links}
        preview = [c.public() for c in players if not c.ticket]
        if t.review:
            preview.extend(
                c.public() for c in (t.participants or [c for c in players if c.ticket])
            )
        plain = sum(not j.sdk and j.rid == rid for j in self.jobs.values())
        current = samples[arm]
        totals = {name: s.summary() for name, s in samples.items()}
        if not t.review or t.running or t.stage != "complete":
            self.series.append(
                [
                    round(time.time() * 1000),
                    active.get("active", 0),
                    plain,
                    current.issued,
                    current.peer,
                    current.cache,
                    totals[arm]["delivery"],
                    self.threshold,
                    arm,
                    totals["direct"]["delivery"],
                    samples["direct"].issued,
                ]
            )
        return dict(
            online=self.online,
            focus=rid,
            threshold=self.threshold,
            detector=active,
            plain=plain,
            senders=len(senders),
            connected=len(players),
            clients=preview,
            stage=t.stage,
            running=t.running,
            review=t.review,
            arm=arm,
            manual=t.manual,
            note=t.label,
            events=list(self.events),
            series=list(self.series),
            rate=RATE,
            target=t.count,
            portal=self.origin,
            totals=totals,
        )

    async def monitor(self):
        while True:
            for c in list(self.clients.values()):
                job = self.jobs.get(c.job)
                if job and time.monotonic() - job.opened > 72:
                    await self.end(c, None)
            try:
                if not self.online:
                    await self.db.set(self.prefix + "threshold", self.threshold)
                    for key, job in list(self.jobs.items()):
                        if job.sdk and not job.seed and job.client.job == key:
                            await self.track(job.rid, "open", key)
                await self.track(self.focus)
                if not self.online:
                    self.note("Redis reconnected · detector available")
                self.online = True
            except (OSError, RedisError):
                if self.online:
                    self.note("Redis unavailable · origin fallback enabled")
                self.online = False
            state = self.snapshot()
            for ws in tuple(self.operators):
                try:
                    await asyncio.wait_for(ws.send_json(state), 0.5)
                except (ConnectionError, TimeoutError):
                    self.operators.discard(ws)
                    await ws.close()
            await asyncio.sleep(0.2)

    async def shutdown(self):
        await self.trial.cancel()
        for ws in [*self.operators, *(c.socket for c in self.clients.values())]:
            await ws.close()
        await self.db.aclose()
