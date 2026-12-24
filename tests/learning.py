"""In-browser saturation, failure attribution, telemetry deduplication and display."""

from workers import Lab, ROOT, get, wait, sync_playwright, client, load, expect
from sweep import init
import json

out = ROOT / "reports/day05"
out.mkdir(exist_ok=True, parents=True)
with Lab() as lab, sync_playwright() as w:
    url, _ = lab.worker()
    b = w.chromium.launch()
    s1 = client(b, url)
    load(s1, "Origin")
    s2 = client(b, url)
    s2.select_option("#policy", "whole")
    load(s2, "Origin")
    wait(lambda: get(url)["holders"] == 2)
    p = b.new_page()
    p.goto(url)
    p.evaluate(init, "timetable")
    # Only the reservation race is injected. The alternate still uses the signed WebRTC path.
    p.evaluate("""()=>{
       const real=fetch;
       window.once=true;
       window.fetch=(url,opts)=>{
          if(url==="/v1/reservations"&&window.once){
             window.once=false;
             return Promise.resolve(Response.json({detail:"saturated"},{status:409}));
          }
          return real(url,opts);
       };
    }""")
    conflict = p.evaluate("""async()=>{
      const r=await sdk.load('timetable',{manual:true,consent:true,parallel:1,trial:{id:'conflict'}});
      return {attempts:r.attempts.map(x=>x.outcome),reliability:sdk.history.get(r.attempts[0].peer).r,event:r.event};
    }""")
    assert (
        conflict["attempts"] == ["conflict", "complete"]
        and conflict["reliability"] == 0.75
        and conflict["event"]["peer"] == 22238
    ), conflict
    p.evaluate("sdk.leave()")
    s2.uncheck("#share")
    wait(lambda: get(url)["holders"] == 1 and get(url)["sessions"] == 1)
    p.reload()
    p.evaluate(init, "timetable")
    s1.evaluate("""()=>{
       const real=RTCDataChannel.prototype.send;
       window.bad=true;
       RTCDataChannel.prototype.send=function(buf){
          if(window.bad && buf instanceof ArrayBuffer)new Uint8Array(buf)[14]^=1;
          return real.call(this,buf);
       }
    }""")
    failed = p.evaluate("""async()=>{
      const r=await sdk.load('timetable',{manual:true,consent:true,parallel:1,credit:1,trial:{id:'rescue'}});
      const a=r.attempts[0];
      return {outcome:a.outcome,duplicate:sdk.history.update(a),r:sdk.history.get(a.peer).r,source:r.event.source};
    }""")
    assert failed == dict(
        outcome="corrupt", duplicate=False, r=0.5625, source="Origin"
    ), failed
    s1.evaluate("window.bad=false")
    p.evaluate("sdk.leave()")
    p.context.close()
    p = client(b, url)
    load(p, "Peer")
    expect(p.locator("#ranking")).to_contain_text("complete")
    expect(p.locator("#reason")).to_contain_text("22238 B")
    p.screenshot(path=out / "inspector.png", full_page=True)
    p.uncheck("#share")
    s1.uncheck("#share")
    wait(lambda: get(url)["sessions"] == 0 and not get(url)["busy"])
    (out / "learning.json").write_text(
        json.dumps(dict(conflict=conflict, rescue=failed), indent=2)
    )
    print(
        "PASS conflict, alternate, failed-peer attribution after HTTP rescue, duplicate suppression, inspector"
    )
    b.close()
