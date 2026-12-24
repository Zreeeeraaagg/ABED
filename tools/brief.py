"""Publish the local review page from the sealed trial, without changing its outputs."""

from html import escape
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "reports/day06"


def read(name):
    return json.loads((OUT / name).read_text(encoding="utf8"))


def main():
    score = read("scorecard.json")
    burst, all_rows = score["burst"], score["all"]
    counts = read("diagnostics.json")
    panels = [
        (
            "01-demand",
            "The detector follows each file separately. The quiet timetable should stay normal.",
        ),
        (
            "02-origin",
            "Compare hot-interval GETs and issued payload. Warm-up costs are accounted for separately.",
        ),
        (
            "03-latency",
            "Latency runs from the scheduled start to the frame proxy. Dispatch-to-ready excludes launch delay.",
        ),
        (
            "04-control",
            "Throughput counts verified deliveries. Control includes the time to receive the load decision.",
        ),
        (
            "05-reversal",
            "Day 5 pilot only. The lower-delay sender changes after wave six. AACE can be slower than random here.",
        ),
    ]
    charts = "".join(
        f'<figure><a href="figures/{k}.svg"><img src="figures/{k}.svg" alt="{escape(v)}"></a><figcaption>{escape(v)}</figcaption></figure>'
        for k, v in panels
    )
    comparisons = []
    for profile in ["unpredictable", "cold", "line-rate", "eight", "churn", "reversal"]:
        rel = "challenges/" + profile
        d = read(rel + "/diagnostics.json")
        w, a = d["whole"], d["frozen"]
        saved = 1 - a["origin"] / w["origin"]
        comparisons.append(
            f'<tr><td><a href="{rel}/results.csv">{profile}</a></td><td>{w["success"]} / {a["success"]}</td><td>{saved:.1%}</td><td>{w["scheduled_ms"]["95"]:.0f} / {a["scheduled_ms"]["95"]:.0f}</td></tr>'
        )
    table = "".join(comparisons)
    w, a = counts["whole"], counts["frozen"]
    stress = read("stress.json")
    late = sum(w["outcomes"].get(k, 0) for k in ["timeout", "missed", "failed"])
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>ABED · Flash crowd review</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f0f5f7;color:#102f45;font:16px/1.52 'Segoe UI',system-ui,sans-serif}}
main{{max-width:1000px;padding:24px 4vw 60px;margin:auto}}
a{{color:#006759;text-underline-offset:3px}}header,nav,section{{display:flex;gap:16px;flex-wrap:wrap;align-items:center}}header{{justify-content:space-between;border-bottom:1px solid #b8d2d4;padding-bottom:14px}}
b{{color:#006759}}h1{{font-size:clamp(34px,5vw,58px);line-height:1.02;letter-spacing:-.045em;margin:36px 0 14px}}h2{{margin:28px 0 8px;letter-spacing:-.025em}}
p{{max-width:80ch}}section{{align-items:stretch}}article{{flex:1 1 175px;padding:18px;background:#102f45;color:#eff7fe;border-radius:14px}}strong{{display:block;font-size:28px;color:#53e0bd}}
video,img{{max-width:100%;display:block;width:100%;border-radius:12px}}
figure,.scroll{{margin:16px 0;background:white;border-radius:12px;overflow:auto}}figcaption{{padding:0 20px 20px}}table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}td,th{{padding:12px;text-align:right;border-bottom:1px solid #dbe8ef}}td:first-child,th:first-child{{text-align:left}}tr:hover{{background:#edf9f6}}
aside{{padding:14px 18px;background:#fff4dd;border-left:4px solid #dc8635;border-radius:6px}}small{{display:block;font-size:14px;color:#425f71;margin:14px 0}}
</style><main>
<header><b>ABED &nbsp; / &nbsp; GROUP 5</b><nav><a href="#demo">Demo</a><a href="#profiles">Extra trials</a><a href="#plots">Figures</a><a href="acceptance.md">Sign-off</a></nav></header>
<h1>Flash crowd delivery</h1>
<p>30 paired blocks on one Windows host. Four browser contexts receive a 256 KiB notice from a serialized 1 MiB/s origin or from two opt-in peers behind a two-worker HTTPS gateway.</p>
<section><article>Assisted success<strong>{a["success"]:,} / {a["n"]:,}</strong></article><article>HTTP success<strong>{w["success"]:,} / {w["n"]:,}</strong></article><article>Burst bytes saved<strong>{burst["origin_bytes_reduction"]:.1%}</strong></article><article>p95 ratio upper bound<strong>{burst["p95_ratio"]["upper95"]:.3f}</strong></article></section>
<p>During the burst, origin GETs fell from {burst["whole"]["origin_gets"]:,} to {burst["frozen"]["origin_gets"]:,}. Charging both seed downloads per assisted arm leaves {burst["origin_bytes_reduction_seed_charged"]:.2%} payload savings. The paired latency target is an upper bound of 1.10.</p>
<aside>HTTP had {late} unsuccessful arrival outside the burst. Its payload remains charged. The all-load sensitivity analysis substitutes 15 seconds for every unsuccessful arrival and gives a ratio upper bound of {all_rows["sensitivity_ratio"]["upper95"]:.3f}. <a href="events/4102-2.jsonl">Inspect block 4102</a></aside>
<h2 id="demo">Watch the detector respond</h2>
<p>At eight loads in ten seconds, watch the active count, mode and verified peer bytes. The seed withdraws and the next request uses HTTP. Recovery requires 15 seconds at three or fewer loads.</p>
<video controls preload="metadata" poster="burst.png" src="demo.webm" aria-label="Two recorded live burst demonstrations"></video>
<small>Silent recording · <a href="demo-trace.json">Timed transcript</a> · <a href="comparison.png">Sender reversal</a> · <a href="recovered.png">Recovered state</a></small>
<p>In the stress run, {sum(r["control"] for r in stress):,} demand observations included deliberate retries. Each wave served eight verified browser requests and returned to normal within {max(r["cooldown"][-1]["t"] for r in stress):.1f} seconds of its start. <a href="stress.json">Stress timeline</a></p>
<h2 id="profiles">When does HTTP win?</h2>
<p>One extra pair per condition. Each arm schedules 155 requests. Values show HTTP first and assistance second. Savings cover all arrivals before seed charges. Low HTTP latency can outweigh the cost of setting up a channel.</p>
<div class="scroll"><table><thead><tr><th>Profile</th><th>Successful</th><th>Bytes saved</th><th>p95 of successes (ms)</th></tr></thead><tbody>{table}</tbody></table></div>
<aside>The reversal arm had 17 deadline misses after a 13.35-second gap between logged events. The stall began before the planned speed switch. This comparison is inconclusive. Inspect the separate <a href="replays/reversal/comparison.json">reversal replays</a> and <a href="replays/whole/comparison.json">HTTP replays</a>. They do not replace the original measurements.</aside>\n<h2 id="plots">Evidence</h2><nav><a href="results.csv">9,300 arrivals</a><a href="scorecard.json">Estimates</a><a href="crosscheck.json">Independent check</a><a href="gateway.json">Recovery</a><a href="run.json">Build</a></nav>
{charts}<small>Local experiments only. Physical campus Wi-Fi, Safari hardware and a running Compose deployment still need independent verification.</small></main></html>"""
    (OUT / "release.html").write_text(page, encoding="utf8")


if __name__ == "__main__":
    main()
