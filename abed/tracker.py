import asyncio
import json
import os
import secrets
from pathlib import Path
from contextlib import suppress
from redis.asyncio import Redis
from redis.asyncio.connection import Connection
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from .demand import detect

SCRIPT = (Path(__file__).parent / "lua/lease.lua").read_text()
OFFLINE = (RedisError, OSError, TimeoutError)


class CheckedConnection(Connection):
    """Guard the redis-py 6.4 timed write after a selector socket disconnect."""

    async def _send_packed_command(self, command):
        # wait_for can yield between pool checkout and the actual writelines.
        # A closed Python 3.12 selector transport has already cleared _write_ready.
        if self._writer is None or self._writer.is_closing():
            raise ConnectionResetError("Redis connection closed before write")
        await super()._send_packed_command(command)


class Tracker:
    def __init__(self):
        self.worker = secrets.token_hex(12)
        self.prefix = os.getenv("ABED_NAMESPACE", "abed") + ":"
        self.url = os.getenv("ABED_REDIS_URL")
        self.secret = os.getenv("ABED_SECRET", secrets.token_hex(32)).encode()
        self.ready = False
        self.local = {}
        self.active = set()
        self.tasks = []

    async def start(self):
        if not self.url:
            return

        def client(timeout):
            return Redis.from_url(
                self.url,
                decode_responses=True,
                connection_class=CheckedConnection,
                socket_timeout=timeout,
                socket_connect_timeout=0.15,
                retry=Retry(NoBackoff(), 0),
                max_connections=120,
            )

        self.db = client(0.35)
        self.bus = client(None)
        self.tasks = [
            asyncio.create_task(self.listen()),
            asyncio.create_task(self.tick()),
        ]
        for _ in range(20):
            if self.ready:
                break
            await asyncio.sleep(0.01)

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        if self.url:
            await self.bus.aclose()
            await self.db.aclose()

    async def listen(self):
        while True:
            try:
                async with self.bus.pubsub() as sub:
                    await sub.subscribe(self.prefix + self.worker)
                    async for msg in sub.listen():
                        if msg["type"] == "subscribe":
                            # Pub/sub and commands use separate pools. A fresh
                            # subscription alone cannot validate sockets left
                            # over from the old primary. Retire only idle ones.
                            await self.db.connection_pool.disconnect(
                                inuse_connections=False
                            )
                            await self.db.ping()
                            self.ready = True
                        elif msg["type"] == "message":
                            target, data = json.loads(msg["data"])
                            q = self.local.get(target)
                            if q and not q.full():
                                q.put_nowait(data)
            except OFFLINE:
                pass
            finally:
                self.ready = False
            await asyncio.sleep(0.25)

    async def tick(self):
        while True:
            await asyncio.sleep(1)
            if self.ready:
                for rid in ("timetable", "notice", "sample1m", "sample8m"):
                    with suppress(*OFFLINE):
                        await detect(self.db, self.prefix, rid)

    async def leave(self, identity, owner):
        """Release promptly even when a pooled connection died in a Redis restart.

        The Lua operation checks the full owner and epoch. Replaying it after
        an ambiguous disconnect cannot remove another session's registration.
        """
        for delay in (0, 0.05, 0.15, 0.35, 0.65):
            if delay:
                await asyncio.sleep(delay)
            try:
                return await self.call("leave", identity, owner)
            except OFFLINE:
                continue
        # If the tracker remains unavailable, the existing lease still expires.
        return 0

    async def call(
        self, op, id="", worker="", version="", peer="", epoch="", lease="", action=""
    ):
        if not self.ready:
            raise OSError("Tracker offline")
        return await self.db.eval(
            SCRIPT, 1, self.prefix, op, id, worker, version, peer, epoch, lease, action
        )
