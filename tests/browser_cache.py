"""Day 2 acceptance on real browser contexts. Pass --engine firefox or webkit for extra coverage."""

import argparse
import json
from pathlib import Path
from lab import ROOT, isolated, metrics, events
from abed.catalog import Catalog
from bench.fixtures import payload
from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
OUT = ROOT / "reports/day02"


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2), encoding="utf8")


def exercise(browser, url, tmp, engine, pw):
    cat = Catalog(tmp / "catalog", ROOT / "assets")
    errors, checks = [], []

    def client():
        if engine == "webkit":
            # The Windows WebKit private context evicts response bodies on navigation.
            from uuid import uuid4

            ctx = pw.webkit.launch_persistent_context(
                str(tmp / uuid4().hex[:6]), viewport={"width": 390, "height": 844}
            )
        else:
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
        p = ctx.new_page()
        p.set_default_timeout(10000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(url)
        expect(p.locator("#load")).to_be_enabled()
        return p

    def choose(p, rid):
        p.select_option("#resource", rid)
        expect(p.locator("#version")).to_have_text(cat.manifest(rid)["version"])
        expect(p.locator("#load")).to_be_enabled()

    def load(p, expected):
        p.locator("#load").click()
        expect(p.locator("#source")).to_have_text(expected, timeout=16000)
        expect(p.locator("#load")).to_be_enabled()
        if expected == "Failed":
            expect(p.locator("#open")).to_be_hidden()
            assert p.get_attribute("#open", "href") is None
        else:
            expect(p.locator("#open")).to_be_visible()
            assert p.evaluate("""async () => {
                const link=document.getElementById("open");
                const b=await (await fetch(link.href)).arrayBuffer();
                const v=await crypto.subtle.digest("SHA-256",b);
                return Array.from(new Uint8Array(v),n=>n.toString(16).padStart(2,'0')).join("")
                    ===document.getElementById("version").textContent;
            }""")

    def passed(case, **details):
        print("PASS", case, flush=True)
        checks.append(dict(case=case, **details))
        save("checks.json", checks)

    def run_js(p, name):
        return p.evaluate((HERE / name).read_text(encoding="utf8"))

    if engine == "webkit":
        private = browser.new_page()
        private.goto(url)
        load(private, "Origin")
        private.reload()
        private.locator("#load").click()
        expect(private.locator("#open")).to_be_visible()
        source = private.locator("#source").inner_text()
        assert source in ["Origin", "Local cache"]
        passed("temporary profile reload stays usable", source=source)
        private.context.close()
    p = client()
    expect(p.locator("#share")).not_to_be_checked()
    load(p, "Origin")
    choose(p, "notice")
    load(p, "Origin")
    assert p.get_attribute("#open", "download") == "notice.bin"
    before = metrics(url)
    choose(p, "timetable")
    load(p, "Local cache")
    p.reload()
    load(p, "Local cache")
    choose(p, "notice")
    load(p, "Local cache")
    assert metrics(url)["origin_bytes"] == before["origin_bytes"]
    passed("2A resource switching, reload, no asset GETs", bytes=before["origin_bytes"])
    p.screenshot(path=OUT / "ui.png", full_page=True)

    # Inject an equal-length but wrong stored body so length checks alone cannot pass.
    p.evaluate("""async () => {
        const {CACHE_NAME,cacheKey}=await import("/static/sdk/cache.js");
        const m=await (await fetch("/v1/catalog/timetable")).json();
        await (await caches.open(CACHE_NAME)).put(cacheKey(m),new Response(new Uint8Array(m.size)));
    }""")
    p.reload()
    load(p, "Origin")
    assert metrics(url)["origin_bytes"] - before["origin_bytes"] == 22238
    p.reload()
    load(p, "Local cache")
    passed("2B damaged persistent copy evicted, repaired and reloaded")
    p.context.close()

    p = client()
    p.evaluate(
        """() => { Cache.prototype.put=async()=>{throw new DOMException("full","QuotaExceededError")}; }"""
    )
    load(p, "Origin")
    expect(p.locator("#detail")).to_contain_text("Memory only")
    before = metrics(url)
    load(p, "Local cache")
    assert metrics(url)["origin_bytes"] == before["origin_bytes"]
    passed("quota failure preserves a verified memory copy")
    p.context.close()

    p = client()
    p.evaluate(
        """() => {Object.defineProperty(window,"caches",{get:()=>{throw Error("denied")}})}"""
    )
    load(p, "Origin")
    load(p, "Local cache")
    passed("denied storage falls back to memory")
    p.context.close()

    p = client()
    p.evaluate("""() => { Cache.prototype.put=()=>new Promise(()=>{}); }""")
    load(p, "Origin")
    expect(p.locator("#detail")).to_contain_text("Memory only")
    load(p, "Local cache")
    p.locator("#release").click()
    expect(p.locator("#retained")).to_have_text("0 B")
    expect(p.locator("#open")).to_be_hidden()
    passed("stalled storage cannot block a valid file indefinitely")
    p.context.close()

    p = client()
    p.route("**/v1/objects/*", lambda r: r.fulfill(status=200, body=bytes(22238)))
    load(p, "Failed")
    expect(p.locator("#detail")).to_contain_text("corrupt")
    p.unroute("**/v1/objects/*")
    p.route("**/v1/objects/*", lambda r: r.fulfill(status=503))
    load(p, "Failed")
    p.unroute("**/v1/objects/*")
    p.route("**/v1/objects/*", lambda r: r.fulfill(status=200, body=bytes(22239)))
    load(p, "Failed")
    assert not p.evaluate("""async () => (await caches.keys()).length &&
        (await (await caches.open("abed-public-v2")).keys()).length > 0""")
    passed("bad digest, origin unavailable and oversized response fail closed")
    p.context.close()

    p = client()
    rtc = p.evaluate("typeof RTCPeerConnection === 'function'")
    if rtc:
        p.locator("#share").check()
        expect(p.locator("#sharing")).to_contain_text("Connected")
    # Keep the real chunk hashes and URLs, but replace the whole-file digest inside the verifier.
    p.evaluate("""() => {
        const original=crypto.subtle.digest.bind(crypto.subtle);
        crypto.subtle.digest=async (name,data)=>data.byteLength===22238 ? new ArrayBuffer(32) : original(name,data);
    }""")
    load(p, "Failed")
    expect(p.locator("#detail")).to_contain_text("Final verification failed")
    assert metrics(url)["holders"] == 0
    assert (
        p.evaluate(
            """async () => (await (await caches.open("abed-public-v2")).keys()).length"""
        )
        == 0
    )
    passed("final hash mismatch blocks opening, persistence and advertisement")
    p.context.close()

    p = client()
    p.evaluate("""() => {
        const f=window.fetch.bind(window);
        window.fetch=async (url,opts) => {
            if(String(url).startsWith("/v1/objects/") && !window.gateStarted){
                window.gateStarted=true;
                await new Promise(r=>window.unblock=r);
            }
            return f(url,opts);
        };
        const revoke=URL.revokeObjectURL.bind(URL);
        window.revoked=[];
        URL.revokeObjectURL=url=>{window.revoked.push(url);revoke(url);};
    }""")
    p.locator("#load").click()
    p.wait_for_function("window.gateStarted")
    choose(p, "notice")
    load(p, "Origin")
    old = p.get_attribute("#open", "href")
    p.evaluate("window.unblock()")
    p.wait_for_timeout(120)
    assert p.get_attribute("#open", "href") == old
    expect(p.locator("#history")).to_contain_text("canceled")
    choose(p, "timetable")
    assert p.evaluate("url=>window.revoked.includes(url)", old)
    load(p, "Origin")
    passed("canceled view cannot replace the selection, previous object URL revoked")
    p.context.close()

    p = client()
    choose(p, "notice")
    load(p, "Origin")
    original = p.inner_text("#version")
    new = cat.publish("notice", payload(262143) + bytes([payload(262144)[-1] ^ 1]))
    assert original != new.version
    load(p, "Origin")
    expect(p.locator("#version")).to_have_text(new.version)
    load(p, "Local cache")
    passed(
        "version rollover ignores the prior cache key", old=original, new=new.version
    )
    p.context.close()
    cat.publish("notice", payload(262144))

    p = client()
    races = run_js(p, "commit_races.js")
    assert [
        races[k] for k in ("trials", "accepted", "stale", "corrupt", "finalMatches")
    ] == [720, 4320, 2160, 1080, 720]
    save("races.json", races)
    passed(
        "2C actual SDK rejected stale completions, duplicate and damaged chunks",
        matches=720,
    )
    p.context.close()

    p = client()
    old = metrics(url)
    group = run_js(p, "coalescing.js")
    assert metrics(url)["origin_requests"] - old["origin_requests"] == 3
    save("coalescing.json", group)
    ids = {e["request_id"] for e in group["terminals"]}
    for _ in range(100):
        terminals = [
            e for e in events(tmp) if e["kind"] == "terminal" and e["request_id"] in ids
        ]
        if len(terminals) == 38:
            break
        p.wait_for_timeout(30)
    assert len(terminals) == 38, len(terminals)
    assert sum(r["origin"] for r in terminals) == 3 * 262144
    passed(
        "2D 38 logical loads, 32-way sharing, cancel one or all, deadline, retry",
        requests=3,
    )
    p.context.close()

    p = client()
    if rtc:
        p.locator("#share").check()
        expect(p.locator("#sharing")).to_contain_text("Connected")
        load(p, "Origin")
        p.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===1)"
        )
        p.locator("#release").click()
        p.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===0)"
        )
        expect(p.locator("#entries")).to_have_text("0 / 2")
        expect(p.locator("#open")).to_be_hidden()
        load(p, "Local cache")
        p.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===1)"
        )
        p.locator("#share").uncheck()
        p.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===0)"
        )
        load(p, "Local cache")
        passed("consent withdrawal removes holder and preserves local file")
    else:
        expect(p.locator("#share")).to_be_disabled()
        expect(p.locator("#share")).not_to_be_checked()
        expect(p.locator("#sharing")).to_contain_text("WebRTC unavailable")
        load(p, "Origin")
        load(p, "Local cache")
        passed("WebRTC unavailable, HTTP and local cache remain usable")
    p.context.close()

    p = client()
    cat.publish("sample8m", payload(8 << 20))
    cat.publish("notice", bytes(8 << 20))
    memory = run_js(p, "memory.js")
    save("memory.json", memory)
    passed(
        "two distinct 8 MiB objects, LRU replacement and memory release",
        peak=memory["afterClear"]["peakBytes"],
        transient=memory["afterClear"]["peakBuffers"],
    )
    p.context.close()
    cat.publish("notice", payload(262144))
    p = client()
    for rid in ["notice", "timetable"]:
        choose(p, rid)
        load(p, "Origin")
    p.wait_for_timeout(200)
    p.context.close()
    assert not errors, errors
    rows = events(tmp)
    assert metrics(url)["log_errors"] == 0
    (OUT / "cache.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    save(
        "summary.json",
        dict(
            engine=engine,
            version=browser.version,
            checks=len(checks),
            page_errors=errors,
            metrics=metrics(url),
            terminal_events=sum(e["kind"] == "terminal" for e in rows),
        ),
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument(
        "--engine", default="chromium", choices=("chromium", "firefox", "webkit")
    )
    engine = args.parse_args().engine
    if engine != "chromium":
        OUT = OUT / engine
    OUT.mkdir(parents=True, exist_ok=True)
    with isolated() as (url, tmp), sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        exercise(browser, url, tmp, engine, pw)
        browser.close()
