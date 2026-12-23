"""Confirm idle delivery and explicit withdrawal without killing a socket."""

from workers import client, get, load, Lab, wait, sync_playwright
import time
import sys

engine = sys.argv[1] if len(sys.argv) > 1 else "chromium"
with Lab() as lab, sync_playwright() as w:
    a, _ = lab.worker()
    b, _ = lab.worker()
    browser = getattr(w, engine).launch()
    seed = client(browser, a)
    load(seed, "Origin")
    wait(lambda: get(b)["holders"] == 1)
    for delay in (2.2, 6, 17):
        time.sleep(delay)
        p = client(browser, b)
        load(p, "Peer")
        p.uncheck("#share")
        wait(lambda: get(b)["sessions"] == 1 and get(a)["busy"] == 0)
        p.context.close()
        assert get(b)["origin_bytes"] == 0 and get(a)["origin_bytes"] == 22238
        print(
            engine,
            delay,
            "verified 22238 B, explicitly withdrawn, zero active slots",
            flush=True,
        )
    seed.uncheck("#share")
    wait(lambda: get(b)["sessions"] == 0)
    seed.context.close()
    browser.close()
