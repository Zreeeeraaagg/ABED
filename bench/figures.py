"""Portable SVG plots and an offline result book, generated from trial data."""

import json
import statistics
from html import escape
from .experiment import ROOT

COLORS = ["#116456", "#c35e29", "#3063a4", "#8153a5"]


def panel(y, title, xlabel, lines, ceiling=None):
    xmax = max((x for _, data in lines for x, v in data), default=1) or 1
    ymax = ceiling or max([v for _, data in lines for x, v in data] + [0.01]) * 1.06
    left, right = 88, 870
    items = [
        f'<g transform="translate(0,{y})"><text x="28" y="20" font-size="18" font-weight="650">{escape(title)}</text>'
    ]
    for i in range(5):
        t = i / 4
        yy = 239 - 164 * t
        xx = left + (right - left) * t
        items.append(
            f'<path d="M{left} {yy}H{right}" stroke="#d6e1e8"/><text text-anchor="end" x="78" y="{yy + 5}">{ymax * t:.3g}</text><text x="{xx}" y="261" text-anchor="middle">{xmax * t:.3g}</text>'
        )
    for i, (name, points) in enumerate(lines):
        color = COLORS[i]
        items.append(
            f'<text x="{90 + i * 190}" y="51" fill="{color}" font-weight="650">{escape(name)}</text>'
        )
        if not points:
            continue
        coords = [
            (left + (right - left) * x / xmax, 239 - 164 * v / ymax) for x, v in points
        ]
        series = " ".join(f"{x:.2f},{v:.2f}" for x, v in coords)
        items.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" points="{series}"/>'
        )
        if len(coords) < 30:
            items.extend(
                f'<circle fill="{color}" cx="{x}" cy="{v}" r="3"/>' for x, v in coords
            )
    return (
        "".join(items)
        + f'<text x="478" y="285" text-anchor="middle">{escape(xlabel)}</text></g>'
    )


def build(rows, stats, info, folder):
    from .report import nearest

    fig = folder / "figures"
    fig.mkdir(exist_ok=True)
    images = []
    meta = json.loads((folder / "run.json").read_text())

    def save(name, title, top, low, caption, pilot=False):
        source = (
            "Day 5 · pilot blocks 3100–3109"
            if pilot
            else "Day 6 · blocks 4100–4129 · "
            + meta["policy"]
            + " · "
            + meta["started"][:19]
            + " UTC"
        )
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 710" font-family="Segoe UI, sans-serif" fill="#14324a" font-size="14"><title>{escape(title)}</title><rect width="920" height="710" fill="white"/><text x="28" y="38" font-size="25" font-weight="700">{escape(title)}</text><text x="28" y="64">{escape(source)}</text>'
            + panel(92, *top)
            + panel(398, *low)
            + "</svg>"
        )
        (fig / (name + ".svg")).write_text(svg, encoding="utf8")
        images.append(
            f'<figure><img src="figures/{name}.svg" alt="{escape(title)}"><figcaption>{escape(caption)}</figcaption></figure>'
        )

    labels = {"whole": "HTTP", "frozen": "Assisted policy"}
    group = {p: [r for r in rows if r["policy"] == p] for p in labels}
    primary = {p: [x for x in g if x["primary"] == "1"] for p, g in group.items()}

    def trajectory(resource, fn):
        bins = {}
        for r in group["frozen"]:
            if r["resource"] == resource and "window_count" in r:
                bins.setdefault(int(r["offset_ms"]) / 1000, []).append(fn(r))
        return [(x, statistics.mean(z)) for x, z in sorted(bins.items())]

    save(
        "01-demand",
        "Detection follows the burst",
        (
            "Mean rolling ten-second count",
            "Scheduled second",
            [
                (rid, trajectory(rid, lambda x: x["window_count"]))
                for rid in ["notice", "timetable"]
            ]
            + [("Entry threshold", [(0, 8), (100, 8)])],
        ),
        (
            "Share in assisted mode (%)",
            "Scheduled second",
            [
                (rid, trajectory(rid, lambda x: 100 * int(x["mode"] == "assisted")))
                for rid in ["notice", "timetable"]
            ],
            100,
        ),
        "Each point combines decisions at the same scheduled offset. The line between requests is interpolated. The separate live demo samples cooldown during silence.",
    )

    def cumulative(key, unit):
        result = []
        for p, g in primary.items():
            hist = [0] * 120
            for r in g:
                hist[(int(r["offset_ms"]) - 30000) // 250] += r[key] / unit / 30
            result.append((labels[p], [(i / 4, sum(hist[:i])) for i in range(121)]))
        return result

    save(
        "02-origin",
        "Origin cost during the hot interval",
        (
            "Cumulative issued MiB per block",
            "Seconds since burst began",
            cumulative("origin_bytes", 1048576),
        ),
        (
            "Cumulative GETs per block",
            "Seconds since burst began",
            cumulative("origin_gets", 1),
        ),
        "Receiver requests only. Each issued response is charged in full. The scorecard also includes a comparison charging two seed downloads per block.",
    )

    def percentiles(groups, key):
        lines = []
        for p, g in groups.items():
            times = [x[key] if x["outcome"] == "ok" else 15000 for x in g]
            lines.append(
                (labels[p], [(n, nearest(times, n / 100)) for n in range(1, 101)])
            )
        return lines

    save(
        "03-latency",
        "Time to a verified Open link",
        (
            "Scheduled to frame · milliseconds",
            "Percentile",
            percentiles(primary, "ready_ms"),
        ),
        ("Dispatch to frame · milliseconds", "Percentile", percentiles(primary, "ms")),
        "Hot arrivals only. Failures are assigned 15 seconds. The browser observes a second animation callback after enabling the link. The paired p95 ratio is calculated per block.",
    )
    throughput = []
    for policy, data in group.items():
        bins = [0.0] * 100
        for r in data:
            if r["outcome"] == "ok":
                i = int((int(r["offset_ms"]) + r["ready_ms"]) // 1000)
                if i < 100:
                    bins[i] += (r["peer"] + r["origin"]) / 1048576 / 30
        throughput.append((labels[policy], list(enumerate(bins))))
    controls = []
    for key in ["decision_ms", "rank_ms"]:
        xs = [x[key] for x in primary["frozen"] if x.get(key) is not None]
        controls.append(
            (key, [(i, nearest(xs, i / 100)) for i in range(1, 101)] if xs else [])
        )
    save(
        "04-control",
        "Verified throughput and control cost",
        (
            "MiB completed per second · mean across blocks",
            "Completion second",
            throughput,
        ),
        ("Decision and ranking · milliseconds", "Assisted arm percentile", controls),
        "Throughput groups transfers by completion. Decision time includes the load request and response. Ranking measures the local selector invocation.",
    )
    path = ROOT / "reports/day05/decisions.jsonl"
    if path.exists():
        rev = [
            r
            for r in map(json.loads, path.read_text().splitlines())
            if r["pattern"] == "reversal"
        ]

        def wave(fn):
            return [
                (
                    p,
                    [
                        (
                            i,
                            statistics.mean(
                                fn(r)
                                for r in rev
                                if r["policy"] == p and r["wave"] == i
                            ),
                        )
                        for i in range(1, 13)
                    ],
                )
                for p in ["random", "v1", "probe"]
            ]

        save(
            "05-reversal",
            "Learning after the faster sender switches",
            (
                "Faster peer chosen (%)",
                "Pilot wave",
                wave(lambda r: 100 * int(r.get("picked") == r["fast"])),
                100,
            ),
            ("Mean ready time · milliseconds", "Pilot wave", wave(lambda r: r["ms"])),
            "Pilot only. The faster sender switches after wave six. Each wave combines ten blocks and four receivers. This evidence is separate from confirmation.",
            True,
        )
    b = stats["burst"]

    def fmt(v, percent=False):
        if v is None:
            return "Inconclusive"
        return f"{v:.2%}" if percent else f"{v:.3f}"

    def ratio(key):
        return b[key]["upper95"] if isinstance(b[key], dict) else None

    cells = [
        ("Overall success", fmt(stats["all"]["frozen"]["success"], True)),
        ("Burst payload saved", fmt(b["origin_bytes_reduction"], True)),
        ("Burst GETs saved", fmt(b["origin_gets_reduction"], True)),
        ("p95 ratio · upper 95%", fmt(ratio("p95_ratio"))),
    ]
    cards = "".join(f"<div>{k}<strong>{v}</strong></div>" for k, v in cells)
    text = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ABED · Confirmation</title>
    <style>body{{font:16px/1.6 system-ui;background:#f0f5f7;color:#14324a;margin:4vw auto;max-width:940px;padding:0 4vw}}h1{{line-height:1.13}}section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px}}div,figure{{background:white;border-radius:12px;padding:15px;margin:0}}strong{{font-size:24px;display:block}}figure{{margin:22px 0}}img,video{{width:100%}}a{{color:#075e57}}figcaption{{color:#486379}}</style>
    <p>ABED &nbsp; / &nbsp; LOCAL CONFIRMATION</p><h1>Flash crowd delivery</h1><p>30 paired blocks · 9,300 scheduled arrivals · two workers over HTTPS · {meta["policy"]} versus whole HTTP</p>
    <section>{cards}</section><p>With both seed fetches charged, the burst payload reduction was {fmt(b["origin_bytes_reduction_seed_charged"], True)}. The upper latency ratio with unsuccessful loads assigned the deadline was {fmt(ratio("sensitivity_ratio"))}.</p>
    <p>These are measurements on one Windows host with a serialized 1 MiB/s origin. Physical Wi-Fi and mobile Safari require separate trials.</p>
    <a href="results.csv">Joined results</a> · <a href="scorecard.json">Intervals</a> · <a href="diagnostics.json">Diagnostics</a> · <a href="crosscheck.json">Independent check</a>
    {"".join(images)}</html>"""
    (folder / "index.html").write_text(text, encoding="utf8")
