"""Measure ordinary GETs, verify exact output bytes and emit per-load waterfall data."""

from lab import ROOT, isolated, events, metrics
from abed.catalog import Catalog
from bench.fixtures import payload
from playwright.sync_api import sync_playwright
import json
import csv
import platform
import urllib.request

out = ROOT / "reports/day01"


def inspect(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.load(r)


def run():
    out.mkdir(parents=True, exist_ok=True)
    waterfall, comparisons = [], []
    with isolated() as (url, tmp), sync_playwright() as pw:
        cat = Catalog(tmp / "catalog", ROOT / "assets")
        for rid, size in [("sample1m", 1 << 20), ("sample8m", 8 << 20)]:
            cat.publish(rid, payload(size))
        meta = {
            r["rid"]: inspect(url + "/v1/catalog/" + r["rid"])
            for r in inspect(url + "/v1/catalog")
        }
        (out / "manifest.json").write_text(json.dumps(meta, indent=2))
        browser = pw.chromium.launch()
        for rid, m in meta.items():
            for transport in ("whole", "chunks") if m["size"] <= 262144 else ("whole",):
                ctx = browser.new_context(viewport={"width": 1280, "height": 940})
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.goto(url)
                page.wait_for_selector("#load:enabled")
                page.select_option("#resource", rid)
                page.wait_for_function(
                    "v=>document.getElementById('version').textContent===v",
                    arg=m["version"],
                )
                page.select_option("#policy", transport)
                before = metrics(url)
                page.evaluate("performance.clearResourceTimings()")
                page.locator("#load").click()
                page.wait_for_selector("#open:visible", timeout=35000)
                page.wait_for_function("!document.querySelector('#load').disabled")
                after = metrics(url)
                assert page.locator("#source").inner_text() == "Origin"
                assert (page.get_attribute("#open", "download") is None) == (
                    rid == "timetable"
                )
                digest = page.evaluate("""async () => {
                    const response=await fetch(document.getElementById('open').href);
                    const hash=await crypto.subtle.digest("SHA-256",await response.arrayBuffer());
                    return Array.from(new Uint8Array(hash), n=>n.toString(16).padStart(2,'0')).join('')
                }""")
                assert digest == m["version"]
                if rid == "notice" and transport == "whole":
                    with page.expect_download() as download:
                        page.locator("#open").click()
                    assert download.value.path().read_bytes() == payload(262144)
                timing = page.evaluate("""performance.getEntriesByType("resource")
                    .filter(t=>t.name.startsWith(location.origin+'/assets/')||t.name.startsWith(location.origin+'/v1/objects/'))
                    .map(t=>({path:new URL(t.name).pathname,start_ms:t.startTime,end_ms:t.responseEnd,bytes:t.encodedBodySize}))""")
                expected = 1 if transport == "whole" else len(m["chunks"])
                assert (
                    len(timing) == expected
                    and after["origin_requests"] - before["origin_requests"] == expected
                )
                assert (
                    sum(r["bytes"] for r in timing)
                    == m["size"]
                    == after["origin_bytes"] - before["origin_bytes"]
                )
                for _ in range(100):
                    rows = events(tmp)
                    terms = [e for e in rows if e["kind"] == "terminal"]
                    if len(terms) > len(comparisons):
                        break
                    page.wait_for_timeout(20)
                assert len(terms) == len(comparisons) + 1
                terminal = terms[-1]
                assert terminal["outcome"] == "ok" and terminal["origin"] == m["size"]
                associated = [
                    e
                    for e in rows
                    if e["kind"] == "asset"
                    and e["transfer_id"] == terminal["transfer_id"]
                ]
                assert (
                    len(associated) == expected
                    and sum(e["issued"] for e in associated) == m["size"]
                )
                assert all(
                    e["run_id"] == terminal["run_id"]
                    and e["request_id"] == terminal["request_id"]
                    for e in associated
                )
                waterfall.extend(
                    dict(
                        rid=rid,
                        policy=transport,
                        request_id=terminal["request_id"],
                        **r,
                    )
                    for r in timing
                )
                comparisons.append(terminal)
                if rid == "timetable" and transport == "whole":
                    for width, name in [
                        (1280, "desktop"),
                        (390, "mobile"),
                        (320, "narrow"),
                    ]:
                        page.set_viewport_size({"width": width, "height": 940})
                        assert page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        )
                        if width > 320:
                            page.screenshot(path=out / (name + ".png"), full_page=True)
                assert not errors, errors
                print(
                    rid,
                    transport,
                    expected,
                    "GETs",
                    m["size"],
                    "bytes",
                    round(terminal["elapsed_ms"], 1),
                    "ms",
                )
                ctx.close()
        assert len(set(e["run_id"] for e in comparisons)) == len(comparisons)
        (out / "baseline.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in events(tmp))
        )
        with (out / "waterfall.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=waterfall[0].keys())
            writer.writeheader()
            writer.writerows(waterfall)
        (out / "environment.json").write_text(
            json.dumps(
                {
                    "python": platform.python_version(),
                    "chromium": browser.version,
                    "initial_counters": dict(origin_requests=0, origin_bytes=0),
                    "final_counters": metrics(url),
                    "fresh_contexts": len(comparisons),
                },
                indent=2,
            )
        )
        browser.close()


if __name__ == "__main__":
    run()
