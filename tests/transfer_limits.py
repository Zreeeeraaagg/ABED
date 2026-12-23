"""Slow transfers cross a lease boundary. Use a fresh receiver for every check."""

import json
from workers import Lab, ROOT, wait, get, sync_playwright
from sweep import init, receive

from abed.catalog import Catalog
from bench.fixtures import payload
from pathlib import Path


def main():
    out = ROOT / "reports/day04/limits.jsonl"
    with Lab() as lab, sync_playwright() as w, out.open("w") as file:
        url, _ = lab.worker()
        Catalog(Path(lab.temp.name) / "catalog", ROOT / "assets").publish(
            "sample8m", payload(8 << 20)
        )
        b = w.chromium.launch()
        for rid, n, delay in [
            ("notice", 262144, 130),
            ("notice", 262144, 190),
            ("sample8m", 8388608, 0),
        ]:
            seed = b.new_page()
            seed.goto(url)
            seed.evaluate(init, rid)
            seed.evaluate("async ()=>{await sdk.load(m.rid)}")
            wait(lambda: get(url)["holders"] == 1)
            seed.evaluate(
                """d=>{
          const send=RTCDataChannel.prototype.send;
          RTCDataChannel.prototype.send=function(data){
            if(d && data instanceof ArrayBuffer)return setTimeout(()=>{if(this.readyState==='open')send.call(this,data);},d);
            return send.call(this,data);
          };
        }""",
                delay,
            )
            p = b.new_page()
            p.goto(url)
            p.evaluate(init, rid)
            renewals = []
            p.on(
                "response",
                lambda r: renewals.append(r.status)
                if r.url.endswith("/renew")
                else None,
            )
            res = p.evaluate(receive, 1 if delay else 4)
            if delay == 190:
                assert (
                    0 < res["event"]["peer"] < n
                    and res["event"]["origin"] + res["event"]["peer"] == n
                )
            else:
                assert res["event"]["peer"] == n and res["event"]["origin"] == 0, res[
                    "event"
                ]
            if delay:
                assert res["event"]["elapsed_ms"] > 8000 and renewals.count(200) >= 2
            wait(lambda: not get(url)["busy"])
            print(rid, res["event"]["elapsed_ms"], renewals, flush=True)
            print(
                json.dumps(
                    dict(rid=rid, delay=delay, event=res["event"], renewals=renewals)
                ),
                file=file,
                flush=True,
            )
            p.evaluate("sdk.leave()")
            p.context.close()
            wait(lambda: get(url)["sessions"] == 1)
            p = b.new_page()
            p.goto(url)
            p.evaluate(init, rid)
            result = p.evaluate("""async ()=>{
          const controller=new AbortController();
          try{await sdk.load(m.rid,{manual:true,consent:true,credit:1,progress:()=>controller.abort(),signal:controller.signal});}
          catch(err){return err.name;}
        }""")
            assert result == "AbortError"
            p.wait_for_function(
                "!sdk.diagnostics().activeBuffers && !sdk.diagnostics().transfers"
            )
            wait(lambda: get(url)["busy"] == 0 and get(url)["holders"] == 1)
            assert not p.evaluate("sdk.diagnostics().activeBuffers")
            print(
                json.dumps(dict(canceled=rid, busy=0, buffers=0)), file=file, flush=True
            )
            p.evaluate("sdk.leave()")
            seed.evaluate("sdk.leave()")
            wait(lambda: get(url)["sessions"] == 0)
            p.context.close()
            seed.context.close()
        b.close()


if __name__ == "__main__":
    main()
