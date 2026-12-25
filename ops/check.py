"""Exercise the real Campus browser flow in a disposable deployment."""

import argparse
import asyncio
import json
import time
from pathlib import Path
from aiohttp import ClientSession
from labstack import Lab, port
from ops.campus import services


async def test(s, args):
    headers = {"Origin": s.desk}
    async with ClientSession(headers=headers) as c:

        async def command(action, **kw):
            async with c.post(
                s.desk + "/control/run", json=dict(action=action, **kw)
            ) as r:
                assert r.status == 200, await r.text()

        begin = time.monotonic()
        i = 0
        async with c.ws_connect(s.desk + "/control/live") as ws:
            while True:
                started = time.monotonic()
                high = args.threshold
                count = args.count
                mode = args.action
                if args.matrix:
                    high, count, mode = [
                        (8, 12, "compare"),
                        (8, 9, "step"),
                        (11, 12, "burst"),
                        (1, 2, "compare"),
                        (5, 10, "burst"),
                        (8, 12, "burst"),
                    ][i % 6]
                await command(mode, count=count, threshold=high, visible=args.visible)
                seen = set()
                active = False
                prior = None
                async with asyncio.timeout(125):
                    while True:
                        state = await ws.receive_json()
                        stage = state["stage"]
                        d = state["detector"]
                        if state["running"]:
                            active = True
                        if not active:
                            continue
                        if prior != (stage, state["arm"]):
                            prior = (stage, state["arm"])
                            if not args.quiet:
                                print(
                                    state["note"],
                                    d.get("active"),
                                    d.get("mode"),
                                    flush=True,
                                )
                            if stage == "boundary" and mode == "step":
                                await command("next")
                        if state["arm"] == "sdk":
                            seen.add((d["active"], d["mode"]))
                        if not state["running"]:
                            break
                assert stage == "complete", (
                    state["note"],
                    state["totals"],
                    state["clients"],
                )
                totals = state["totals"]
                a, b = totals["direct"], totals["sdk"]
                assert (
                    (high, "normal") in seen
                    and (high + 1, "assisted") in seen
                    and (count, "assisted") in seen
                ), seen
                assert d["mode"] == "normal" and d["active"] == 0
                assert d["mode_epoch"] == 2
                assert sum(a["workers"]) == a["gets"] and sum(b["workers"]) == b["gets"]
                assert set(b["allocation"]) <= {"Sender A", "Sender B"}
                assert any(p["bytes"] for c in state["clients"] for p in c["ranking"])
                assert b["peer"] > 0 and b["peer"] == sum(b["allocation"].values())
                assert b["verified"] == b["peak"] == count and b["failed"] == 0
                assert (
                    b["issued"] + b["peer"] == count * 262144
                    and b["seedBytes"] == 524288
                )
                if mode == "compare":
                    assert (
                        a["verified"] == count
                        and a["issued"] == count * 262144
                        and a["peer"] == 0
                    )
                assert not s.jobs and not s.clients and not s.trial.tickets
                i += 1
                result = dict(
                    run=i,
                    mode=mode,
                    count=count,
                    threshold=high,
                    observed=sorted(seen),
                    final_epoch=d["mode_epoch"],
                    totals=totals,
                    elapsed=round(time.monotonic() - started, 2),
                    utc=time.strftime("%FT%TZ", time.gmtime()),
                )
                if args.log:
                    with Path(args.log).open("a", encoding="utf8") as f:
                        print(json.dumps(result), file=f)
                if not args.quiet or i % 20 == 0:
                    print(
                        json.dumps(result) if not args.quiet else f"Passed {i} trials",
                        flush=True,
                    )
                if time.monotonic() - begin >= args.seconds:
                    print(f"Campus PASS · {i} trials", flush=True)
                    break


async def main(args):
    with Lab() as lab:
        async with services(lab, port(), port()) as s:
            await test(s, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--threshold", type=int, default=8)
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument(
        "--action", choices=["compare", "step", "burst"], default="compare"
    )
    parser.add_argument("--visible", action="store_true")
    parser.add_argument("--matrix", action="store_true")
    parser.add_argument("--seconds", type=int, default=0)
    parser.add_argument("--log")
    parser.add_argument("--quiet", action="store_true")
    asyncio.run(main(parser.parse_args()), loop_factory=asyncio.SelectorEventLoop)
