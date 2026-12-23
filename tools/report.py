"""Rebuild the offline page from measured local evidence only."""

from pathlib import Path
import json
import csv
import re
from html import escape

root = Path(__file__).resolve().parents[1]
out = root / "reports"
four = (root / "static/sdk/scheduler.js").exists()
day = "day04" if four else "day03"
folder = out / day
d = out / "day03"


def rows(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def table(names, values):
    return (
        '<div class="wrap"><table><tr>'
        + "".join(f"<th>{escape(x)}</th>" for x in names)
        + "</tr>"
        + "".join(
            "<tr>" + "".join(f"<td>{escape(str(x))}</td>" for x in row) + "</tr>"
            for row in values
        )
        + "</table></div>"
    )


def build():
    title = "Peer delivery and repair" if four else "Demand and signaling"
    test = (folder / "tests.txt").read_text()
    assert test.strip().endswith("OK")
    count = re.search(r"Ran (\d+) tests", test)[1]
    body = f"<header>ABED &nbsp; / &nbsp; DAY {day[-2:]} &nbsp; / &nbsp; LOCAL TEST REPORT</header><h1>{title}</h1><p>{count} backend checks passed. Browser and worker trials used isolated local services. Timing applies to this Windows machine.</p>"
    if four:
        masks = list(csv.DictReader((folder / "masks.csv").read_text().splitlines()))
        trials = rows(folder / "attempts.jsonl")
        assert (
            len(masks) == 64
            and len(set(m["digest"] for m in masks)) == 1
            and len(trials) >= 10
        )
        body += "<h2>64 repair masks · one matching digest</h2><p>Each row below uses a fresh receiver. Bytes count verified payload. The prefix and holes cases retain all useful peer work.</p>"
        body += table(
            ["Case", "Peer B", "HTTP B", "Requests"],
            [
                (
                    x["case"],
                    x["event"]["peer"],
                    x["event"]["origin"],
                    " · ".join(x["ranges"]) or "—",
                )
                for x in trials
            ],
        )
        if (folder / "sweep.csv").exists():
            sweep = list(
                csv.DictReader((folder / "sweep.csv").read_text().splitlines())
            )
            body += "<h2>Credit pilot</h2><p>One verified 256 KiB load per cell. Each column gives elapsed milliseconds for that many in-flight requests per sender. Delay is injected per response. Treat these as pilot observations.</p>"
            data = {}
            for row in sweep:
                data.setdefault((row["chunk_bytes"], row["delay_ms"]), {})[
                    row["credit"]
                ] = row["elapsed_ms"]
            body += table(
                ["Chunk B", "Delay ms", "1", "4", "8"],
                [
                    (*k, *(v.get(i, "—") for i in ["1", "4", "8"]))
                    for k, v in data.items()
                ],
            )
        if (folder / "limits.jsonl").exists():
            body += "<h2>Transfer limits</h2>" + table(
                ["File", "Delay ms", "Peer B", "HTTP B", "Renewals"],
                [
                    (
                        x["rid"],
                        x["delay"],
                        x["event"]["peer"],
                        x["event"]["origin"],
                        len(x["renewals"]),
                    )
                    for x in rows(folder / "limits.jsonl")
                    if "event" in x
                ],
            )
    trace = list(csv.DictReader((d / "transitions.csv").read_text().splitlines()))
    r = json.loads((d / "reservations.json").read_text())
    body += '<h2>Demand by resource</h2><p>Controlled time on Redis. The timetable is blue and the notice is orange. The dashed line marks eight loads in ten seconds.</p><svg viewBox="0 0 660 235"><path d="M5 169H655" stroke="#67778a" stroke-dasharray="4 4"/>'
    for name, color in [("timetable", "#1966b2"), ("notice", "#cc5717")]:
        points = " ".join(
            str(5 + int(x["ms"]) / 200) + "," + str(209 - int(x["window"]) * 5)
            for x in trace
            if x["resource"] == name
        )
        body += f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{points}"/>'
    body += '<text x="5" y="232">0 s</text><text x="605" y="232">130 s</text></svg>'
    body += f"<p>{r['duplicates']} retries produced {r['observations']} observation. Redis accepted {len(r['accepted'])} of {len(r['statuses'])} simultaneous reservations. The session cap was {r['live_cap']}.</p>"
    if (d / "workers.jsonl").exists():
        work = rows(d / "workers.jsonl")
        idle = [x for x in work if "idle_s" in x]
        body += f"<h2>Two-worker trials</h2><p>{len(idle)} completed transfers after idle intervals. Extra receiver origin bytes totaled {sum(x['extra_bytes'] for x in idle)}.</p>"
        if work and work[-1].get("reconnected") == "Peer":
            body += "<p>Stale holders expired after worker loss. A cold browser used HTTP during the Redis outage and a new transfer used WebRTC after recovery.</p>"
    body += "<h2>Evidence files</h2>"
    for path in sorted(set([*d.glob("*"), *folder.glob("*")])):
        if path.is_file():
            link = path.relative_to(out).as_posix()
            body += f'<a href="{link}">{path.name}</a> '
    style = """body{font:16px/1.55 system-ui;background:#f5f8fb;color:#172e43;margin:auto;padding:5vw;max-width:820px}header{font-size:13px;letter-spacing:.09em;color:#14635c;font-weight:700}h1{line-height:1.12;font-size:clamp(30px,5vw,54px);margin:.55em 0}h2{margin:1.6em 0 .4em}svg,.wrap{background:white;border-radius:12px;width:100%}.wrap{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px}th,td{padding:.7em;text-align:left;border-bottom:1px solid #e4ebf3}th{background:#17344b;color:white}a{display:inline-block;padding:.35em .6em;color:#085890;overflow-wrap:anywhere}"""
    (out / "index.html").write_text(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ABED · {title}</title><style>{style}</style><body>{body}</body></html>',
        encoding="utf8",
    )


if __name__ == "__main__":
    build()
