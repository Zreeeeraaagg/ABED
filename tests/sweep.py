"""Live paired channel pilot. Fresh receiving context for each cell."""

import json
import csv
from workers import Lab, get, ROOT, wait, sync_playwright

out = ROOT / "reports/day04"
init = """async rid=>{
 const {Delivery,manifestFor}=await import('/static/sdk/client.js');
 window.sdk=new Delivery();
 window.m=await manifestFor(rid);
 await sdk.join(m);
}"""
receive = """async credit=>{
 const {event,attempts}=await sdk.load(m.rid,{manual:true,selector:"first",consent:true,credit});
 return {event,attempts,chunk:m.chunk_size,hash:m.chunks[0]};
}"""


def run():
    with (
        sync_playwright() as w,
        (out / "sweep.csv").open("w", newline="") as f,
        (out / "sweep.jsonl").open("w") as log,
    ):
        b = w.chromium.launch()
        writer = csv.writer(f)
        writer.writerow(
            [
                "chunk_bytes",
                "credit",
                "delay_ms",
                "elapsed_ms",
                "peak",
                "peer",
                "origin",
                "chunk0_sha256",
            ]
        )
        for chunk in [4096, 8192]:
            with Lab() as lab:
                lab.env["ABED_CHUNK"] = str(chunk)
                url, _ = lab.worker()
                seed = b.new_page()
                seed.goto(url)
                seed.evaluate(init, "notice")
                seed.evaluate("""async ()=>{
              await sdk.load(m.rid);
              const send=RTCDataChannel.prototype.send;
              RTCDataChannel.prototype.send=function(data){
                if(window.delay && data instanceof ArrayBuffer)
                  return setTimeout(()=>{if(this.readyState==="open")send.call(this,data);},delay);
                return send.call(this,data);
              };
            }""")
                wait(lambda: get(url)["holders"] == 1)
                for delay in [0, 20, 80]:
                    seed.evaluate("d=>window.delay=d", delay)
                    for credit in [1, 4, 8]:
                        p = b.new_page()
                        p.goto(url)
                        p.evaluate(init, "notice")
                        result = p.evaluate(receive, credit)
                        print(
                            json.dumps(dict(delay=delay, credit=credit, **result)),
                            file=log,
                            flush=True,
                        )
                        ev = result["event"]
                        assert (
                            ev["peer"] == 262144
                            and not ev["origin"]
                            and result["chunk"] == chunk
                        ), result
                        peak = result["attempts"][0]["peak"]
                        assert peak == credit
                        writer.writerow(
                            [
                                chunk,
                                credit,
                                delay,
                                round(ev["elapsed_ms"], 2),
                                peak,
                                ev["peer"],
                                0,
                                result["hash"],
                            ]
                        )
                        f.flush()
                        p.context.close()
                        wait(lambda: get(url)["holders"] == 1 and not get(url)["busy"])
                        print(chunk, delay, credit, ev["elapsed_ms"], flush=True)
                seed.context.close()
        b.close()


if __name__ == "__main__":
    run()
