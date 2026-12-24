"""TLS gateway routing, live owner loss, tracker outage, reconnection and rollback."""

import json
import time
from workers import wait, load, ROOT, sync_playwright, expect, stop
from ops.stack import Stack


def run():
    out = ROOT / "reports/day06"
    out.mkdir(exist_ok=True, parents=True)
    evidence = {}
    with Stack() as s, sync_playwright() as pw:
        u = s.start()
        b = pw.chromium.launch(args=s.args)

        def new(worker, enabled=True):
            p = b.new_page(extra_http_headers={"X-Lab-Route": str(worker)})
            response = p.goto(u)
            assert p.evaluate("window.isSecureContext")
            assert int(response.headers["x-abed-worker"]) == worker
            if enabled:
                p.check("#share")
                expect(p.locator("#sharing")).to_contain_text("Connected")
                p.select_option("#policy", "manual")
            return p

        seed = new(0)
        load(seed, "Origin")
        wait(lambda: s.read()["holders"] == 1)
        p = new(1)
        before = s.read("/gateway/metrics")
        assert before["socket_enrollments"] == [1, 1], before
        load(p, "Peer")
        assert s.read("/gateway/metrics") == before
        evidence["cross_worker"] = dict(
            https=True, from_worker=0, to_worker=1, peer=22238, extra_origin=0
        )
        p.uncheck("#share")
        wait(lambda: s.read()["sessions"] == 1)
        p.context.close()
        old, proc = s.workers[0]
        stop(proc)
        seed.context.close()
        time.sleep(16)
        assert s.read()["holders"] == 0
        diverted = b.new_page(extra_http_headers={"X-Lab-Route": "0"})
        assert diverted.goto(u).headers["x-abed-worker"] == "1"
        diverted.check("#share")
        expect(diverted.locator("#sharing")).to_contain_text("Connected")
        diverted.uncheck("#share")
        diverted.context.close()
        wait(lambda: s.read()["sessions"] == 0)
        evidence["reroute"] = "GET, enrollment POST and WebSocket used surviving worker"
        p = new(1)
        load(p, "Origin")
        p.uncheck("#share")
        wait(lambda: s.read()["sessions"] == 0)
        p.context.close()
        evidence["owner_loss"] = "stale holder expired and cold request used origin"
        s.worker(int(old.rsplit(":", 1)[1]))
        p = new(1)
        stop(s.server)
        load(p, "Origin")
        assert s.read("/gateway/metrics")["bytes"] == 3 * 22238
        evidence["redis_loss"] = "verified HTTP"
        p.context.close()
        s.redis()
        wait(lambda: s.read()["ready"])
        # Wait for both restored workers to pass the gateway retry interval.
        time.sleep(3.1)
        seed = new(0)
        load(seed, "Origin")
        wait(lambda: s.read()["holders"] == 1)
        p = new(1)
        load(p, "Peer")
        evidence["restored"] = "peer"
        before = s.read("/gateway/metrics")
        p.select_option("#policy", "whole")
        load(p, "Origin")
        after = s.read("/gateway/metrics")
        assert (
            after["bytes"] - before["bytes"] == 22238
            and after["gets"] - before["gets"] == 1
        )
        evidence["rollback"] = "whole GET succeeded with live holders"
        for page in [p, seed]:
            page.uncheck("#share")
        wait(lambda: s.read()["sessions"] == 0 and s.read()["busy"] == 0)
        evidence["after"] = s.read()
        b.close()
    (out / "gateway.json").write_text(json.dumps(evidence, indent=2))
    print("PASS pinned HTTPS, owner loss, Redis loss, restoration and rollback")


if __name__ == "__main__":
    run()
