"""Run real channels against an isolated Redis and two independently owned origins."""

import json
import csv
from workers import client, load, get, Lab, ROOT, wait, expect, sync_playwright
from sweep import init, receive
from test_ranges import expected

out = ROOT / "reports/day04"
inject = """()=>{
 const send=RTCDataChannel.prototype.send;
 RTCDataChannel.prototype.send=function(data){
   if(!(data instanceof ArrayBuffer))return send.call(this,data);
   const i=new DataView(data).getUint32(6);
   if(mode==="silence")return;
   if(mode==="prefix" && i===1)new Uint8Array(data)[14]^=1;
   if(mode==="holes" && i!==0 && i!==2)return;
   if(mode==="duplicate" && i===0){
      send.call(this,data);
      setTimeout(()=>{if(this.readyState==="open")send.call(this,data);},25);
      return;
   }
   if(mode==="duplicate" && i===1)send.call(this,data);
   if(mode==="disconnect" && i===1){this.close();return;}
   if(mode==="bad"||mode==="alternate")new Uint8Array(data)[14]^=1;
   return send.call(this,data);
 };
}"""


def main():
    with (
        Lab() as lab,
        sync_playwright() as pw,
        (out / "attempts.jsonl").open("w") as log,
    ):
        url, _ = lab.worker()
        dest, _ = lab.worker()
        b = pw.chromium.launch()
        p = b.new_page()
        p.goto(dest)
        tests = p.evaluate((ROOT / "tests/masks.js").read_text())
        rows = tests.pop("rows")
        assert len(rows) == 64
        version = get(url, "/api/manifest")["version"]
        with (out / "masks.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            for i, row in enumerate(rows):
                spans = expected(i)
                assert row["mask"] == i and row["digest"] == version
                assert (
                    row["origin"]
                    == sum(hi - lo + 1 for lo, hi in spans)
                    == 22238 - row["peer"]
                )
                assert row["requests"] == (
                    "|".join(f"bytes={lo}-{hi}" for lo, hi in spans) if i else "whole"
                )
                writer.writerow(row)
        (out / "takeover.json").write_text(json.dumps(tests, indent=2))
        p.context.close()
        seed = client(b, url)
        load(seed, "Origin")
        seed.evaluate(inject)

        def trial(mode, peer, origin, credit=4, holders=1):
            wait(lambda: get(dest)["holders"] == holders and get(dest)["busy"] == 0)
            seed.evaluate("s=>window.mode=s", mode)
            p = b.new_page()
            p.goto(dest)
            p.evaluate(init, "timetable")
            if mode == "alternate":
                # Sort only the test response so heartbeat timing cannot change the injected fault order.
                p.evaluate(
                    """id=>{
              const real=fetch;
              window.fetch=async (url,opts)=>{
                const result=await real(url,opts);
                if(url!=='/v1/loads')return result;
                const data=await result.json();
                data.peers.sort((a,b)=>Number(a.peer_id===id)-Number(b.peer_id===id));
                return Response.json(data);
              };
            }""",
                    alternate_id,
                )
            before = get(dest)
            ranges = []
            p.on(
                "request",
                lambda r: ranges.append(r.headers.get("range", "whole"))
                if "/v1/objects/" in r.url
                else None,
            )
            result = p.evaluate(receive, credit)
            ev = result["event"]
            print(
                json.dumps(dict(case=mode, ranges=ranges, **result)),
                file=log,
                flush=True,
            )
            print(mode, ev["peer"], ev["origin"], ranges, flush=True)
            assert (ev["peer"], ev["origin"]) == (peer, origin), result
            assert get(dest)["origin_bytes"] - before["origin_bytes"] == origin
            if mode == "prefix":
                assert ranges == ["bytes=4096-22237"]
            if mode == "holes":
                assert ranges == ["bytes=4096-8191", "bytes=12288-22237"]
            if mode == "healthy":
                p.reload()
                load(p, "Local cache")
                assert get(dest)["origin_bytes"] == before["origin_bytes"]
            if mode == "two":
                assert len([x for x in result["attempts"] if x["bytes"]]) == 2
            if mode == "alternate":
                assert len(result["attempts"]) == 3
            p.evaluate("window.sdk?.leave()")
            p.wait_for_timeout(120)
            p.context.close()

        trial("healthy", 22238, 0)
        trial("prefix", 4096, 18142, 1)
        trial("holes", 8192, 14046)
        trial("disconnect", 4096, 18142, 1)
        trial("silence", 0, 22238)
        trial("duplicate", 22238, 0)
        seed.evaluate('window.mode="holes"')
        p = client(b, dest)
        load(p, "Peer + Origin")
        p.screenshot(path=out / "recovery.png", full_page=True)
        p.uncheck("#share")
        p.wait_for_timeout(100)
        p.context.close()
        seed.evaluate('window.mode="silence"')
        p = client(b, dest)
        p.route("**/v1/objects/*", lambda r: r.fulfill(status=503))
        p.click("#load")
        expect(p.locator("#source")).to_have_text("Failed")
        expect(p.locator("#open")).not_to_be_visible()
        expect(p.locator("#load")).to_have_text("Retry download")
        p.unroute("**/v1/objects/*")
        load(p, "Origin")
        p.context.close()
        seed.evaluate('window.mode="healthy"')
        second = client(b, url)
        second.select_option("#policy", "whole")
        load(second, "Origin")
        trial("two", 22238, 0, 4, 2)
        trial("bad", 22238, 0, 4, 2)
        second.evaluate(inject)
        second.evaluate('window.mode="bad"')
        third = b.new_page()
        third.goto(url)
        third.evaluate("""()=>{
      const Real=WebSocket;
      window.WebSocket=class extends Real {
        constructor(...args){super(...args);this.addEventListener('message',e=>{
          const m=JSON.parse(e.data);
          if(m.type==='READY')window.lastPeer=m.peer_id;
        });}
      };
    }""")
        third.check("#share")
        expect(third.locator("#sharing")).to_contain_text("Connected")
        alternate_id = third.evaluate("window.lastPeer")
        third.select_option("#policy", "whole")
        load(third, "Origin")
        trial("alternate", 22238, 0, 4, 3)
        for page in (seed, second, third):
            page.uncheck("#share")
        wait(lambda: get(dest)["sessions"] == 0)
        third.context.close()
        wait(lambda: get(dest)["holders"] == 0)
        trial("none", 0, 22238, 4, 0)
        seed.context.close()
        second.context.close()
        wait(lambda: get(dest)["sessions"] == 0 and get(dest)["busy"] == 0)
        b.close()
        print(
            "PASS masks, faults, late hash, dual failure, retry, two senders and cleanup"
        )


if __name__ == "__main__":
    main()
