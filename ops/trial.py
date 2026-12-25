"""One controller for the classroom demo. Only portal clients can generate demand."""

import asyncio
import secrets
import threading
import logging
from ops.clients import launch
from ops.measure import Sample


class Trial:
    def __init__(self, studio):
        self.studio = studio
        self.lock = asyncio.Lock()
        self.task = None
        self.host = None
        self.participants = []
        self.tickets = {}
        self.samples = {"direct": Sample(), "sdk": Sample()}
        self.stage = "idle"
        self.label = "Ready for downloads"
        self.count = 12
        self.manual = False
        self.review = False
        self.closing = False
        self.arm = "sdk"
        self.fault = ""
        self.release = asyncio.Event()
        self.advance = asyncio.Event()
        self.completed = 0

    @property
    def running(self):
        return self.task is not None and not self.task.done()

    def phase(self, stage, text):
        self.stage, self.label = stage, text
        self.studio.note(text)

    async def command(self, data):
        action = data.get("action")
        app = self.studio
        if action == "stop":
            await self.cancel()
            return
        if action == "next":
            if not self.manual or self.stage != "boundary" or self.advance.is_set():
                raise ValueError("The boundary step is not open.")
            self.advance.set()
            return
        if self.running:
            raise ValueError("A trial is already running.")
        if any(j.rid == "notice" for j in app.jobs.values()):
            raise ValueError("Finish current notice downloads first.")
        if action == "reset":
            await app.track("notice", "reset")
            self.review = False
            self.manual = False
            self.participants.clear()
            app.focus = "notice"
            app.series.clear()
            app.events.clear()
            app.live["notice"] = {"direct": Sample(), "sdk": Sample()}
            self.phase("idle", "Ready for downloads")
            return
        if action == "focus":
            rid = data.get("rid")
            if type(rid) is not str or rid not in app.live:
                raise ValueError("Unknown file")
            self.review = False
            self.stage = "idle"
            self.label = "Monitoring portal downloads"
            self.manual = False
            app.focus = rid
            app.series.clear()
            return
        if action not in ("threshold", "compare", "step", "burst"):
            raise ValueError("Unknown command")
        high = data.get("threshold", app.threshold)
        if type(high) is not int or not 1 <= high <= 11:
            raise ValueError("Choose a threshold between 1 and 11.")
        count = data.get("count", 12)
        if type(count) is not int or not high < count <= 12:
            raise ValueError("Use more receivers than the threshold, up to 12.")
        if high != app.threshold:
            if app.jobs:
                raise ValueError(
                    "Wait for all active downloads before editing the threshold."
                )
            await app.db.set(app.prefix + "threshold", high)
            app.threshold = high
            app.note(f"Threshold set to {high} · triggers at {high + 1}")
        if action == "threshold":
            if self.review:
                self.review = False
                self.stage = "idle"
                self.label = "Monitoring portal downloads"
                app.series.clear()
            return
        if not app.online:
            raise ValueError("Waiting for Redis.")
        self.count = count
        self.closing = False
        self.manual = action == "step"
        self.review = True
        self.fault = ""
        self.participants = []
        self.samples = {"direct": Sample(), "sdk": Sample()}
        self.arm = "direct" if action == "compare" else "sdk"
        self.advance.clear()
        app.focus = "notice"
        app.series.clear()
        app.events.clear()
        await app.track("notice", "reset")
        self.phase("launch", f"Opening {count} isolated receivers and two senders")
        self.task = asyncio.create_task(self.run(data.get("visible") is True))

    async def cancel(self):
        if self.running:
            if not self.closing:
                self.closing = True
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.tickets.clear()
            self.phase("stopped", "Trial stopped · browser clients released")

    async def wait(self, predicate, limit=25):
        async with asyncio.timeout(limit):
            while not predicate():
                if self.fault:
                    raise RuntimeError(self.fault)
                if self.host.done():
                    self.host.result()
                    raise RuntimeError("Browser host stopped")
                await asyncio.sleep(0.04)

    async def admit(self, group):
        for c in group:
            c.armed = True
            await c.socket.send_json(dict(type="download", sdk=self.arm == "sdk"))
        await self.wait(lambda: all(c.state == "Admitted" for c in group), 8)

    async def wave(self):
        app = self.studio
        sdk = self.arm == "sdk"
        label = "ABED" if sdk else "Direct HTTP"
        receivers = [p for p in self.participants if p.role == "Receiver"]
        seeds = [p for p in self.participants if p.role == "Sender"]
        self.release = asyncio.Event()
        self.completed = 0
        if sdk:
            self.phase(
                "prepare", "Verifying two sender copies and connecting receivers"
            )
            for c in self.participants:
                c.ready = False
                c.armed = c.role == "Sender"
                await c.socket.send_json({"type": "prepare"})
            await self.wait(lambda: all(c.ready for c in self.participants))
            if not all(s.peer for s in seeds):
                raise RuntimeError("Sender registration failed")
        self.phase("loading", label + " · collecting concurrent download requests")
        high = app.threshold
        await self.admit(receivers[:high])
        if sdk and (await app.track("notice"))["mode"] != "normal":
            raise RuntimeError("Detector was active before crossing")
        self.phase("boundary", f"{label} · {high} open requests at the threshold")
        if self.manual:
            try:
                await self.wait(self.advance.is_set, 28)
            except TimeoutError:
                app.note("Step timer elapsed · advancing automatically")
        else:
            await asyncio.sleep(1.8)
        await self.admit(receivers[high : high + 1])
        if sdk and (await app.track("notice"))["mode"] != "assisted":
            raise RuntimeError("Redis did not confirm the crossing")
        self.phase("crossed", f"{label} · {high + 1} simultaneous requests")
        await asyncio.sleep(1.2)
        await self.admit(receivers[high + 1 :])
        await asyncio.sleep(0.6)
        self.phase("transfer", label + " · releasing the synchronized downloads")
        self.release.set()
        await self.wait(lambda: self.completed == self.count, 30)
        sample = self.samples[self.arm]
        if sample.failures or sample.count != self.count or sample.peak != self.count:
            raise RuntimeError("Incomplete transfer group")
        if (
            sample.issued != sample.origin
            or sample.cache
            or sample.origin + sample.peer != self.count * 262144
        ):
            raise RuntimeError("Delivery accounting mismatch")
        if sdk and (sample.seed_bytes != 524288 or not sample.peer):
            raise RuntimeError("Expected two seeds and a verified peer transfer")
        if not sdk and (sample.gets != self.count or sample.peer):
            raise RuntimeError("HTTP control mismatch")
        app.note(f"{label} · {sample.count} verified downloads")
        if sdk:
            self.phase("cooldown", "Demand has fallen · waiting for automatic recovery")
            await self.wait(lambda: app.status["notice"]["mode"] == "normal", 22)

    async def run(self, visible):
        app = self.studio
        stop = threading.Event()
        self.tickets = {
            secrets.token_hex(16): (f"Receiver {i + 1:02}", "Receiver")
            for i in range(self.count)
        }
        for suffix in "AB":
            self.tickets[secrets.token_hex(16)] = (f"Sender {suffix}", "Sender")
        tickets = list(self.tickets)
        self.host = asyncio.create_task(
            asyncio.to_thread(launch, app.origin, tickets, visible, stop)
        )
        outcome = ("complete", "Run complete · all downloads verified")
        try:
            await self.wait(lambda: not self.tickets, 40)
            self.participants = sorted(
                (c for c in app.clients.values() if c.ticket in tickets),
                key=lambda c: (c.role != "Sender", c.name),
            )
            if len(self.participants) != len(tickets):
                raise RuntimeError("Some clients disconnected during setup")
            if self.arm == "direct":
                await self.wave()
                self.arm = "sdk"
            await self.wave()
        except asyncio.CancelledError:
            outcome = ("stopped", "Stopping clients")
            raise
        except Exception as exc:
            logging.exception("Browser trial failed")
            outcome = (
                "error",
                self.fault
                or (
                    str(exc)
                    if type(exc) is RuntimeError
                    else "Trial interrupted · check browser availability and retry"
                ),
            )
        finally:
            self.closing = True
            self.release.set()
            stop.set()
            self.tickets.clear()
            for c in self.participants:
                if c.job:
                    await app.end(c, None)
            await asyncio.gather(self.host, return_exceptions=True)
            self.phase(*outcome)
