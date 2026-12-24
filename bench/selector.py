"""Paired real-browser pilot. Each arm learns independently on four lanes."""

import asyncio
import random
import csv
import json
import math
import statistics
import os
from playwright.async_api import async_playwright
from labstack import Lab, ROOT, get

OUT = ROOT / "reports/day05"
LANE = (ROOT / "bench/lane.js").read_text()
POLICIES = ["first", "random", "v1", "probe", "no-explore", "no-series"]


def p95(xs):
    return sorted(xs)[math.ceil(0.95 * len(xs)) - 1]


async def setup(b, url, **args):
    p = await b.new_page()
    p.on(
        "requestfailed",
        lambda r: print("network", r.failure, flush=True)
        if r.failure != "net::ERR_ABORTED"
        else None,
    )
    await p.goto(url)
    key = await p.evaluate(LANE, args)
    return p, key


async def leave(pages):
    await asyncio.gather(*(p.evaluate("sdk.leave()") for p in pages))
    await asyncio.sleep(0.3)
    await asyncio.gather(*(p.context.close() for p in pages))


async def pilot():
    out = OUT / "blocks"
    out.mkdir(exist_ok=True, parents=True)
    with Lab() as lab:
        url, _ = lab.worker()
        async with async_playwright() as w:
            for block in range(3100, 3110):
                path = out / f"{block}.jsonl"
                if path.exists():
                    continue

                rng = random.Random(block)
                patterns = {
                    "stable": [block % 2] * 12,
                    "reversal": [block % 2] * 6 + [1 - block % 2] * 6,
                    "unpredictable": [rng.randrange(2) for _ in range(12)],
                }
                cells = [(pattern, pol) for pattern in patterns for pol in POLICIES]
                rng.shuffle(cells)
                rows = []
                for pattern, pol in cells:
                    b = await w.chromium.launch()
                    seeds = await asyncio.gather(
                        *(setup(b, url, role="seed") for _ in range(2))
                    )
                    order = [k for _, k in seeds]
                    lanes = [
                        p
                        for p, _ in await asyncio.gather(
                            *(
                                setup(
                                    b,
                                    url,
                                    role="receiver",
                                    order=order,
                                    seed=block * 10 + i,
                                    selector=pol,
                                )
                                for i in range(4)
                            )
                        )
                    ]

                    before = get(url)
                    for wave, fast in enumerate(patterns[pattern]):
                        await asyncio.gather(
                            *(
                                p.evaluate("v=>window.delay=v", 1 if i == fast else 8)
                                for i, (p, _) in enumerate(seeds)
                            )
                        )
                        tasks = []
                        for lane, p in enumerate(lanes):
                            ident = f"b{block}-{pattern}-{pol}-{wave}-{lane}"
                            tasks.append(
                                p.evaluate(
                                    "args=>measure(args)", dict(id=ident, manual=True)
                                )
                            )
                        for lane, result in enumerate(await asyncio.gather(*tasks)):
                            row = dict(
                                block=block,
                                pattern=pattern,
                                policy=pol,
                                wave=wave + 1,
                                lane=lane,
                                fast=fast,
                                **result,
                            )
                            rows.append(row)
                    cell = rows[-48:]
                    after = get(url)
                    assert after["origin_bytes"] - before["origin_bytes"] == sum(
                        r.get("origin", 0) for r in cell
                    )
                    print(
                        block,
                        pattern,
                        pol,
                        len(rows),
                        sum(r["outcome"] != "ok" for r in cell),
                        sum(r.get("origin", 0) > 0 for r in cell),
                        flush=True,
                    )
                    with (OUT / "pilot-progress.jsonl").open("a") as log:
                        log.writelines(json.dumps(x) + "\n" for x in cell)
                    await leave(lanes + [p for p, _ in seeds])
                    await b.close()
                    if not any(x.get("peer") for x in cell):
                        raise RuntimeError("Transport unavailable")

                assert len(rows) == 864 and len({r["request_id"] for r in rows}) == 864
                assert all(r["verified"] for r in rows)
                path.with_suffix(".tmp").write_text(
                    "".join(json.dumps(r) + "\n" for r in rows)
                )
                path.with_suffix(".tmp").replace(path)
                if os.getenv("SMOKE"):
                    break
    summarize()


def summarize():
    raw = "".join(f.read_text() for f in sorted((OUT / "blocks").glob("*.jsonl")))
    (OUT / "decisions.jsonl").write_text(raw)
    data = list(map(json.loads, raw.splitlines()))

    def metrics(rs):
        return [
            statistics.mean(x["ms"] for x in rs),
            p95([x["ms"] for x in rs]),
            sum(x.get("origin", 0) > 0 for x in rs),
            statistics.mean(int(x.get("picked") == x["fast"]) for x in rs),
        ]

    with (OUT / "pilot.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "condition",
                "policy",
                "n",
                "mean_ms",
                "p95_ms",
                "fallback",
                "fast_fraction",
                "paired_mean_delta_vs_random_ms",
                "paired_p95_delta_ms",
            ]
        )
        for pattern in ["stable", "reversal", "unpredictable"]:
            group = [x for x in data if x["pattern"] == pattern]

            def sample(pol):
                return [x for x in group if x["policy"] == pol]

            for pol in POLICIES:
                cells = sample(pol)
                diff = []
                for block in sorted({x["block"] for x in cells}):
                    current, base = [
                        metrics([x for x in a if x["block"] == block])
                        for a in [cells, sample("random")]
                    ]
                    diff.append([a - b for a, b in zip(current, base)])
                writer.writerow(
                    [
                        pattern,
                        pol,
                        len(cells),
                        *metrics(cells),
                        statistics.mean(x[0] for x in diff),
                        statistics.mean(x[1] for x in diff),
                    ]
                )


if __name__ == "__main__":
    asyncio.run(pilot())
