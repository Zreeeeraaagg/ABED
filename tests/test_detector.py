import asyncio
import csv
import unittest
from redis.asyncio import Redis
from labstack import Lab, ROOT
from abed.demand import detect


class Detector(unittest.TestCase):
    def test_trace(self):
        with Lab() as lab:
            asyncio.run(trace(lab))


async def trace(lab):
    async with Redis.from_url(lab.url, decode_responses=True) as db:
        with (ROOT / "reports/day03/transitions.csv").open("w", newline="") as file:
            w = csv.writer(file)
            w.writerow(["ms", "resource", "event", "window", "mode", "epoch"])
            for rid, times in [
                (
                    "timetable",
                    list(range(0, 30000, 2000))
                    + list(range(30000, 90000, 250))
                    + list(range(90000, 130001, 4000)),
                ),
                ("notice", list(range(0, 130001, 10000))),
            ]:
                changes = []
                prev = "normal"
                for ms in sorted(set(times) | set(range(0, 130001, 1000))):
                    event = str(ms) if ms in times else ""
                    r = await detect(db, "trace:", rid, event, test_ms=ms)
                    assert r["window_count"] == sum(ms - 10000 < x <= ms for x in times)
                    w.writerow(
                        [
                            ms,
                            rid,
                            int(bool(event)),
                            r["window_count"],
                            r["mode"],
                            r["mode_epoch"],
                        ]
                    )
                    if r["mode"] != prev:
                        changes.append((ms, r["mode"]))
                    prev = r["mode"]
                assert changes == (
                    [(30750, "assisted"), (115000, "normal")]
                    if rid == "timetable"
                    else []
                ), changes
            for ms in range(8):
                await detect(db, "silence:", "x", str(ms), test_ms=ms)
            for ms in range(1000, 27000, 1000):
                r = await detect(db, "silence:", "x", test_ms=ms)
                assert r["mode"] == ("normal" if ms >= 26000 else "assisted")
            assert (await detect(db, "silence:", "x", "0", test_ms=27000))[
                "window_count"
            ] == 0
