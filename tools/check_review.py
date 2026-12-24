"""Validate review links, responsive layouts, images, playback and demo state transitions."""

import json
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "reports/day06"


def main():
    trace = json.loads((OUT / "demo-trace.json").read_text())
    trials = sorted({r["trial"] for r in trace})
    for trial in trials:
        samples = [r for r in trace if r["trial"] == trial]
        assert samples[-1]["state"] == "Normal" and samples[-1]["done"] == "27"
        hit = next(r for r in samples if r["trigger"])
        peer = next(r for r in samples if r["state"] == "Mitigation active")
        rescue = next(r for r in samples if r["state"] == "Flash · HTTP fallback")
        cool = next(r for r in samples if r["state"].startswith("Cooling"))
        assert hit["elapsed"] <= peer["elapsed"] < rescue["elapsed"] < cool["elapsed"]
        assert all(r["other"] == "normal" for r in samples)
        print(
            "Trial",
            trial + 1,
            hit["trigger"],
            "peer",
            peer["elapsed"],
            "rescue",
            rescue["elapsed"],
            "normal",
            samples[-1]["elapsed"],
        )
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        p = b.new_page()
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto((OUT / "release.html").as_uri())
        links = p.locator("a").evaluate_all(
            "items=>items.map(a=>a.getAttribute('href'))"
        )
        for link in links:
            if link.startswith("#"):
                assert p.locator(link).count() == 1
            else:
                assert (OUT / link).is_file(), link
        p.wait_for_function(
            "Array.from(document.images).every(i=>i.complete && i.naturalWidth>0)"
        )
        assert p.locator("img").count() == 5
        for width in [320, 390, 1366]:
            p.set_viewport_size(dict(width=width, height=910))
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        p.screenshot(path=OUT / "review.png")
        p.locator("video").evaluate("async v=>{v.muted=true;await v.play()}")
        p.wait_for_function("document.querySelector('video').currentTime>0.5")
        size = p.locator("video").evaluate("v=>[v.videoWidth,v.videoHeight]")
        assert size == [1366, 900] and not errors, (errors, size)
        b.close()
        print(
            "PASS video playback",
            size,
            "links",
            len(links),
            "images 5, widths 320, 390 and 1366",
        )


if __name__ == "__main__":
    main()
