"""Exercise both frontends against a disposable two-worker stack."""

import asyncio
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright, expect
from labstack import Lab, port, ROOT
from ops.campus import services

out = Path("reports/campus")
out.mkdir(exist_ok=True)


def capture(page, name):
    page.screenshot(path=out / (name + ".png"), full_page=True, animations="disabled")


def viewport(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(350)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
        page.url,
        width,
    )


def test(origin, desk):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            portal = browser.new_page(viewport={"width": 1366, "height": 900})
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            for tab in [portal, page]:
                tab.on("pageerror", lambda error: errors.append(str(error)))
                tab.on(
                    "console",
                    lambda message: errors.append(message.text)
                    if message.type == "error"
                    else None,
                )
            page.goto(desk)
            expect(page.locator("#live")).to_have_text("Live")
            portal.goto(origin)
            expect(portal.locator("#connection")).to_have_text("Connected")
            expect(page.locator("#browsers")).to_have_text("1")
            capture(portal, "portal")
            capture(page, "board")
            portal.click("#timetable")
            expect(portal.locator("#state")).to_have_text("Verified")
            with portal.expect_download() as dl:
                portal.click("#save")
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / "save.pdf"
                dl.value.save_as(file)
                assert file.read_bytes() == (ROOT / "assets/timetable.pdf").read_bytes()
            assert not portal.evaluate(
                "performance.getEntriesByType('resource').some(r=>r.name.includes('/static/sdk/'))"
            )
            portal.click("#sdk")
            for name in ["timetable", "timetable", "sample1m", "sample8m", "notice"]:
                portal.click("#" + name)
                expect(portal.locator("#state")).to_have_text("Verified", timeout=50000)
                if name == "timetable":
                    print(portal.inner_text("#details"), flush=True)
            portal.click("#notice")
            expect(portal.locator("#details")).to_contain_text("Local cache")
            portal.click("#direct")
            portal.click("#theme")
            viewport(portal, 375, 812)
            capture(portal, "portal-mobile")
            portal.close()
            print(
                "PASS direct PDF save, SDK samples, warm cache and mobile portal",
                flush=True,
            )
            page.click("#theme")
            viewport(page, 375, 812)
            capture(page, "mobile")
            viewport(page, 1366, 900)
            page.click("#theme")
            page.click("#present")
            expect(page.locator("#present")).to_have_attribute("aria-pressed", "true")
            page.wait_for_function("!!document.fullscreenElement")
            for button in page.locator(".expand").all():
                button.click()
                expect(page.locator(".expanded")).to_have_count(1)
                button.click()
                expect(page.locator(".expanded")).to_have_count(0)
            page.click("#present")
            page.wait_for_function("!document.fullscreenElement")
            print(
                "PASS themes, layout, presentation and all six enlarged panels",
                flush=True,
            )
            page.select_option("#threshold", "5")
            expect(page.locator("#step")).to_have_text("Start 5 requests")
            page.select_option("#count", "7")
            page.click("#step")
            expect(page.locator("#next")).to_be_visible(timeout=55000)
            expect(page.locator("#active")).to_have_text("5")
            expect(page.locator("#mode")).to_have_text("At threshold")
            page.click("#next")
            expect(page.locator("#mode")).to_have_text("Flash crowd detected")
            page.click("#stop")
            expect(page.locator("#phase")).to_contain_text(
                "Trial stopped", timeout=25000
            )
            page.click("#reset")
            expect(page.locator("#active")).to_have_text("0")
            page.select_option("#threshold", "8")
            expect(page.locator("#step")).to_have_text("Start 8 requests")
            page.select_option("#count", "12")
            print(
                "PASS customized threshold, manual crossing, stop and reset", flush=True
            )
            page.click("#compare")
            expect(page.locator("#phase")).to_contain_text("Direct HTTP", timeout=50000)
            expect(page.locator("#mode")).to_have_text("At threshold", timeout=30000)
            expect(page.locator("#mode")).to_have_text("Flash crowd detected")
            page.click("#present")
            capture(page, "presentation")
            expect(page.locator("#mode")).to_have_text("Recovering", timeout=20000)
            page.click("#present")
            expect(page.locator("#log")).to_contain_text("Mitigation active")
            expect(page.locator("#clients")).to_contain_text("✓")
            expect(page.locator("#phase")).to_contain_text(
                "Run complete", timeout=28000
            )
            expect(page.locator("#mode")).to_have_text("Normal")
            expect(page.locator("#log")).to_contain_text("Recovered automatically")
            expect(page.locator("#clients tr")).to_have_count(14)
            expect(page.locator("#verified")).to_have_text("12")
            expect(page.locator("#seed")).to_contain_text("including setup")
            expect(page.locator("#browsers")).to_have_text("0")
            expect(page.locator("#milestones .done")).to_have_count(3)
            expect(page.locator("#routing")).to_contain_text("worker 1")
            page.click("#rate")
            expect(page.locator("#bandLabel")).to_contain_text("KiB/s")
            expect(page.locator("#bytes .plot svg")).to_have_count(1)
            page.click("#rate")
            page.evaluate("window.scrollTo(0,0)")
            capture(page, "results")
            page.click("#reset")
            expect(page.locator("#phase")).to_contain_text("Ready for downloads")
            page.click("#burst")
            expect(page.locator("#mode")).to_have_text("At threshold", timeout=50000)
            expect(page.locator("#active")).to_have_text("8")
            expect(page.locator("#mode")).to_have_text("Flash crowd detected")
            expect(page.locator("#active")).to_have_text("9")
            page.reload()
            expect(page.locator("#live")).to_have_text("Live")
            expect(page.locator("#phase")).to_contain_text(
                "Run complete", timeout=45000
            )
            expect(page.locator("#milestones .done")).to_have_count(3)
            print(
                "PASS automatic burst, dashboard reconnect, rate and volume graphs",
                flush=True,
            )
            assert not errors, errors
            print(
                "PASS matched trial, detection, AACE, mitigation, recovery and clean console",
                flush=True,
            )
        finally:
            if errors:
                print("Page errors", errors, flush=True)
            browser.close()


async def main():
    with Lab() as lab:
        async with services(lab, port(), port()) as s:
            await asyncio.to_thread(test, s.origin, s.desk)


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
