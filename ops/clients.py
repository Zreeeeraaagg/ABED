"""Open one independent browser context per participant, in a private browser profile."""

import asyncio
from pathlib import Path
from playwright.async_api import async_playwright


async def host_clients(origin, tickets, visible, stop):
    async with async_playwright() as pw:
        options = dict(
            headless=not visible,
            args=[
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows",
                "--no-first-run",
            ],
        )
        if visible and not Path(pw.chromium.executable_path).exists():
            options["channel"] = "msedge"
        browser = await pw.chromium.launch(**options)
        try:

            async def open_one(ticket):
                page = await browser.new_page(viewport={"width": 850, "height": 740})
                await page.goto(
                    origin + "/#client=" + ticket, wait_until="domcontentloaded"
                )
                return page

            pages = []
            for i in range(0, len(tickets), 4):
                if stop.is_set():
                    return
                pages.extend(
                    await asyncio.gather(*(open_one(t) for t in tickets[i : i + 4]))
                )
            while not stop.is_set():
                if not browser.is_connected() or any(p.is_closed() for p in pages):
                    raise RuntimeError(
                        "A participant window closed. Restart the trial."
                    )
                await asyncio.sleep(0.2)
        finally:
            await browser.close()


def launch(origin, tickets, visible, stop):
    # Playwright needs subprocess pipes on Windows. It owns this thread's event loop.
    asyncio.run(host_clients(origin, tickets, visible, stop))
