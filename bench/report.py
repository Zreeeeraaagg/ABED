"""Rebuild all tables from the scheduled requests and the two independent ledgers."""

from collections import Counter, defaultdict
import json
import random
import math
import csv
import subprocess
import sys
from .experiment import OUT, ROOT, FROZEN, digest, save


def nearest(values, p=0.95):
    return sorted(values)[max(0, math.ceil(p * len(values)) - 1)] if values else None


def quant(values):
    return {str(i): nearest(values, i * 0.01) for i in [50, 90, 95, 99, 100]}


def join(folder):
    meta = json.loads((folder / "run.json").read_text())
    if "finished" not in meta:
        raise ValueError("Incomplete run")
    planned = {
        r["request_id"]: r
        for r in csv.DictReader((folder / "arrivals.csv").read_text().splitlines())
    }
    files = sorted((folder / "events").glob("*.jsonl"))
    assert len(files) == meta["arms"]
    rows = []
    for path in files:
        audit = json.loads(path.with_suffix(".audit.json").read_text())
        assert not any(
            audit["after"][k] for k in ["sessions", "holders", "busy", "log_errors"]
        )
        charges = defaultdict(list)
        for r in audit["gateway"]:
            charges[r["request_id"]].append(r["issued"])
        emitted = [e for e in audit["ledger"] if e["kind"] == "asset"]
        terminals = [e for e in audit["ledger"] if e["kind"] == "terminal"]
        attempts = [e for e in audit["ledger"] if e["kind"] == "attempt"]
        assert Counter((x["request_id"], x["issued"]) for x in emitted) == Counter(
            (x["request_id"], x["issued"]) for x in audit["gateway"]
        )
        assert len(set(x["attempt_id"] for x in attempts)) == len(attempts)
        terminal = {x["request_id"]: x for x in terminals}
        assert len(terminal) == len(terminals)
        data = list(map(json.loads, path.read_text().splitlines()))
        assert len(data) == 155
        for r in data:
            key = r["request_id"]
            original = planned.pop(key)
            assert all(r[k] == v for k, v in original.items())
            assert r["origin_gets"] == len(charges[key]) and r["origin_bytes"] == sum(
                charges[key]
            )
            if r["outcome"] == "ok":
                assert (
                    r["verified"]
                    and 0 < r["ready_ms"] <= 15000
                    and terminal[key]["outcome"] == "ok"
                )
                assert terminal[key]["version"] == r["version"]
                assert (
                    terminal[key]["peer"] == r["peer"]
                    and terminal[key]["origin"] == r["origin"]
                )
                assert r["peer"] + r["origin"] == (
                    262144 if r["resource"] == "notice" else 22238
                )
                assert not r["peer"] or (
                    r["mode"] == "assisted"
                    and r["policy"] == "frozen"
                    and r["resource"] == "notice"
                )
            elif r["outcome"] == "missed":
                assert not charges[key] and key not in terminal
            else:
                assert key in terminal
            rows.append(r)
        assert audit["seed_count"] == len(terminals) - sum(
            r["outcome"] != "missed" for r in data
        )
    assert not planned
    return rows


def table(rows, folder):
    keys = "pair_id policy outcome verified ready_ms origin_bytes origin_gets decision_ms rank_ms".split()
    for file in ["results.csv", "completed.csv"]:
        with (folder / file).open("w", newline="") as f:
            names = (
                keys
                if file == "completed.csv"
                else keys
                + " block arm_order resource browser_lane primary lag_ms ms peer discarded source mode epoch window_count fast picked queue_ms".split()
            )
            w = csv.DictWriter(f, fieldnames=names, extrasaction="ignore")
            w.writeheader()
            for x in rows:
                y = dict(x, verified=int(x["outcome"] == "ok"))
                if not y["verified"]:
                    y["ready_ms"] = ""
                w.writerow(y)


def independent(rows, reference):
    # Bootstrap indices using independent uniform draws rather than the kit's random.choices.
    draw = random.Random(7190)
    samples = [[int(30 * draw.random()) for _ in range(30)] for _ in range(10000)]
    out = {}
    for scope in ("all", "burst"):
        paired = defaultdict(lambda: defaultdict(list))
        for r in rows:
            if scope == "all" or r["primary"] == "1":
                paired[int(r["block"])][r["policy"]].append(r)
        assert len(paired) == 30
        check = reference[scope]
        for arm in ("whole", "frozen"):
            cells = [paired[k][arm] for k in sorted(paired)]
            size = 155 if scope == "all" else 120
            assert all(len(cell) == size for cell in cells)
            success = [sum(r["outcome"] == "ok" for r in cell) for cell in cells]
            assert math.isclose(sum(success) / (30 * size), check[arm]["success"])
            rates = sorted(
                sum(success[i] for i in ids) / (30 * size) for ids in samples
            )
            interval = [rates[249], rates[9749]]
            assert all(
                math.isclose(a, b)
                for a, b in zip(interval, check[arm]["success_interval"], strict=True)
            )
            out[scope + "_" + arm + "_interval"] = interval
        for metric in ["origin_bytes", "origin_gets"]:
            totals = [
                sum(x[metric] for b in paired.values() for x in b[arm])
                for arm in ("whole", "frozen")
            ]
            if not totals[0]:
                assert check[metric + "_reduction"] is None
            else:
                assert (
                    abs(1 - totals[1] / totals[0] - check[metric + "_reduction"])
                    < 1e-10
                )
                seed_charge = 60 * (262144 if metric == "origin_bytes" else 1)
                adjusted = 1 - (totals[1] + seed_charge) / totals[0]
                assert math.isclose(adjusted, check[metric + "_reduction_seed_charged"])
                out[scope + "_" + metric + "_seed_charged"] = adjusted
        for variant in ["p95", "sensitivity"]:
            ratios = []
            for k in sorted(paired):
                q = []
                for arm in ("whole", "frozen"):
                    xs = sorted(
                        x["ready_ms"] if x["outcome"] == "ok" else 15000
                        for x in paired[k][arm]
                        if variant == "sensitivity" or x["outcome"] == "ok"
                    )
                    q.append(xs[(19 * len(xs) - 1) // 20] if xs else None)
                if not all(q):
                    break
                ratios.append(q[1] / q[0])
            observed = check[variant + "_ratio"]
            if len(ratios) != 30:
                assert observed == "inconclusive"
                continue
            boots = []
            for ids in samples:
                z = sorted(ratios[i] for i in ids)
                boots.append((z[14] + z[15]) / 2)
            upper = sorted(boots)[9499]
            assert math.isclose(observed["upper95"], upper)
            out[scope + "_" + variant] = dict(ratios=ratios, upper95=upper)
    return out


def describe(rows):
    dest = {}
    for policy in ["whole", "frozen"]:
        subset = [x for x in rows if x["policy"] == policy]
        ok = [x for x in subset if x["outcome"] == "ok"]
        dest[policy] = dict(
            n=len(subset),
            success=len(ok),
            outcomes=dict(Counter(x["outcome"] for x in subset)),
            sources=dict(Counter(x.get("source", "none") for x in subset)),
            peer=sum(x.get("peer", 0) for x in subset),
            origin=sum(x["origin_bytes"] for x in subset),
            gets=sum(x["origin_gets"] for x in subset),
            click_ms=quant([x["ms"] for x in ok]),
            lag_ms=quant([x["lag_ms"] for x in subset]),
            scheduled_ms=quant([x["ready_ms"] for x in ok]),
            queue_ms=quant([x["queue_ms"] for x in subset]),
            quiet=sum(
                x.get("mode") == "assisted"
                for x in subset
                if x["resource"] == "timetable"
            ),
            missing_control=sum("window_count" not in x for x in subset),
            attempt_outcomes=dict(
                Counter(t["outcome"] for x in subset for t in x.get("attempts", []))
            ),
        )
    return dest


def main(folder=OUT):
    rows = join(folder)
    table(rows, folder)
    info = describe(rows)
    save(folder / "diagnostics.json", info)
    if folder != OUT:
        print(json.dumps(info, indent=1))
        return
    config = json.loads(FROZEN.read_text())
    assert (
        digest(FROZEN)
        == json.loads(FROZEN.with_suffix(".sha256").read_text())["sha256"]
    )
    assert len(rows) == 9300
    meta = json.loads((folder / "run.json").read_text())
    assert meta["policy"] == config["policy"] and meta["profile"] == "confirm"
    assert meta["inputs"]["bench/frozen.json"] == digest(FROZEN)
    assert all(
        meta["inputs"][name] == value for name, value in config["inputs"].items()
    )
    for r in rows:
        if r["outcome"] == "ok":
            assert r["version"] == (
                config["notice"]
                if r["resource"] == "notice"
                else config["inputs"]["assets/timetable.pdf"]
            )
    kit = ROOT / "bench/reference/day06_scorecard.py"
    result = json.loads(
        subprocess.check_output(
            [sys.executable, str(kit), str(folder / "completed.csv")]
        )
    )
    save(folder / "scorecard.json", result)
    save(folder / "crosscheck.json", independent(rows, result))
    from .figures import build

    build(rows, result, info, folder)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(OUT if len(sys.argv) == 1 else OUT / "challenges" / sys.argv[1])
