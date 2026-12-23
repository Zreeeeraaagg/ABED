"""Trusted local publisher. Never interpret a browser parameter as a file path."""

import argparse
import json
from pathlib import Path
from abed.catalog import Catalog, PUBLIC
from bench.fixtures import payload


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("rid", choices=PUBLIC)
    cli.add_argument(
        "--fixture",
        action="store_true",
        help="Generate the standard deterministic binary",
    )
    cli.add_argument("--store", type=Path, default=Path(".runtime/catalog"))
    args = cli.parse_args()
    cat = Catalog(args.store, Path("assets"))
    if args.fixture:
        sizes = {"notice": 256 << 10, "sample1m": 1 << 20, "sample8m": 8 << 20}
        if args.rid not in sizes:
            cli.error("Timetable requires assets/timetable.pdf")
        item = cat.publish(args.rid, payload(sizes[args.rid]))
    else:
        item = cat.publish_file(args.rid)
    print(
        json.dumps(
            {
                "rid": args.rid,
                "version": item.version,
                "size": item.size,
                "chunks": len(item.chunks),
            }
        )
    )


if __name__ == "__main__":
    main()
