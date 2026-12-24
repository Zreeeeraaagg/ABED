from pathlib import Path

SCRIPT = (Path(__file__).parent / "lua/detect.lua").read_text()


async def detect(db, prefix, rid, member="", *, test_ms=None):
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
