from pathlib import Path
import os

SCRIPT = (Path(__file__).parent / "lua/detect.lua").read_text()
ACTIVE = (Path(__file__).parent / "lua/concurrent.lua").read_text()


async def concurrent(db, prefix, rid, action="status", member="", ttl=75000):
    key = prefix + "inflight:" + rid
    n, mode, epoch, now, below, high, low = await db.eval(
        ACTIVE, 3, key, key + ":state", prefix + "threshold", action, member, ttl
    )
    return dict(
        active=n,
        threshold=high,
        low=low,
        mode=mode,
        mode_epoch=epoch,
        server_ms=now,
        cooldown_ms=None if below < 0 else max(0, 15000 - (now - below)),
    )


async def detect(db, prefix, rid, member="", *, test_ms=None):
    if os.getenv("ABED_CONCURRENT") == "1":
        result = await concurrent(db, prefix, rid)
        return dict(**result, window_count=result["active"])
    base = prefix + "d:" + rid + ":"
    args = [10000, 8, 3, 15000, member]
    if test_ms is not None:
        args.append(test_ms)
    count, mode, epoch, t, below = await db.eval(
        SCRIPT, 3, base + "events", base + "mode", base + member, *args
    )
    return dict(
        window_count=count,
        mode=mode,
        mode_epoch=epoch,
        server_ms=t,
        cooldown_ms=None if below < 0 else max(0, 15000 - (t - below)),
    )
