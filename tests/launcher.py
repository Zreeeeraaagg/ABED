"""Exercise the ordinary launcher configuration, without TLS pinning or test routes."""

from workers import ROOT, wait, stop, sync_playwright, expect
from ops.stack import Stack
import json


def run():
    with Stack() as s, sync_playwright() as pw:
        url = s.start(tls=False, trial=False)
        b = pw.chromium.launch()
        p = b.new_page(viewport={"width": 390, "height": 820})
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(url)
        assert p.evaluate("isSecureContext")
        p.locator('a[href="/static/demo.html"]').click()
        go = p.locator("#go")
        go.click()
        expect(p.locator("#cache")).to_contain_text("KiB")
        p.click("#stop")
        expect(go).to_have_attribute("data-result", "failed")
        wait(lambda: not s.read()["sessions"] and not s.read()["busy"])
        expect(go).to_be_enabled(timeout=35000)
        start = s.read("/gateway/metrics")
        go.click()
        expect(p.locator("#state")).to_have_text("Mitigation active", timeout=15000)
        expect(p.locator("#state")).to_have_text("Flash · HTTP fallback", timeout=12000)
        expect(go).to_have_attribute("data-result", "pass", timeout=40000)
        expect(p.locator("#done")).to_have_text("27")
        expect(p.locator("#other")).to_have_text("normal")
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        wait(lambda: not s.read()["sessions"] and not s.read()["busy"])
        end = s.read("/gateway/metrics")
        delta = end["bytes"] - start["bytes"]
        assert 2 * 262144 <= delta < 26 * 262144
        assert all(end["socket_enrollments"])
        stop(s.server)
        expect(p.locator("#state")).to_have_text("Tracker offline", timeout=15000)
        expect(go).to_be_disabled()
        s.redis()
        expect(go).to_be_enabled(timeout=20000)
        expect(p.locator("#state")).to_have_text("Normal")
        assert not errors, errors
        b.close()
        dest = ROOT / "reports/day06/launcher.json"
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_text(
            json.dumps(
                dict(
                    origin_bytes=delta,
                    origin_gets=end["gets"] - start["gets"],
                    verified=27,
                    errors=errors,
                    recovered=True,
                ),
                indent=2,
            )
        )
        print(
            "PASS loopback demo, cancellation, restart, phone width, offline guard and reconnect"
        )


if __name__ == "__main__":
    run()
