import sys
import json
import time
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labstack import Lab, ROOT, get, stop, wait
from playwright.sync_api import sync_playwright, expect

out = ROOT / "reports/day03"
out.mkdir(parents=True, exist_ok=True)


def client(b, url):
    p = b.new_page()
    p.goto(url)
    p.locator("#share").check()
    expect(p.locator("#sharing")).to_contain_text("Connected")
    p.select_option("#policy", "manual")
    return p


def load(p, expected):
    p.click("#load")
    expect(p.locator("#source")).to_have_text(expected, timeout=10000)
    expect(p.locator("#open")).to_be_visible()


def main():
    with Lab() as lab, sync_playwright() as w, (out / "workers.jsonl").open("w") as log:

        def record(**data):
            print(json.dumps(data), file=log, flush=True)
            print(data, flush=True)

        a, proc = lab.worker()
        b, _ = lab.worker()
        browser = w.chromium.launch()
        seed = client(browser, a)
        load(seed, "Origin")
        wait(lambda: get(b)["holders"] == 1)
        for idle in [2.2, 6, 17, 35, 60] * int(os.getenv("REPEATS", "3")):
            time.sleep(idle)
            before = get(b)["origin_bytes"]
            p = client(browser, b)
            load(p, "Peer")
            assert get(b)["origin_bytes"] == before and get(a)["origin_requests"] >= 1
            p.uncheck("#share")
            wait(lambda: get(b)["sessions"] == 1)
            p.context.close()
            wait(lambda: get(b)["holders"] == 1 and get(b)["busy"] == 0)
            record(
                idle_s=idle, source="Peer", extra_bytes=get(b)["origin_bytes"] - before
            )
        stop(proc)
        seed.context.close()
        time.sleep(16)
        assert get(b)["holders"] == 0
        p = client(browser, b)
        load(p, "Origin")
        p.context.close()
        a, _ = lab.worker(int(a.split(":")[-1]))
        record(worker_restart=get(a)["ready"], stale_holders=0)
        p = client(browser, b)
        stop(lab.server)
        load(p, "Origin")
        p.context.close()
        record(redis_offline="Origin")
        lab.redis()
        wait(lambda: get(a)["ready"] and get(b)["ready"])
        seed = client(browser, a)
        load(seed, "Origin")
        wait(lambda: get(b)["holders"] == 1)
        p = client(browser, b)
        load(p, "Peer")
        record(reconnected="Peer")
        for page in (p, seed):
            page.uncheck("#share")
            page.context.close()
        wait(lambda: get(b)["sessions"] == 0)
        browser.close()


if __name__ == "__main__":
    main()
