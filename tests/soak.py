"""Long-lived SDK and sender, fresh peer contexts and shared-transfer cancellation.
Run on the isolated local origin only. Metrics are appended and flushed for every cycle.
"""

import argparse
from pathlib import Path
from datetime import datetime, timezone
import json
from time import monotonic, sleep
from lab import ROOT, isolated, metrics, events
from abed.catalog import Catalog
from bench.fixtures import payload
from playwright.sync_api import sync_playwright, expect


def capture(session):
    session.send("HeapProfiler.collectGarbage")
    return dict(
        heap=session.send("Runtime.getHeapUsage")["usedSize"],
        **session.send("Memory.getDOMCounters"),
    )


def start(browser, url):
    p = browser.new_page()
    p.goto(url)
    expect(p.locator("#load")).to_be_enabled()
    return p


def join(p):
    p.select_option(
        "#policy", "legacy" if p.locator('option[value="legacy"]').count() else "manual"
    )
    p.locator("#share").check()
    expect(p.locator("#sharing")).to_contain_text("Connected")


def load(p, source):
    p.locator("#load").click()
    expect(p.locator("#source")).to_have_text(source, timeout=15000)
    expect(p.locator("#open")).to_be_visible()


def confirm(url, gets, size, holders):
    for _ in range(40):
        m = metrics(url)
        if m["holders"] == holders and m["sessions"] == holders:
            break
        sleep(0.1)
    assert m == dict(
        ready=True,
        busy=0,
        holders=holders,
        sessions=holders,
        origin_bytes=size,
        origin_requests=gets,
        log_errors=0,
    ), m
    return m


def run(browser, url, tmp, duration, interval, out):
    cat = Catalog(tmp / "catalog", ROOT / "assets")
    cat.publish("sample8m", payload(8 << 20))
    seed = start(browser, url)
    join(seed)
    load(seed, "Origin")
    tab = start(browser, url)
    tab.evaluate("""async () => {
        const {Delivery}=await import('/static/sdk/client.js');
        window.results=[];
        window.sdk=new Delivery(crypto.randomUUID(),row=>results.push(row));
    }""")
    gc = [p.context.new_cdp_session(p) for p in (seed, tab)]
    size, gets = 22238, 6
    confirm(url, gets, size, 1)
    t0 = monotonic()
    i = 0
    while True:
        tick = monotonic()
        rid = "sample8m" if i % 10 == 0 else "notice"
        count = 8 << 20 if i % 10 == 0 else 262144
        batch = tab.evaluate(
            """async rid => {
            results.length=0;
            const cancel=new AbortController();
            const leader=sdk.load(rid,{policy:'whole', signal:cancel.signal,progress:()=>cancel.abort()})
                .then(()=>false,e=>e.name==="AbortError");
            const rest=Array.from({length:7},()=>sdk.load(rid,{policy:'whole'}));
            const ok=await leader;
            const peers=await Promise.all(rest);
            const hit=await sdk.load(rid);
            return {canceled:ok,completed:peers.length,source:hit.source,
                calls:results.length,unique:new Set(results.map(e=>e.request_id)).size,
                physical:new Set(results.map(e=>e.transfer_id)).size,
                debited:results.reduce((n,r)=>n+r.origin,0),diag:sdk.diagnostics()};
        }""",
            rid,
        )
        assert (
            batch["canceled"]
            and batch["completed"] == 7
            and batch["source"] == "Local cache"
        ), batch
        assert (
            batch["calls"] == batch["unique"] == 9
            and batch["physical"] == 2
            and batch["debited"] == count
        ), batch
        d = batch["diag"]
        assert (
            d["transfers"] == d["manifestReads"] == d["activeBuffers"] == 0
            and d["retainedBytes"] <= 16777216
        )
        size += count
        gets += 1
        receiver = start(browser, url)
        try:
            join(receiver)
            load(receiver, "Peer")
            load(receiver, "Local cache")
            receiver.locator("#share").uncheck()
            receiver.wait_for_timeout(150)
        finally:
            receiver.context.close()
        status = confirm(url, gets, size, 1)
        snapshot = dict(
            cycle=i,
            rid=rid,
            seed=capture(gc[0]),
            sdk=capture(gc[1]),
            batch=batch,
            server=status,
            elapsed=round(monotonic() - t0, 3),
            cycle_ms=round((monotonic() - tick) * 1000, 1),
        )
        print(json.dumps(snapshot), file=out, flush=True)
        if snapshot["elapsed"] >= duration:
            break
        i += 1
        sleep(
            max(0, min(interval - (monotonic() - tick), duration - (monotonic() - t0)))
        )
    seed.locator("#share").uncheck()
    seed.wait_for_timeout(150)
    seed.context.close()
    tab.context.close()
    confirm(url, gets, size, 0)
    expected = (i + 1) * 11 + 1
    for _ in range(30):
        ledger = events(tmp)
        terminal = [e for e in ledger if e["kind"] == "terminal"]
        if len(terminal) == expected:
            break
        sleep(0.1)
    assert (
        len({(e["run_id"], e["request_id"]) for e in terminal})
        == len(terminal)
        == expected
    )
    assert sum(r["origin"] for r in terminal) == size
    summary = f"PASS {i + 1} cycles, {snapshot['elapsed']} s, {expected} terminal rows, {gets} GETs, {size} B, zero residual sessions"

    print(summary)
    Path(out.name).with_suffix(".txt").write_text(summary + "\n", encoding="utf8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--seconds", type=int, default=7200)
    cli.add_argument("--interval", type=float, default=30)
    args = cli.parse_args()
    if args.seconds < 0 or args.interval < 1:
        cli.error(
            "Specify a nonnegative duration and at least one second between cycles"
        )
    root = ROOT / "reports/day02"
    root.mkdir(parents=True, exist_ok=True)
    name = "soak-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".jsonl"
    with (
        (root / name).open("x", encoding="utf-8") as out,
        isolated() as (url, tmp),
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch()
        run(browser, url, tmp, args.seconds, args.interval, out)
        browser.close()
