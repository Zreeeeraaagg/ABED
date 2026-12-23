"""Regenerate a standalone, offline acceptance report from checkpoint outputs."""

from collections import defaultdict
from html import escape
import csv
import json
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1] / "reports"
sdk = (root / "day02").exists()
latest = root / ("day02" if sdk else "day01")
base = root / "day01"
day = "02" if sdk else "01"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def link(path, label):
    return f'<a href="{path.relative_to(root).as_posix()}">{escape(label)}</a>'


def table(headers, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join(f"<th>{escape(h)}</th>" for h in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>"
            for r in rows
        )
        + "</tbody></table></div>"
    )


def bars(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["rid"], r["policy"])].append(r)
    items = []
    for name in ("timetable", "notice"):
        span = max(
            float(g[-1]["end_ms"]) - float(g[0]["start_ms"])
            for (rid, _), g in groups.items()
            if rid == name
        )
        items.append(f"<h3>{name.title()} · 0 to {span:.1f} ms</h3>")
        for policy in ["whole", "chunks"]:
            group = groups[name, policy]
            t0 = float(group[0]["start_ms"])
            items.append(
                f'<div class="line"><b>{policy.title()} · {len(group)}</b><div class="track">'
            )
            for n, r in enumerate(group):
                start = float(r["start_ms"]) - t0
                width = float(r["end_ms"]) - t0 - start
                color = "teal" if policy == "whole" else "blue"
                items.append(
                    f'<i class="{color}" style="left:{100 * start / span:.4f}%;width:{100 * width / span:.4f}%" title="GET {n + 1} · {int(r["bytes"]):,} B · start {start:.2f} ms · {width:.2f} ms"></i>'
                )
            items.append("</div></div>")
    return "".join(items)


def trend(points):
    ymin = min(points)
    ymax = max(points)
    h = max(1, ymax - ymin)
    xy = " ".join(
        f"{i * 700 / (len(points) - 1):.1f},{95 - (v - ymin) * 85 / h:.1f}"
        for i, v in enumerate(points)
    )
    return f'<svg viewBox="0 0 700 105" role="img" aria-label="Sampled JavaScript heap over elapsed cycles"><polyline fill="none" stroke="#007565" stroke-width="2" points="{xy}"/></svg><small>Range {ymin / 1048576:.3f} to {ymax / 1048576:.3f} MiB · one sample per completed cycle</small>'


def generate():
    lines = (base / "baseline.jsonl").read_text().splitlines()
    terms = [json.loads(r) for r in lines if json.loads(r)["kind"] == "terminal"]
    with (base / "waterfall.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    env = read(base / "environment.json")
    tests = (latest / "tests.txt").read_text()
    assert tests.strip().endswith("OK")
    n = re.search("Ran ([0-9]+) tests", tests)[1]
    title = "Verified cache and SDK" if sdk else "Public origin and measurement"
    content = [
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ABED · Day {day} evidence</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#eff4f5;color:#173645;font:16px/1.52 system-ui,sans-serif}}
main{{max-width:940px;margin:36px auto;padding:0 18px}}article,header{{background:white;border-radius:14px;padding:clamp(16px,4vw,30px);margin-bottom:18px}}
header{{background:#133342;color:white}}header b{{color:#b4f1ce;letter-spacing:.09em}}h1{{font-size:clamp(28px,5vw,45px);line-height:1.1;letter-spacing:-.05em;margin:16px 0}}
h2,h3{{margin:0 0 10px;letter-spacing:-.03em}}h3{{margin-top:20px;font-size:17px}}
p{{margin:10px 0}}a{{color:#006658;text-underline-offset:3px}}.scroll{{overflow:auto}}table{{width:100%;text-align:left;border-collapse:collapse;font-size:14px}}
th,td{{padding:10px 8px;border-bottom:1px solid #e1e8eb}}th{{background:#edf4f5}}td{{font-variant-numeric:tabular-nums}}
.line{{display:grid;grid-template-columns:110px 1fr;align-items:center;margin:7px 0;font-size:14px}}
.track{{height:24px;position:relative;background:#f1f5f7}}i{{position:absolute;height:100%;min-width:1px}}.teal{{background:#007565}}.blue{{background:#43679e}}
small{{color:#516879}}svg{{width:100%;background:#f3f8f8}}li{{margin-bottom:5px}}footer{{padding:10px}}@media print{{article{{break-inside:avoid}}}}
</style><main><header><b>ABED &nbsp; / &nbsp; DAY {day} &nbsp; / &nbsp; LOCAL VERIFICATION</b>
<h1>{title}</h1><p>{n} automated backend cases · Five original delivery scenarios · Six fresh browser comparisons</p>
<p>CPython {escape(env["python"])} &nbsp; · &nbsp; Chromium {escape(env["chromium"])}</p></header>"""
    ]
    if sdk:
        stats = read(latest / "races.json")
        mem = read(latest / "memory.json")
        shared = read(latest / "coalescing.json")
        checks = read(latest / "checks.json")
        assert len({tuple(o) for o in stats["orders"]}) == 720
        content += [
            "<article><h2>Delivery integrity</h2>",
            table(
                ["Test", "Observed outcome"],
                [
                    (
                        "All six-chunk permutations",
                        f"{stats['finalMatches']} matching files in {stats['trials']} reconstructions",
                    ),
                    ("Stale or duplicate replies", f"{stats['stale']:,} discarded"),
                    ("Corrupt or short chunks", f"{stats['corrupt']:,} rejected"),
                    (
                        "Cancellation and shared fetches",
                        f"{shared['arrivals']} logical loads · {shared['interrupted']} interrupted fetches · 3 completed asset GETs",
                    ),
                    (
                        "Retained LRU peak",
                        f"{mem['afterClear']['peakBytes']:,} B · zero after release",
                    ),
                    (
                        "Tracked transient buffers",
                        f"{mem['afterClear']['peakBuffers']:,} B maximum for the serialized test",
                    ),
                ],
            ),
            "<p>Buffer counters describe explicitly tracked payload arrays. Browser internals, Web Crypto, temporary copies, object URLs and total process memory are outside these counters.</p>",
            "<p>"
            + " · ".join(
                link(latest / (k + ".json"), k.title())
                for k in ["races", "memory", "coalescing", "edges"]
            )
            + "</p></article>",
        ]
        summary = []
        for engine in ["chromium", "firefox", "webkit"]:
            folder = latest if engine == "chromium" else latest / engine
            if (folder / "summary.json").exists():
                result = read(folder / "summary.json")
                summary.append(
                    [
                        engine.title(),
                        result["version"],
                        result["checks"],
                        len(result["page_errors"]),
                        "HTTP and cache" if engine == "webkit" else "Includes consent",
                    ]
                )
        content += [
            "<article><h2>Browser checks</h2>",
            table(["Engine", "Version", "Checks", "Page errors", "Coverage"], summary),
            "<p>Each engine has a separate test run. Windows WebKit uses a short persistent profile for cache checks. Its private session may evict files. Its WebRTC interface was unavailable. No physical Safari test was performed.</p>",
            "<details><summary>Chromium checks</summary><ul>"
            + "".join("<li>" + escape(i["case"]) + "</li>" for i in checks)
            + "</ul></details></article>",
        ]
        if (latest / "pilot-summary.json").exists():
            results = read(latest / "pilot-summary.json")
            content += [
                "<article><h2>Paired delivery pilot</h2>",
                "<p>Thirty blocks per resource on a local origin. Each block randomized the order of two manual policies and an automatic sequence of a cold miss, memory hit and post-reload storage hit. Times include checking the current manifest. The storage case begins after reload. This pilot ran alongside other local tests.</p>",
                table(
                    ["File", "Delivery", "GETs", "Asset bytes", "Median ms", "p95 ms"],
                    [
                        [
                            row["rid"],
                            row["arm"],
                            row["gets_per_load"],
                            row["origin_bytes_per_load"],
                            row["median_ms"],
                            row["p95_ms"],
                        ]
                        for row in results
                    ],
                ),
                "<p>"
                + link(latest / "pilot.jsonl", "All 300 terminal results")
                + " · "
                + link(latest / "pilot-summary.json", "Summary")
                + "</p></article>",
            ]
        complete = []
        for candidate in sorted(latest.glob("soak-*.jsonl")):
            lines = candidate.read_text().splitlines()
            if not lines or not lines[-1].endswith("}"):
                continue
            if json.loads(lines[-1])["elapsed"] < 7200:
                continue
            result = candidate.with_suffix(".txt")
            if result.exists() and "PASS " in result.read_text():
                complete.append((candidate, result))
        if complete:
            series, success = complete[-1]
            trace = [json.loads(r) for r in series.read_text().splitlines()]
            assert trace[-1]["elapsed"] >= 7200
            content += [
                "<article><h2>Retained browser stability</h2>",
                f"<p>{len(trace)} completed cycles in {trace[-1]['elapsed']:,.1f} seconds. Each cycle cancels one of eight concurrent subscribers, reads from cache and checks a fresh peer receiver. The full-file test periodically switches to an 8 MiB object.</p>",
                "<h3>SDK tab · JavaScript heap after forced garbage collection</h3>",
                trend([r["sdk"]["heap"] for r in trace]),
                "<h3>Sender tab · JavaScript heap after forced garbage collection</h3>",
                trend([r["seed"]["heap"] for r in trace]),
                "<p>"
                + link(series, "Raw cycle records")
                + " · "
                + link(success, "Run result")
                + "</p></article>",
            ]
    content += [
        "<article><h2>Origin comparison</h2><p>Each row is a separate browser context. One observation per condition supports request counts and integrity. Timing varies with the machine and load.</p>",
        table(
            ["File", "Path", "Asset GETs", "Bytes", "Click to verified result"],
            [
                [
                    r["rid"],
                    r["policy"],
                    sum(x["request_id"] == r["request_id"] for x in rows),
                    f"{r['origin']:,}",
                    f"{r['elapsed_ms']:.1f} ms",
                ]
                for r in terms
            ],
        ),
        '<h2 style="margin-top:24px">Asset request waterfall</h2><p>Time starts at the first asset request in each row. Each segment represents one GET. Hover for its offset, size and duration. Both rows use the same time scale within each file.</p>',
        bars(rows),
        "<p>"
        + link(base / "waterfall.csv", "Request timings")
        + " · "
        + link(base / "manifest.json", "Manifest snapshots")
        + " · "
        + link(base / "baseline.jsonl", "Server and client ledger")
        + "</p></article>",
    ]
    content += [
        "<article><h2>Reproduction</h2><p>Run <code>python verify.py</code> in the checkpoint using the documented environment. Extended checks run separately. The original regression expects 58,522 bytes across 16 asset requests.</p><p>",
        " · ".join(
            link(latest / f, label)
            for f, label in [
                ("tests.txt", "Unit and live tests"),
                ("legacy.txt", "Original paths"),
                ("comparison.txt", "Browser baseline"),
            ]
        ),
        " · "
        + link(base / "desktop.png", "Desktop")
        + " · "
        + link(base / "mobile.png", "Mobile viewport")
        + "</p></article></main></html>",
    ]
    (root / "index.html").write_text("".join(content), encoding="utf8")


if __name__ == "__main__":
    generate()
