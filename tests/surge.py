"""Stress the atomic detector through the real HTTPS entrypoint and exercise eight simultaneous receivers."""

import asyncio
import time
import json
import aiohttp
from workers import ROOT
from playwright.async_api import async_playwright
from bench.experiment import setup
from bench.selector import leave
from ops.stack import Stack


async def test():
    report = ROOT / "reports/day06/stress.json"
    report.parent.mkdir(exist_ok=True, parents=True)
    with Stack() as s:
        url = s.start()
        async with (
            aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(
                    ssl=s.context, limit=24, keepalive_timeout=3
                )
            ) as http,
            async_playwright() as w,
        ):
            b = await w.chromium.launch(args=s.args)
            seeds = await asyncio.gather(
                *(setup(b, url, i, role="seed") for i in (0, 1))
            )
            order = [key for _, key in seeds]
            lanes = [
                p
                for p, _ in await asyncio.gather(
                    *(
                        setup(
                            b,
                            url,
                            i % 2,
                            role="receiver",
                            seed=100 + i,
                            order=order,
                            selector="probe",
                        )
                        for i in range(8)
                    )
                )
            ]
            v = s.read("/v1/catalog/notice")["version"]

            async def click(n):
                body = dict(
                    version=v,
                    rid="notice",
                    consent=False,
                    request_id="surge" + str(n),
                    cache_state="unknown",
                )
                async with http.post(url + "/v1/loads", json=body) as response:
                    assert response.status == 200
                    return await response.json()

            timeline = []
            for seq in range(3):
                t = time.monotonic()
                calls = await asyncio.gather(
                    *(click(str(seq) + "-" + str(i % 128)) for i in range(512))
                )
                snapshot = s.read("/v1/status/notice")
                assert snapshot["mode"] == "assisted" and snapshot["window_count"] in (
                    128,
                    129,
                    130,
                ), snapshot
                assert s.read("/v1/status/timetable")["mode"] == "normal"
                results = await asyncio.gather(
                    *(
                        p.evaluate("id=>measure({id})", f"wave-{seq}-{i}")
                        for i, p in enumerate(lanes)
                    )
                )
                assert all(x["outcome"] == "ok" and x["verified"] for x in results), (
                    results
                )
                assert sum(bool(x.get("peer")) for x in results) > 0
                assert not any(x["mode"] != "assisted" for x in results)
                elapsed = time.monotonic() - t
                modes = []
                while time.monotonic() - t < 40:
                    point = s.read("/v1/status/notice")
                    modes.append(dict(t=round(time.monotonic() - t, 2), **point))
                    if point["mode"] == "normal":
                        break
                    await asyncio.sleep(0.5)
                assert (
                    point["mode"] == "normal"
                    and point["mode_epoch"] == 2 * (seq + 1)
                    and point["busy"] == 0
                )
                timeline.append(
                    dict(
                        peak=snapshot,
                        control=len(calls),
                        deliveries=results,
                        demand_s=elapsed,
                        cooldown=modes,
                    )
                )
                report.write_text(json.dumps(timeline, indent=1))
                print(
                    "cycle",
                    seq + 1,
                    len(calls),
                    "observations with retries",
                    sum(r["peer"] for r in results),
                    "peer B, recovery",
                    modes[-1]["t"],
                    flush=True,
                )
            await leave(lanes + [p for p, _ in seeds])
            assert not s.read()["sessions"]
            await b.close()


if __name__ == "__main__":
    asyncio.run(test())
