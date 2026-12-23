"""Run against a running, otherwise idle ABED demo. Install Playwright and Chromium first."""

import argparse

from playwright.sync_api import expect, sync_playwright


def run(url, cert_spki=None):
    with sync_playwright() as pw:
        args = (
            ["--ignore-certificate-errors-spki-list=" + cert_spki] if cert_spki else []
        )
        browser = pw.chromium.launch(args=args)

        def new_client():
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            page.goto(url)
            expect(page.locator("#load")).to_be_enabled()
            page.locator("#share").check()
            expect(page.locator("#sharing")).to_contain_text("Connected")
            page.locator("#policy").select_option("legacy")
            return page

        def load(page, source):
            page.locator("#load").click()
            expect(page.locator("#source")).to_have_text(source, timeout=22000)
            expect(page.locator("#open")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print(source, page.locator("#detail").inner_text())

        def count(page):
            return page.evaluate(
                "fetch('/api/metrics').then(r => r.json()).then(m => m.origin_bytes)"
            )

        seed = new_client()
        size = seed.evaluate(
            "fetch('/api/manifest').then(r => r.json()).then(m => m.size)"
        )
        before = count(seed)
        load(seed, "Origin")
        assert count(seed) - before == size
        seed.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===1)"
        )
        receiver = new_client()
        before = count(seed)
        load(receiver, "Peer")
        assert count(seed) == before
        receiver.reload()
        load(receiver, "Local cache")
        assert count(seed) == before
        receiver.context.close()

        # Damage the second outgoing chunk to exercise verified-prefix recovery.
        seed.evaluate("""() => {
          const send = RTCDataChannel.prototype.send;
          let count = 0;
          RTCDataChannel.prototype.send = function (data) {
            if (data instanceof ArrayBuffer && ++count === 2) data = new Uint8Array(data.byteLength).buffer;
            return send.call(this, data);
          };
        }""")
        recovery = new_client()
        load(recovery, "Peer + Origin")
        assert count(seed) - before == size - 4096
        recovery.context.close()
        # Close the seed tab just as it receives the second chunk request.
        seed.expose_function("closeSeed", lambda: seed.close())
        seed.evaluate("""() => {
          const send = RTCDataChannel.prototype.send;
          let count = 0;
          RTCDataChannel.prototype.send = function (data) {
            if (data instanceof ArrayBuffer && ++count === 2) { window.closeSeed(); return; }
            return send.call(this, data);
          };
        }""")
        disconnected = new_client()
        before = count(disconnected)
        load(disconnected, "Peer + Origin")
        assert count(disconnected) - before == size - 4096
        disconnected.context.close()
        seed.context.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8031")
    parser.add_argument(
        "--cert-spki", help="Optional test-process trust pin for the demo server"
    )
    opts = parser.parse_args()
    run(opts.url, opts.cert_spki)
