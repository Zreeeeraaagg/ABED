"""Test boundary payloads, opt-in version isolation, live rollover and user cancellation."""

import json
from lab import ROOT, isolated, metrics
from abed.catalog import Catalog
from bench.fixtures import payload
from playwright.sync_api import sync_playwright, expect


def run():
    with isolated() as (url, tmp), sync_playwright() as pw:
        cat = Catalog(tmp / "catalog", ROOT / "assets")
        browser = pw.chromium.launch()
        out = []

        def tab():
            p = browser.new_page()
            p.goto(url)
            expect(p.locator("#load")).to_be_enabled()
            return p

        p = tab()
        p.evaluate("""async()=>{const {Delivery}=await import('/static/sdk/client.js');
            window.sdk=new Delivery();}""")
        for size in [0, 1, 4096, 4097]:
            m = cat.publish("notice", payload(size))
            before = metrics(url)
            result = p.evaluate("""async()=> {
                const values=[];
                for (const policy of ["whole","chunks","auto"]) {
                    const r=await sdk.load("notice",{policy});
                    values.push([r.blob.size,r.version,r.source]);
                }
                return values;
            }""")
            assert result == [
                [size, m.version, "Origin"],
                [size, m.version, "Origin"],
                [size, m.version, "Local cache"],
            ]
            after = metrics(url)
            assert after["origin_bytes"] - before["origin_bytes"] == 2 * size
            assert after["origin_requests"] - before["origin_requests"] == 1 + len(
                m.chunks
            )
            out.append(dict(boundary=size, checks=result))
        p.context.close()

        # Delay one HTTP body while a fresh version is published and clicked.
        p = tab()
        p.select_option("#resource", "notice")
        expect(p.locator("#version")).to_have_text(m.version)
        p.evaluate("""()=>{
            const f=window.fetch.bind(window);
            window.fetch=async (url,opts)=>{
                const res=await f(url,opts);
                if(!window.waiting && String(url).includes("/v1/objects/")){
                  window.waiting=true;
                  await new Promise(r=>window.proceed=r);
                }
                return res;
            };
        }""")
        p.locator("#load").click()
        p.wait_for_function("window.waiting")
        m2 = cat.publish("notice", bytes(4097))
        p.evaluate("window.proceed()")
        expect(p.locator("#open")).to_be_visible()
        expect(p.locator("#version")).to_have_text(m.version)
        p.locator("#load").click()
        expect(p.locator("#version")).to_have_text(m2.version)
        expect(p.locator("#open")).to_be_visible()
        out.append(dict(pinned=m.version, following=m2.version))
        p.context.close()

        p = tab()
        p.evaluate("""()=>{
            const f=window.fetch.bind(window);
            window.fetch=async (url,opts)=>{
              if(!window.stalled && String(url).includes("/v1/objects/")){
                window.stalled=true;
                await new Promise((resolve,reject)=>opts.signal.addEventListener("abort",()=>reject(opts.signal.reason)));
              }
              return f(url,opts);
            };
        }""")
        p.locator("#load").click()
        p.wait_for_function("window.stalled")
        p.locator("#cancel").click()
        expect(p.locator("#source")).to_have_text("Canceled")
        expect(p.locator("#open")).to_be_hidden()
        p.locator("#load").click()
        expect(p.locator("#open")).to_be_visible()
        with p.expect_download() as report:
            p.locator("#export").click()
        lines = [json.loads(r) for r in report.value.path().read_text().splitlines()]
        assert [e["outcome"] for e in lines] == ["canceled", "ok"]
        out.append(dict(exported=lines))
        p.context.close()

        seed = tab()
        seed.locator("#share").check()
        expect(seed.locator("#sharing")).to_contain_text("Connected")
        seed.locator("#load").click()
        expect(seed.locator("#source")).to_have_text("Origin")
        seed.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===1)"
        )
        receiver = tab()
        receiver.select_option("#resource", "notice")
        expect(receiver.locator("#version")).to_have_text(m2.version)
        receiver.locator("#share").check()
        expect(receiver.locator("#sharing")).to_contain_text("Connected")
        receiver.locator("#load").click()
        expect(receiver.locator("#source")).to_have_text("Origin")
        receiver.wait_for_function(
            "fetch('/api/metrics').then(r=>r.json()).then(m=>m.holders===2)"
        )
        third = tab()
        third.select_option("#resource", "notice")
        expect(third.locator("#version")).to_have_text(m2.version)
        third.locator("#share").check()
        expect(third.locator("#sharing")).to_contain_text("Connected")
        before = metrics(url)
        third.select_option("#policy", "manual")
        third.locator("#load").click()
        expect(third.locator("#source")).to_have_text("Peer")
        assert metrics(url)["origin_bytes"] == before["origin_bytes"]
        out.append(
            dict(other_version="Origin", same_version="Peer", peer_bytes=m2.size)
        )
        for page in [third, receiver, seed]:
            page.locator("#share").uncheck()
            page.context.close()
        browser.close()
        (ROOT / "reports/day02/edges.json").write_text(json.dumps(out, indent=2))
        print(
            "PASS four SDK byte boundaries, live rollover, cancel + export, three-tab version isolation"
        )


if __name__ == "__main__":
    run()
