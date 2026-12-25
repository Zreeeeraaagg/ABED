"""Summarize completed, verified demo runs without combining unequal workloads."""

from collections import Counter
from pathlib import Path
import argparse
import json
from statistics import median


def summarize(path):
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf8").splitlines()
        if line
    ]
    if not records:
        raise ValueError("No measurements")
    counts = Counter()
    receivers = peers = 0
    matches = []
    for row in records:
        a, b = (row["totals"][key] for key in ("direct", "sdk"))
        n = row["count"]
        assert b["verified"] == b["peak"] == n and b["failed"] == 0
        assert b["issued"] == b["origin"] and b["peer"] > 0
        assert b["origin"] + b["peer"] == n * 262144 and b["cache"] == 0
        assert b["seedBytes"] == 524288 and b["peer"] == sum(b["allocation"].values())
        assert a["failed"] == 0
        if row["mode"] == "compare":
            assert a["verified"] == n and a["issued"] == n * 262144 and a["peer"] == 0
            if n == 12 and row["threshold"] == 8:
                matches.append((a, b))
        counts[row["mode"]] += 1
        receivers += a["verified"] + b["verified"]
        peers += b["peer"]
    report = dict(
        file=path.name,
        completed=len(records),
        modes=counts,
        first_completion=records[0]["utc"],
        last_completion=records[-1]["utc"],
        trial_seconds=round(sum(row["elapsed"] for row in records), 2),
        verified_receivers=receivers,
        peer_payload_bytes=peers,
        thresholds=sorted(set(row["threshold"] for row in records)),
    )
    if matches:

        def values(field, side):
            return [pair[side][field] for pair in matches]

        def typical(field, side):
            return round(median(values(field, side)), 2)

        costs = [b["issued"] + b["seedBytes"] for a, b in matches]
        baseline = typical("issued", 0)
        report["matched_12_threshold_8"] = dict(
            runs=len(matches),
            median_direct_response_ms=typical("response", 0),
            median_sdk_response_ms=typical("response", 1),
            median_direct_delivery_ms=typical("delivery", 0),
            median_sdk_delivery_ms=typical("delivery", 1),
            median_peer_delivery_ms=typical("peerTime", 1),
            direct_origin_bytes=baseline,
            median_sdk_all_in_bytes=median(costs),
            median_peer_bytes=typical("peer", 1),
            all_in_saving_percent=round(100 * (1 - median(costs) / baseline), 2),
            min_all_in_saving_percent=round(100 * (1 - max(costs) / baseline), 2),
            max_all_in_saving_percent=round(100 * (1 - min(costs) / baseline), 2),
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    data = json.dumps([summarize(p) for p in args.logs], indent=2)
    if args.out:
        args.out.write_text(data + "\n", encoding="utf8")
    print(data)
