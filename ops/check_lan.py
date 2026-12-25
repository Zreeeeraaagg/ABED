"""TLS portal on a second address origin. No system trust or firewall changes."""

import asyncio
import base64
import hashlib
import os
import ssl
import tempfile
from pathlib import Path
from unittest.mock import patch
import aiohttp
import trustme
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.async_api import async_playwright, expect

from labstack import Lab, port
from ops.campus import services


async def browsers(local, remote, spki):
    errors = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(
            args=["--ignore-certificate-errors-spki-list=" + spki]
        )
        try:
            sender = await b.new_page()
            receivers = [await b.new_page() for _ in range(2)]
            for tab in [sender, *receivers]:
                tab.on("pageerror", lambda error: errors.append(str(error)))
                await tab.goto(local if tab == sender else remote)
                assert await tab.evaluate("isSecureContext")
                await expect(tab.locator("#connection")).to_have_text("Connected")
                if tab != sender:
                    await expect(tab.locator("#dashboard")).to_be_hidden()
                await tab.click("#sdk")
            await sender.click("#notice")
            await expect(sender.locator("#state")).to_have_text("Verified")
            # Synchronize only the two real clients' catalog GETs after admission.
            gate = asyncio.Event()
            waiting = []

            async def barrier(route):
                waiting.append(1)
                if len(waiting) > 1:
                    gate.set()
                await asyncio.wait_for(gate.wait(), 6)
                await route.continue_()

            for tab in receivers:
                await tab.route("**/v1/catalog/notice", barrier)
            await asyncio.gather(*(tab.click("#notice") for tab in receivers))
            for tab in receivers:
                await expect(tab.locator("#state")).to_have_text(
                    "Verified", timeout=22000
                )
            results = [await tab.inner_text("#details") for tab in receivers]
            assert any("Peer" in r for r in results), results
            assert not errors, errors
            print(
                "PASS trusted TLS browser portal, secure context, WebRTC across HTTP loopback + HTTPS",
                flush=True,
            )
        finally:
            await b.close()


def run_clients(*args):
    asyncio.run(browsers(*args))


async def main():
    with tempfile.TemporaryDirectory() as tmp, Lab() as lab:
        ca = trustme.CA()
        leaf = ca.issue_cert("127.0.0.1")
        cert = Path(tmp) / "server.pem"
        key = Path(tmp) / "server.key"
        raw = leaf.cert_chain_pems[0]
        raw.write_to_path(cert)
        leaf.private_key_pem.write_to_path(key)
        pub = x509.load_pem_x509_certificate(raw.bytes()).public_key()
        digest = hashlib.sha256(
            pub.public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        ).digest()
        spki = base64.b64encode(digest).decode()
        ctx = ssl.create_default_context()
        ca.configure_trust(ctx)
        tls = port()
        remote = "https://127.0.0.1:" + str(tls)
        config = dict(
            ABED_CERT=str(cert),
            ABED_KEY=str(key),
            ABED_LAN_IP="127.0.0.1",
            ABED_LAN_PORT=str(tls),
        )
        with patch.dict(os.environ, config):
            async with services(lab, port(), port()) as s:
                async with aiohttp.ClientSession() as client:
                    async with client.get(remote, ssl=ctx) as r:
                        assert r.status == 200 and "Campus resources" in await r.text()
                    for path in [
                        "/control/live",
                        "/control/run",
                        "/gateway/metrics",
                        "/api/metrics",
                        "/ui/board.js",
                    ]:
                        async with client.get(remote + path, ssl=ctx) as r:
                            assert r.status == 404
                    async with client.post(
                        s.desk + "/control/run",
                        json={"action": "burst"},
                        headers={"Origin": remote},
                    ) as r:
                        assert r.status == 403
                    print(
                        "PASS TLS certificate validation and portal/control separation",
                        flush=True,
                    )
                await s.trial.command(dict(action="threshold", threshold=1))
                await asyncio.to_thread(run_clients, s.origin, remote, spki)
                sample = s.live["notice"]["sdk"]
                assert sample.count == 3 and sample.peak == 2 and sample.peer >= 262144
                assert (
                    sample.issued + sample.peer == 3 * 262144
                    and sum(sample.worker_gets) == sample.gets
                )
                assert s.status["notice"]["mode"] == "assisted"
                print(
                    "PASS shared Redis detector, attribution and gateway byte balance",
                    flush=True,
                )


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
