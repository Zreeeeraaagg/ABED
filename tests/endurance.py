"""Repeated real bursts plus long-held WebRTC signaling across session renewal."""

import argparse
import json
import time
from datetime import datetime, timezone
from workers import ROOT, sync_playwright, expect, wait
from ops.stack import Stack


def audit(s, count):
    events = s.ledger()
    rows = [e for e in events if e["kind"] == "terminal"]
    assets = [e for e in events if e["kind"] == "asset"]
    assert len(rows) == 28 * count + 1 and len({x["request_id"] for x in rows}) == len(
        rows
    )
    assert all(x["outcome"] == "ok" for x in rows)
    assert (
        sum(r["origin"] for r in rows)
        == sum(a["issued"] for a in assets)
        == s.read("/gateway/metrics")["bytes"]
    )
    return rows, assets


def main(seconds):
    out = ROOT / "reports/day06"
    out.mkdir(exist_ok=True, parents=True)
    path = out / (
        "endurance-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + ".jsonl"
    )
    with Stack() as s, sync_playwright() as w, path.open("w") as log:
        url = s.start()
        browser = w.chromium.launch(args=s.args)
        p = browser.new_page(viewport={"width": 1280, "height": 900})
        holder = browser.new_page()
        errors = []
        for page in [p, holder]:
            page.on("pageerror", lambda exc: errors.append(str(exc)))
        holder.goto(url)
        holder.evaluate("""async ()=>{
          const {Delivery,manifestFor}=await import('/static/sdk/client.js');
          window.seed=new Delivery();
          await seed.join(await manifestFor('timetable'));
          await seed.load('timetable');
        }""")
        p.goto(url + "/static/demo.html")
        cdp = p.context.new_cdp_session(p)
        t = time.monotonic()
        epoch = holder.evaluate("seed.sessionId")
        rotations = 0
        count = 0
        while time.monotonic() - t < seconds:
            started = time.monotonic()
            expect(p.locator("#go")).to_be_enabled(timeout=48000)
            p.click("#go")
            expect(p.locator("#go")).to_have_attribute(
                "data-result", "pass", timeout=70000
            )
            assert p.locator("#done").inner_text() == "27"
            assert p.locator("#other").inner_text() == "normal"
            wait(
                lambda: s.read()["holders"] == 1
                and s.read()["busy"] == 0
                and s.read()["sessions"] == 1,
                20,
            )
            current = holder.evaluate("seed.sessionId")
            if current != epoch:
                rotations += 1
                epoch = current
            result = p.evaluate(
                """async id=>{
              const {Delivery,manifestFor}=await import('/static/sdk/client.js');
              const client=new Delivery();
              try {
                await client.join(await manifestFor("timetable"));
                const r=await client.load('timetable',{trial:{id},manual:true,consent:true});
                return r.event;
              }finally{client.leave();}
            }""",
                f"check-{count}",
            )
            assert (
                result["outcome"] == "ok" and result["peer"] + result["origin"] == 22238
            )
            wait(lambda: s.read()["sessions"] == 1 and not s.read()["busy"])
            cdp.send("HeapProfiler.collectGarbage")
            count += 1
            row = dict(
                cycle=count,
                elapsed_s=round(time.monotonic() - t, 3),
                rotations=rotations,
                peer=p.locator("#peer").inner_text(),
                timetable=result["source"],
                heap=cdp.send("Runtime.getHeapUsage")["usedSize"],
                **cdp.send("Memory.getDOMCounters"),
                **s.read("/gateway/metrics"),
                errors=len(errors),
            )
            row["trigger"] = p.locator("#trigger").inner_text()
            row["verified"] = int(p.locator("#done").inner_text())
            assert row["trigger"].startswith("Flash detected")
            if count == 1 or count % 10 == 0:
                wait(
                    lambda: sum(e["kind"] == "terminal" for e in s.ledger())
                    >= 28 * count + 1,
                    5,
                )
                rows, assets = audit(s, count)
                row.update(reconciled=len(rows), charged=len(assets))
            print(json.dumps(row), file=log, flush=True)
            assert not errors and row["queue"] == 0, errors
            if count == 1 or count % 10 == 0:
                print(row, flush=True)
            # Allow the quiet timetable observation to age out before the next cycle.
            if time.monotonic() - t < seconds:
                time.sleep(
                    max(
                        0,
                        min(
                            seconds - time.monotonic() + t,
                            52 - time.monotonic() + started,
                        ),
                    )
                )
        holder.evaluate("seed.leave()")
        wait(lambda: not s.read()["sessions"] and not s.read()["busy"])
        browser.close()
        wait(
            lambda: sum(e["kind"] == "terminal" for e in s.ledger()) >= 28 * count + 1,
            5,
        )
        rows, assets = audit(s, count)
        elapsed = time.monotonic() - t
        assert rotations >= int(elapsed // 3600), (rotations, elapsed)
        records = list(map(json.loads, path.read_text().splitlines()))
        summary = dict(
            seconds=elapsed,
            cycles=count,
            rotations=rotations,
            requests=len(rows),
            gets=len(assets),
            sources={
                k: sum(r[k] for r in rows)
                for k in ["peer", "origin", "cache", "discarded"]
            },
            residual_sessions=s.read()["sessions"],
            errors=len(errors),
            ranges={
                k: [min(r[k] for r in records), max(r[k] for r in records)]
                for k in ["heap", "documents", "nodes", "jsEventListeners"]
            },
        )
        path.with_suffix(".json").write_text(json.dumps(summary, indent=2))
        print("PASS", summary, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, required=True)
    args = parser.parse_args()
    assert args.seconds > 0
    main(args.seconds)
