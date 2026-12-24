"""Seal the Day 5 pilot for the predeclared, stable-link trial."""

from pathlib import Path
from hashlib import sha256
import json
import csv
import shutil
from bench.fixtures import payload

root = Path(__file__).resolve().parents[1]
results = root / "reports/day05"
target = root / "bench/frozen.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    rows = list(csv.DictReader((results / "pilot.csv").read_text().splitlines()))
    assert len(rows) == 18 and all(int(x["n"]) == 480 for x in rows)
    stable = {
        x["policy"]: float(x["mean_ms"]) for x in rows if x["condition"] == "stable"
    }
    # No tuning on the confirmation blocks. Exclude diagnostic ablations from selection.
    policy = min(["probe", "v1", "random", "first"], key=stable.get)
    names = [
        "assets/timetable.pdf",
        "static/sdk/aace.js",
        "static/sdk/history.js",
        "static/sdk/client.js",
        "static/sdk/scheduler.js",
        "static/sdk/channel.js",
        "static/sdk/control.js",
        "static/peers.js",
        "abed/lua/detect.lua",
        "abed/lua/lease.lua",
        "bench/lane.js",
        "bench/fixtures.py",
    ]
    config = dict(
        schema=1,
        policy=policy,
        selection="lowest stable-link mean of probe, v1, random, first",
        stable_mean_ms=stable,
        policies=["first", "random", "v1", "probe", "no-explore", "no-series"],
        pilot_blocks=[3100, 3109],
        blocks=[4100, 4129],
        decision_input=digest(results / "pilot.csv"),
        inputs={name: digest(root / name) for name in names},
        schedule=digest(root / "bench/day06-arrivals.csv"),
        notice=sha256(payload(262144)).hexdigest(),
        clock_seconds=100,
        rate_Bps=1048576,
        receivers=4,
        seed_count=2,
        seed_delays_ms=[1, 8],
        fast="block parity",
        consent=1,
        force_miss=True,
        merge=False,
        admit_new_senders=False,
        simultaneous_senders=1,
        alternates=1,
        credit=4,
        candidates=16,
        slots=4,
        live=32,
        queue=32,
        window_ms=10000,
        high=8,
        low=3,
        hold_ms=15000,
        freshness_ms=15000,
        lease_ms=8000,
        renew_ms=3000,
        history_ms=120000,
        rank_floor=0.35,
        weights=[0.25, 0.25, 0.1, 0.15, 0.1, 0.1, 0.05],
        alpha=0.25,
        prior_reliability=0.75,
        chunk_bytes=4096,
        discovery_ms=150,
        setup_ms=750,
        progress_ms=500,
        deadline_ms=[15000, 60000],
        estimators=dict(
            percentiles="nearest rank",
            success="resample paired block rates",
            origin="ratio of sums with and without both seed charges",
            latency="one-sided upper 95th percentile of median paired p95 ratios",
            bootstrap=10000,
            seed=7190,
            sensitivity="assign every unsuccessful arrival 15000 ms",
        ),
    )
    body = (json.dumps(config, indent=2, sort_keys=True) + "\n").encode()
    if target.exists() and target.read_bytes() != body:
        raise RuntimeError("Frozen config exists. Archive it before another study.")
    target.write_bytes(body)
    target.with_suffix(".sha256").write_text(json.dumps(dict(sha256=digest(target))))
    shutil.copy2(target, results / "frozen.json")
    print(policy, digest(target))


if __name__ == "__main__":
    main()
