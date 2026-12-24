"""Repeat the two affected arms in an isolated diagnostic directory only."""

import asyncio
import csv
import time
import json
from collections import Counter
from playwright.async_api import async_playwright
from bench.experiment import OUT, PLAN, arm, inputs, save
from bench.run import loads
from ops.stack import Stack


async def monitor(samples):
    start = last = time.perf_counter()
    while True:
        await asyncio.sleep(0.05)
        now = time.perf_counter()
        samples.append((now - start, now - last))
        last = now


async def replay(reversal):
    target = OUT / "replays" / ("reversal" if reversal else "whole")
    target.mkdir(exist_ok=True, parents=True)
    run = json.loads((OUT / "run.json").read_text())
    assert inputs() == run["inputs"]
    schedule = [
        r for r in loads(PLAN) if r["block"] == "4102" and r["policy"] == "whole"
    ]

    original = OUT / "events/4102-2.jsonl"
    key = "whole-4102-148"

    profile = "diagnostic"
    if reversal:
        folder = OUT / "challenges/reversal"
        original = folder / "events/5107-2.jsonl"
        with (folder / "arrivals.csv").open(newline="") as f:
            schedule = [r for r in csv.DictReader(f) if r["policy"] == "frozen"]
        key = next(
            r["request_id"]
            for r in schedule
            if r["offset_ms"] == "40000" and r["resource"] == "notice"
        )
        profile = "reversal"
    assert len(schedule) == 155

    def check(path):
        rows = [json.loads(r) for r in path.read_text().splitlines()]
        assert len(rows) == 155 and all(
            all(x[k] == v for k, v in y.items())
            for x, y in zip(rows, schedule, strict=True)
        )
        hit = next(r for r in rows if r["request_id"] == key)
        audit = json.loads(path.with_suffix(".audit.json").read_text())
        stamps = sorted(
            e["at_ns"] for e in audit["ledger"] if e["kind"] in {"terminal", "asset"}
        )
        return dict(
            outcomes=dict(Counter(r["outcome"] for r in rows)),
            max_gap_ms=round(max(b - a for a, b in zip(stamps, stamps[1:])) / 1e6, 2),
            sample_ms=hit.get("ready_ms"),
            peer_downloads=sum(bool(r.get("peer")) for r in rows),
            sample_outcome=hit["outcome"],
            sample_charge=hit["origin_bytes"],
            max_launch_lag_ms=max(r["lag_ms"] for r in rows),
        )

    summary = dict(original=check(original))
    async with async_playwright() as pw:
        for i in range(1, 4):
            name = f"diagnostic-{i}"
            path = target / (name + ".jsonl")
            if not path.exists():
                with Stack() as stack:
                    stack.start(rate=run["rate"])
                    samples = []
                    task = asyncio.create_task(monitor(samples))
                    try:
                        await arm(pw, stack, schedule, profile, run["policy"], path)
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                        save(
                            path.with_suffix(".clock.json"),
                            dict(
                                samples=len(samples),
                                longest_tick_ms=max((t[1] for t in samples), default=0)
                                * 1000,
                                pauses=[s for s in samples if s[1] > 0.25],
                            ),
                        )
            summary[name] = check(path)
            save(target / "comparison.json", summary)
            print(name, summary[name], flush=True)
            assert summary[name]["outcomes"] == {"ok": 155}


if __name__ == "__main__":
    for condition in [True, False]:
        asyncio.run(replay(condition))
