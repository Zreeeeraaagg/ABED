"""Paired browser pilot for the two primary objects. Run independently of verify.py."""

from collections import defaultdict
import json
from math import ceil
import random
from statistics import median
from lab import ROOT, isolated, metrics, events
from playwright.sync_api import sync_playwright, expect

out = ROOT / "reports/day02"
sizes = {"timetable": 22238, "notice": 262144}


def run(url, tmp, browser):
    with (out / "pilot.jsonl").open("w", buffering=1, encoding="utf8") as file:
        for block in range(30):
            order = [
                (rid, mode) for rid in sizes for mode in ("whole", "chunks", "cache")
            ]
            random.Random(5010 + block).shuffle(order)
            for rid, mode in order:
                c = browser.new_context()
                try:
                    p = c.new_page()
                    p.goto(url)
                    p.wait_for_selector("#load:enabled")
                    p.select_option("#resource", rid)
                    p.wait_for_selector("#load:enabled")
                    if mode != "cache":
                        p.select_option("#policy", mode)
                    for arm in (
                        ["cold", "memory", "storage"] if mode == "cache" else [mode]
                    ):
                        if arm == "storage":
                            p.reload()
                            p.wait_for_selector("#load:enabled")
                            p.select_option("#resource", rid)
                            p.wait_for_selector("#load:enabled")
                        before = metrics(url)
                        with p.expect_response(
                            lambda r: r.url.endswith("/v1/events")
                            and r.request.method == "POST"
                        ) as terminal:
                            p.locator("#load").click()
                        expect(p.locator("#open")).to_be_visible()
                        r = terminal.value
                        assert r.ok
                        row = r.request.post_data_json
                        after = metrics(url)
                        hit = arm in ["memory", "storage"]
                        assert row["outcome"] == "ok" and row["rid"] == rid
                        assert row["source"] == ("Local cache" if hit else "Origin")
                        if hit:
                            expect(p.locator("#tier")).to_have_text(
                                "Cache Storage" if arm == "storage" else "Tab memory"
                            )
                        got = after["origin_requests"] - before["origin_requests"]
                        delta = after["origin_bytes"] - before["origin_bytes"]
                        assert delta == row["origin"] == (0 if hit else sizes[rid])
                        assert got == (
                            0
                            if hit
                            else ceil(sizes[rid] / 4096)
                            if mode == "chunks"
                            else 1
                        )
                        print(
                            json.dumps(dict(block=block, arm=arm, gets=got, **row)),
                            file=file,
                        )
                finally:
                    c.close()
    log = events(tmp)
    observed = [e for e in log if e["kind"] == "terminal"]
    assert len(observed) == len({e["request_id"] for e in observed}) == 300
    assert sum(e["origin"] for e in observed) == metrics(url)["origin_bytes"]
    groups = defaultdict(list)
    for row in (out / "pilot.jsonl").read_text().splitlines():
        v = json.loads(row)
        groups[v["rid"], v["arm"]].append(v)
    results = []
    for (rid, arm), rows in sorted(groups.items()):
        times = sorted(e["elapsed_ms"] for e in rows)
        assert len(times) == 30
        results.append(
            dict(
                rid=rid,
                arm=arm,
                blocks=30,
                median_ms=round(median(times), 2),
                p95_ms=round(times[ceil(0.95 * len(times)) - 1], 2),
                origin_bytes_per_load=rows[0]["origin"],
                gets_per_load=rows[0]["gets"],
            )
        )
    (out / "pilot-summary.json").write_text(json.dumps(results, indent=2))
    print("PASS 30 paired blocks, 300 measured loads, all terminal rows accounted for")


if __name__ == "__main__":
    with isolated() as (url, tmp), sync_playwright() as pw:
        browser = pw.chromium.launch()
        run(url, tmp, browser)
        browser.close()
