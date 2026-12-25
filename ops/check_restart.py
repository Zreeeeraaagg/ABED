"""Exercise repeated full Redis loss and recovery without overwriting worker reports."""

import argparse
import os
from pathlib import Path
import sys
import tempfile
from labstack import ROOT

sys.path.insert(0, str(ROOT / "tests"))
import workers


def check(cycles):
    os.environ["REPEATS"] = "0"
    original = workers.load

    def inspect(page, expected):
        try:
            original(page, expected)
        except Exception:
            print("Lookup", page.locator("#candidates").inner_text())
            print("Connection", page.locator("#sharing").inner_text())
            print(
                "Attempt",
                page.evaluate(
                    "typeof attempts==='undefined'?null:attempts.map(({stage,outcome,bytes})=>({stage,outcome,bytes}))"
                ),
            )
            raise

    workers.load = inspect
    with tempfile.TemporaryDirectory() as folder:
        workers.out = Path(folder)
        for index in range(cycles):
            workers.main()
            print(f"Restart cycle {index + 1} passed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cycles", type=int, default=5)
    check(parser.parse_args().cycles)
