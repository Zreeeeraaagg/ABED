"""Validate the Day 6 schedule and assign unique arm-local request IDs. Live traffic requires an explicit profile option."""

from pathlib import Path
import csv
from collections import defaultdict


def loads(path):
    pairs = defaultdict(dict)
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            key, policy = row["pair_id"], row["policy"]
            if policy not in ("whole", "frozen") or policy in pairs[key]:
                raise ValueError("Invalid or duplicate arm")
            pairs[key][policy] = (
                row["resource"],
                int(row["offset_ms"]),
                int(row["browser_lane"]),
                row["primary"],
            )
            yield {**row, "request_id": policy + "-" + key}
    for pair in pairs.values():
        if len(pair) != 2 or pair["whole"] != pair["frozen"]:
            raise ValueError("Unmatched schedule")


if __name__ == "__main__":
    import sys

    if sys.argv[1:]:
        from bench.experiment import main

        main()
        raise SystemExit
    data = list(loads(Path(__file__).with_name("day06-arrivals.csv")))
    print(
        len(data),
        "scheduled arrivals,",
        sum(r["primary"] == "1" for r in data),
        "primary",
    )
