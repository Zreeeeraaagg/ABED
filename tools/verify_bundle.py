"""Check the archive manifest, reconstruct the observations and verify locked inputs offline."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import csv
from xml.etree.ElementTree import parse

from bench.report import join, independent
from bench.experiment import OUT, FROZEN, PLAN, digest, inputs, PROFILES
from bench.run import loads


ROOT = Path(__file__).resolve().parents[1]


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def verify_files():
    names = set()
    for line in (OUT / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        sha, name = line.split("  ", 1)
        path = (ROOT / name).resolve()
        check(path.is_relative_to(ROOT) and name not in names, name)
        names.add(name)
        check(sha256(path.read_bytes()).hexdigest() == sha, "Modified file " + name)
    print(len(names), "listed files verified")


def validate():
    if not __debug__:
        raise RuntimeError("Python assertions must be enabled")
    config = read(FROZEN)
    meta = read(OUT / "run.json")
    check(meta["inputs"] == inputs(), "Runtime sources differ from measured build")
    check(
        read(FROZEN.with_suffix(".sha256"))["sha256"] == digest(FROZEN), "Freeze digest"
    )
    check(
        config["schedule"] == digest(PLAN) and meta["policy"] == config["policy"],
        "Schedule or policy",
    )
    check(
        all(digest(ROOT / f) == h for f, h in config["inputs"].items()), "Policy inputs"
    )
    pilot = ROOT / "reports/day05"
    check(digest(pilot / "pilot.csv") == config["decision_input"], "Pilot mismatch")
    with (pilot / "decisions.jsonl").open(encoding="utf8") as f:
        rows = [json.loads(line) for line in f]
    check(len(rows) == len({r["request_id"] for r in rows}) == 8640, "Pilot pairing")
    check(
        all(
            r["verified"]
            and r["version"] == config["notice"]
            and r["peer"] + r["origin"] == 262144
            for r in rows
        ),
        "Pilot payloads",
    )
    cells = Counter((r["block"], r["pattern"], r["policy"]) for r in rows)
    check(len(cells) == 180 and set(cells.values()) == {48}, "Pilot cells")
    del rows
    with (OUT / "arrivals.csv").open(newline="", encoding="utf8") as f:
        check(list(csv.DictReader(f)) == list(loads(PLAN)), "Mismatched arrivals")
    data = join(OUT)
    check(
        len(data) == 9300 and sum(r["primary"] == "1" for r in data) == 7200,
        "Main sample",
    )
    for r in data:
        if r["outcome"] == "ok":
            expected = (
                config["notice"]
                if r["resource"] == "notice"
                else config["inputs"]["assets/timetable.pdf"]
            )
            check(r["version"] == expected, "Unexpected payload version")
    cross = independent(data, read(OUT / "scorecard.json"))
    check(cross == read(OUT / "crosscheck.json"), "Estimator mismatch")
    for name in PROFILES:
        if name == "confirm":
            continue
        folder = OUT / "challenges" / name
        check(read(folder / "run.json")["inputs"] == meta["inputs"], name + " build")
        check(len(join(folder)) == 310, name + " arrivals")
    charts = list((OUT / "figures").glob("*.svg"))
    check(len(charts) == 5, "Figure count")
    for path in charts:
        check(parse(path).getroot().tag.endswith("svg"), str(path))
    check((OUT / "demo.webm").stat().st_size > 10000, "Demo video")
    print(
        "PASS pilot, all 60 arms, 7 extra pairs, locked inputs, ledgers, intervals and figures"
    )


if __name__ == "__main__":
    verify_files()
    validate()
