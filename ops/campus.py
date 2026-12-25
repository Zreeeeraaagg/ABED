"""Run Campus on loopback, optionally exposing just the portal over trusted TLS."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from ipaddress import IPv4Address
import os
import ssl
import webbrowser

from aiohttp import web
from labstack import Lab
from ops.gateway import gateway
from ops.studio import Studio


@asynccontextmanager
async def services(lab, portal=8036, dashboard=8037):
    lab.env["ABED_CONCURRENT"] = "1"
    workers = [lab.worker()[0] for _ in range(2)]
    base = "http://127.0.0.1:"
    studio = Studio(lab, base + str(portal), base + str(dashboard))
    runners = []
    monitor = None
    try:
        for app, port in [
            (gateway(workers, campus=studio), portal),
            (studio.dashboard(), dashboard),
        ]:
            runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
            await runner.setup()
            runners.append(runner)
            await web.TCPSite(runner, "127.0.0.1", port).start()
        if ip := os.getenv("ABED_LAN_IP"):
            addr = IPv4Address(ip)
            if not addr.is_private or addr.is_unspecified or addr.is_multicast:
                raise ValueError("Choose one private interface for ABED_LAN_IP")
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(os.environ["ABED_CERT"], os.environ["ABED_KEY"])
            tls = int(os.getenv("ABED_LAN_PORT", "8443"))
            await web.TCPSite(runners[0], ip, tls, ssl_context=ctx).start()
            print(f"HTTPS portal   https://{ip}:{tls}", flush=True)
        await studio.track("notice")
        studio.online = True
        monitor = asyncio.create_task(studio.monitor())
        yield studio
    finally:
        if monitor:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
        await studio.shutdown()
        for runner in reversed(runners):
            await runner.cleanup()


def smoke(portal, desk):
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            p = browser.new_page()
            p.goto(portal)
            expect(p.locator("#connection")).to_have_text("Connected")
            p.click("#notice")
            expect(p.locator("#state")).to_have_text("Verified")
            d = browser.new_page()
            d.goto(desk)
            expect(d.locator("#live")).to_have_text("Live")
            expect(d.locator("#verified")).to_have_text("1")
            expect(d.locator("#mode")).to_have_text("Normal")
            print(
                "PASS both websites, Redis, real download and live dashboard",
                flush=True,
            )
        finally:
            browser.close()


async def main(args):
    with Lab() as lab:
        async with services(lab, args.portal_port, args.dashboard_port) as s:
            print(
                f"Resource site  {s.origin}\nLive dashboard {s.desk}\nPress Ctrl+C here to stop Campus.",
                flush=True,
            )
            if getattr(args, "check", False):
                await asyncio.to_thread(smoke, s.origin, s.desk)
                return
            if args.open:
                for url in [s.origin, s.desk]:
                    webbrowser.open_new_tab(url)
            await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--portal-port", type=int, default=8036)
    parser.add_argument("--dashboard-port", type=int, default=8037)
    try:
        asyncio.run(main(parser.parse_args()), loop_factory=asyncio.SelectorEventLoop)
    except KeyboardInterrupt:
        pass
