"""Rehearse the real timeline on an isolated gateway. No global trust changes."""

from pathlib import Path
import argparse
import json
import time
import os
from playwright.sync_api import sync_playwright, expect
from ops.stack import Stack


def run(record=False, headless=False, repeats=1):
    out = Path("reports/day06")
    out.mkdir(exist_ok=True, parents=True)
    with Stack() as stack, sync_playwright() as pw:
        url = stack.start()
        channel = None
        if not headless and not Path(pw.chromium.executable_path).is_file():
            edge = (
                Path(os.environ.get("ProgramFiles(x86)", ""))
                / "Microsoft/Edge/Application/msedge.exe"
            )
            if edge.is_file():
                channel = "msedge"
            else:
                print(
                    "No desktop browser installed. Running the headless shell.",
                    flush=True,
                )
                headless = True
        browser = pw.chromium.launch(
            headless=headless, args=stack.args, channel=channel
        )
        size = {"width": 1366, "height": 900}
        options = (
            dict(record_video_dir=str(out / "video"), record_video_size=size)
            if record
            else {}
        )
        ctx = browser.new_context(viewport=size, **options)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url + "/static/demo.html")
        log = []
        for trial in range(repeats):
            expect(page.locator("#go")).to_be_enabled(timeout=35000)
            page.click("#go")
            start = time.monotonic()
            seen = set()
            captured = False
            while time.monotonic() - start < 68:
                row = page.evaluate(
                    """()=>Object.fromEntries(['count','state','detail','peer','origin','done','holders','epoch','other','cache','trigger'].map(k=>[k,document.getElementById(k).textContent]))"""
                )
                row.update(elapsed=round(time.monotonic() - start, 2), trial=trial)
                if row["trigger"] and row["peer"] != "0 B" and int(row["done"]) < 27:
                    assert row["state"] != "Normal", row
                log.append(row)
                status = row["state"]
                if status not in seen:
                    print(row["elapsed"], status, row["count"], row["peer"], flush=True)
                    seen.add(status)
                if (
                    not captured
                    and status == "Mitigation active"
                    and int(row["done"]) >= 20
                ):
                    page.screenshot(path=out / "burst.png", full_page=True)
                    captured = True
                result = page.locator("#go").get_attribute("data-result")
                if result in ("pass", "failed"):
                    break
                page.wait_for_timeout(260)
            (out / "demo-trace.json").write_text(json.dumps(log, indent=1))
            page.screenshot(path=out / "recovered.png", full_page=True)
            assert captured and row["trigger"].startswith("Flash detected"), row
            assert result == "pass" and not errors, (row, errors)
            assert "Mitigation active" in seen and "Flash · HTTP fallback" in seen, seen
            assert (
                row["state"] == "Normal"
                and row["done"] == "27"
                and row["other"] == "normal"
            ), row
            assert not stack.read()["busy"] and not stack.read()["sessions"]
            page.wait_for_timeout(1800)
        for width in [320, 390, 1280]:
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        video = page.video
        ctx.close()
        if record:
            video.save_as(out / "demo.webm")
            video.delete()
        browser.close()
        assert not errors, errors
        print(
            "PASS live burst, assisted transfers, withdrawal, HTTP recovery and cooldown",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--repeat", type=int, default=1)
    a = parser.parse_args()
    if a.repeat < 1:
        parser.error("--repeat must be positive")
    run(a.record, a.headless, a.repeat)
