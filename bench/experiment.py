"""Schedule real browser calls on the original clock, one private cluster per arm."""

from collections import defaultdict, Counter
from hashlib import sha256
from datetime import datetime, timezone
import argparse
import asyncio
import csv
import json
import time
import platform
import sys
import random
from playwright.async_api import async_playwright
from labstack import ROOT
from ops.stack import Stack
from bench.run import loads
from bench.selector import LANE, leave

OUT = ROOT / "reports/day06"
PLAN = ROOT / "bench/day06-arrivals.csv"
FROZEN = ROOT / "bench/frozen.json"
PROFILES = [
    "smoke",
    "confirm",
    "unpredictable",
    "cold",
    "line-rate",
    "eight",
    "churn",
    "reversal",
]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs():
    files = [
        ROOT / p
        for p in [
            "labstack.py",
            "server.py",
            "requirements-win.lock",
            "requirements-linux.lock",
            "bench/day06-arrivals.csv",
            "bench/frozen.json",
            "assets/timetable.pdf",
        ]
    ]
    for name in ["static", "ops", "abed", "bench"]:
        files.extend(
            f
            for f in (ROOT / name).rglob("*")
            if f.suffix in {".py", ".lua", ".js", ".html", ".css"}
        )
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(set(files))}


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf8")
    tmp.replace(path)


async def setup(browser, url, worker, **args):
    p = await browser.new_page(extra_http_headers={"X-Lab-Route": str(worker)})
    response = await p.goto(url)
    assert int(response.headers["x-abed-worker"]) == worker
    # Keep the same array as the fetch observer when a churned sender rejoins.
    sender = await p.evaluate(
        "opts=>{window.senderOrder=opts.order;return (" + LANE + ")(opts)}", args
    )
    return p, sender


def reconcile(rows, stack, seed_count):
    ledger = stack.ledger()
    assets = [e for e in ledger if e["kind"] == "asset"]
    charges = stack.charges()

    def bag(xs):
        return Counter((e["request_id"], e["issued"], e["status"]) for e in xs)

    if bag(assets) != bag(charges):
        raise ValueError("Gateway and origin disagree")
    events = defaultdict(list)
    for x in ledger:
        if x["kind"] == "terminal":
            events[x["request_id"]].append(x)
    ids = {x["request_id"] for x in rows}
    warm = [x for x in assets if x["request_id"] not in ids]
    assert (
        len(warm) == seed_count
        and sum(x["issued"] for x in warm) == 262144 * seed_count
    )
    assert len(events) == seed_count + sum(r["outcome"] != "missed" for r in rows)
    for r in rows:
        key = r["request_id"]
        charges_for = [x for x in charges if x["request_id"] == key]
        r.update(
            origin_gets=len(charges_for),
            origin_bytes=sum(x["issued"] for x in charges_for),
            queue_ms=sum(x["queue_ms"] for x in charges_for),
        )
        if r["outcome"] == "missed":
            assert not events[key] and not charges_for
            continue
        assert len(events[key]) == 1, key
        e = events[key][0]
        if r["outcome"] == "ok":
            assert (
                e["outcome"] == "ok" and r["version"] == e["version"] and r["verified"]
            )
            assert (
                r["peer"] == e["peer"] and r["origin"] == e["origin"] and not e["cache"]
            )
            assert r["origin"] + r["peer"] == (
                262144 if r["resource"] == "notice" else 22238
            )
            assert r["origin_bytes"] >= r["origin"]
    return {"gateway": charges, "ledger": ledger}


async def arm(pw, stack, rows, profile, selector, target):
    block = int(rows[0]["block"])
    policy = rows[0]["policy"]
    assisted = policy == "frozen"
    count = 8 if profile == "eight" else 4
    seeds_n = 2 if assisted and profile != "cold" else 0
    browser = await pw.chromium.launch(args=stack.args)
    seeds = await asyncio.gather(
        *(setup(browser, stack.origin, i, role="seed") for i in range(seeds_n))
    )
    fast = block % 2

    async def delay(who):
        await asyncio.gather(
            *(
                p.evaluate("ms=>window.delay=ms", 1 if i == who else 8)
                for i, (p, _) in enumerate(seeds)
            )
        )

    await delay(fast)
    order = [k for _, k in seeds]
    lanes = [
        p
        for p, _ in await asyncio.gather(
            *(
                setup(
                    browser,
                    stack.origin,
                    i % 2,
                    role="receiver",
                    order=order,
                    selector=selector,
                    seed=block * 10 + i,
                )
                for i in range(count)
            )
        )
    ]
    assert stack.read()["holders"] == seeds_n
    rng = random.Random(block)
    start = time.monotonic() + 0.3
    epoch = time.time() * 1000 + 300

    async def wait_for(ms):
        await asyncio.sleep(max(0, start + ms / 1000 - time.monotonic()))

    async def change():
        nonlocal fast
        if profile == "reversal":
            await wait_for(45000)
            fast = 1 - fast
            await delay(fast)
        if profile == "unpredictable":
            for k in range(12):
                await wait_for(29900 + k * 2500)
                fast = rng.randrange(2)
                await delay(fast)
        if profile == "churn" and seeds:
            for k in range(6):
                await wait_for(31000 + k * 4800)
                sender = seeds[k % 2][0]
                await sender.evaluate("sdk.leave()")
                await asyncio.sleep(2.2)
                fresh = await sender.evaluate("""async ()=>{
                    const {manifestFor}=await import('/static/sdk/client.js');
                    await sdk.join(await manifestFor("notice"));
                    return sdk.sessionId;
                }""")
                await asyncio.gather(
                    *(
                        p.evaluate("v=>window.senderOrder[v[0]]=v[1]", [k % 2, fresh])
                        for p in lanes
                    )
                )

    phase = asyncio.create_task(change())
    trace = target.with_suffix(".partial")

    async def dispatch(row, k):
        offset = int(row["offset_ms"])
        await wait_for(offset)
        lane = int(row["browser_lane"]) if count == 4 else k % 8
        lag = max(0, (time.monotonic() - start) * 1000 - offset)
        rec = dict(row, lag_ms=lag, lane=lane, fast=fast)
        if lag >= 15000:
            rec.update(outcome="missed", verified=False)
        else:
            opts = dict(
                id=row["request_id"],
                resource=row["resource"],
                policy="auto" if assisted else "whole",
                lag=lag,
            )
            opts["target"] = epoch + offset
            result = await asyncio.wait_for(
                lanes[lane].evaluate(
                    """async v=>{
                const lag=Math.max(v.lag,performance.timeOrigin+performance.now()-v.target);
                if(lag>=15000)return {lag_ms:lag,verified:false,outcome:"missed"};
                return {...await measure({...v,lag}),lag_ms:lag};
            }""",
                    opts,
                ),
                22,
            )
            rec.update(result)
            if "ms" in result:
                rec["ready_ms"] = rec["lag_ms"] + result["ms"]
        with trace.open("a", encoding="utf8") as log:
            print(json.dumps(rec), file=log)
        return rec

    trace.write_text("")
    data = await asyncio.gather(*(dispatch(x, k) for k, x in enumerate(rows)))
    await phase
    await wait_for(100000)
    await asyncio.sleep(0.35)
    await leave(lanes + [p for p, _ in seeds])
    await browser.close()
    for _ in range(60):
        status = stack.read()
        if not status["busy"] and not status["sessions"]:
            break
        await asyncio.sleep(0.1)
    assert not status["busy"] and not status["sessions"] and not status["holders"]
    raw = reconcile(data, stack, seeds_n)
    save(
        target.with_suffix(".audit.json"), dict(**raw, seed_count=seeds_n, after=status)
    )
    with trace.open("w", encoding="utf8") as f:
        f.writelines(json.dumps(r) + "\n" for r in data)
    trace.replace(target)
    print(
        datetime.now(timezone.utc).isoformat(),
        block,
        policy,
        len(data),
        Counter(x["outcome"] for x in data),
        "peer deliveries",
        sum(bool(x.get("peer")) for x in data),
        "GETs",
        sum(x["origin_gets"] for x in data),
        "lag max ms",
        round(max(x["lag_ms"] for x in data)),
        flush=True,
    )


async def run(profile):
    primary = profile == "confirm"
    folder = OUT if primary else OUT / "challenges" / profile
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "events").mkdir(exist_ok=True)
    config = (
        json.loads(FROZEN.read_text()) if profile != "smoke" else {"policy": "probe"}
    )
    if primary:
        frozen = json.loads(FROZEN.with_suffix(".sha256").read_text())
        assert digest(FROZEN) == frozen["sha256"]
        assert digest(PLAN) == config["schedule"]
        for rel, checksum in config["inputs"].items():
            assert digest(ROOT / rel) == checksum, rel
    build = inputs() if FROZEN.exists() else {}
    batch = list(loads(PLAN))
    assert len(batch) == 9300 and sum(x["primary"] == "1" for x in batch) == 7200
    plan = defaultdict(list)
    for r in batch:
        if primary:
            plan[(int(r["block"]), int(r["arm_order"]))].append(r)
        elif r["block"] == "4100":
            block = 5100 + PROFILES.index(profile)
            # Separate paired challenge IDs, same rates as the planned schedule.
            r.update(
                block=str(block),
                pair_id=r["pair_id"].replace("4100", str(block)),
                request_id=r["request_id"].replace("4100", str(block)),
            )
            plan[(block, int(r["arm_order"]))].append(r)
    csv_path = folder / "arrivals.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(batch[0]))
        w.writeheader()
        for group in plan.values():
            w.writerows(group)
    meta = folder / "run.json"
    if meta.exists():
        run_info = json.loads(meta.read_text())
        assert run_info["inputs"] == build and run_info["policy"] == config["policy"], (
            "Changed build. Use a fresh output folder."
        )
    else:
        run_info = dict(
            profile=profile,
            policy=config["policy"],
            started=datetime.now(timezone.utc).isoformat(),
            python=sys.version.split()[0],
            os=platform.system(),
            inputs=build,
            arms=len(plan),
            rate=0 if profile == "line-rate" else 1048576,
            workers=2,
            tls=True,
        )
        save(meta, run_info)
    async with async_playwright() as pw:
        for (block, idx), rows in plan.items():
            assert len(rows) == 155
            target = folder / "events" / f"{block}-{idx}.jsonl"
            if target.exists():
                assert (
                    len(target.read_text().splitlines()) == 155
                    and target.with_suffix(".audit.json").exists()
                )
                continue
            if primary:
                assert build == inputs(), "Build changed during confirmation"
            with Stack() as stack:
                stack.start(rate=run_info["rate"])
                await arm(pw, stack, rows, profile, config["policy"], target)
    run_info.setdefault("finished", datetime.now(timezone.utc).isoformat())
    save(meta, run_info)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--profile", choices=PROFILES, required=True)
    args = p.parse_args()
    asyncio.run(run(args.profile))
