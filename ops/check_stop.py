"""Cancellation and relaunch regression against the public operator API."""

import asyncio
import aiohttp
from labstack import Lab, port
from ops.campus import services


async def test(s):
    async with aiohttp.ClientSession(headers={"Origin": s.desk}) as client:

        async def command(action, status=200):
            async with client.post(
                s.desk + "/control/run", json={"action": action}
            ) as r:
                assert r.status == status, (action, r.status, await r.text())

        async with client.ws_connect(s.desk + "/control/live") as ws:

            async def until(stage):
                async with asyncio.timeout(72):
                    while True:
                        state = await ws.receive_json()
                        if state["stage"] == stage:
                            return state
                        if state["stage"] == "error":
                            raise RuntimeError(state["note"])

            for stage in ["launch", "prepare", "boundary", "transfer", "cooldown"]:
                await command("step" if stage == "boundary" else "burst")
                await until(stage)
                await command("compare", 409)
                await command("stop")
                await until("stopped")
                async with asyncio.timeout(6):
                    while s.jobs or s.clients or s.trial.tickets:
                        await asyncio.sleep(0.1)
                assert (await s.track("notice"))["active"] == 0
                await command("reset")
                await until("idle")
                print(f"PASS stop at {stage} and clean reset", flush=True)
            await command("step")
            await until("boundary")
            final = await until("complete")
            assert any("timer elapsed" in e["text"] for e in final["events"])
            assert (
                final["totals"]["sdk"]["verified"] == 12
                and final["detector"]["mode"] == "normal"
            )
            print(
                "PASS 28-second auto-advance and post-cancellation recovery", flush=True
            )


async def main():
    with Lab() as lab:
        async with services(lab, port(), port()) as s:
            await test(s)


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
