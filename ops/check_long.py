"""Persistent live dashboard and sender across the SDK's natural enrollment rotations."""

import argparse
import asyncio
import json
import time
from pathlib import Path
from playwright.async_api import async_playwright, expect
from labstack import Lab, port
from ops.campus import services


async def wave(browser, origin):
    gate = asyncio.Event()
    waiting = []

    async def barrier(route):
        waiting.append(True)
        if len(waiting) > 1:
            gate.set()
        await asyncio.wait_for(gate.wait(), 6)
        await route.continue_()

    tabs = []
    try:
        for _ in range(2):
            p = await browser.new_page()
            tabs.append(p)
            await p.goto(origin)
            await p.route("**/v1/catalog/notice", barrier)
            await p.click("#sdk")
        await asyncio.gather(*(p.click("#notice") for p in tabs))
        for p in tabs:
            await expect(p.locator("#state")).to_have_text("Verified", timeout=20000)
        return [await p.inner_text("#details") for p in tabs]
    finally:
        for p in tabs:
            await p.context.close()


async def exercise(origin, desk, args):
    errors = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(
            args=[
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
            ]
        )
        try:
            dashboard = await b.new_page()
            sender = await b.new_page()
            for p in [dashboard, sender]:
                p.on("pageerror", lambda e: errors.append(str(e)))
            await dashboard.goto(desk)
            await expect(dashboard.locator("#live")).to_have_text("Live")
            await sender.goto(origin)
            await sender.click("#sdk")
            await sender.click("#notice")
            await expect(sender.locator("#state")).to_have_text("Verified")
            await expect(dashboard.locator("#browsers")).to_have_text("1")
            start = time.monotonic()
            rounds = 0
            while True:
                before = time.monotonic()
                results = await wave(b, origin)
                await expect(dashboard.locator("#mode")).to_have_text("Recovering")
                await expect(dashboard.locator("#mode")).to_have_text(
                    "Normal", timeout=23000
                )
                await expect(dashboard.locator("#browsers")).to_have_text("1")
                await expect(dashboard.locator("#live")).to_have_text("Live")
                await expect(dashboard.locator("#topology")).to_contain_text(
                    "Visitor 01"
                )
                assert "Other peer" not in await dashboard.inner_text("#topology")
                assert not errors, errors
                rounds += 1
                report = dict(
                    round=rounds,
                    seconds=round(time.monotonic() - start, 2),
                    transfers=results,
                    time=time.strftime("%FT%TZ", time.gmtime()),
                )
                if args.log:
                    with Path(args.log).open("a", encoding="utf8") as f:
                        print(json.dumps(report), file=f)
                if rounds == 1 or rounds % 10 == 0:
                    print(report, flush=True)
                if time.monotonic() - start >= args.seconds:
                    break
                until = min(start + args.seconds, before + args.interval)
                while time.monotonic() < until:
                    await asyncio.sleep(min(15, max(0, until - time.monotonic())))
                    await expect(dashboard.locator("#live")).to_have_text("Live")
                    await expect(sender.locator("#connection")).to_have_text(
                        "Connected"
                    )
                    await expect(dashboard.locator("#browsers")).to_have_text("1")
                    assert not errors, errors
            return rounds
        finally:
            await b.close()


async def main(args):
    with Lab() as lab:
        async with services(lab, port(), port()) as s:
            await s.trial.command(dict(action="threshold", threshold=1))
            task = asyncio.create_task(
                asyncio.to_thread(lambda: asyncio.run(exercise(s.origin, s.desk, args)))
            )
            identities = set()
            while not task.done():
                for c in s.clients.values():
                    if c.name == "Visitor 01" and c.peer:
                        identities.add(c.peer)
                await asyncio.sleep(0.5)
            rounds = await task
            sample = s.live["notice"]["sdk"]
            assert len(identities) >= 1 + int(args.seconds // 3600)
            assert not sample.failures and sample.count == 1 + rounds * 2 and not s.jobs
            assert (
                sample.peer == sample.allocation["Visitor 01"]
                and sample.peer >= rounds * 262144
            )
            assert sample.peer + sample.issued == sample.count * 262144
            print(
                "PASS persistent sender and dashboard",
                rounds,
                "cycles,",
                len(identities) - 1,
                "renewals,",
                sample.count,
                "verified files",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=0)
    parser.add_argument("--interval", type=int, default=300)
    parser.add_argument("--log")
    asyncio.run(main(parser.parse_args()), loop_factory=asyncio.SelectorEventLoop)
