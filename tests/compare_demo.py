"""Check opt-in, cancellation, both sender labels, real bytes, turnover and cleanup."""

from workers import Lab, ROOT, get, wait, sync_playwright, expect

out = ROOT / "reports/day06"
out.mkdir(exist_ok=True, parents=True)
with Lab() as lab, sync_playwright() as pw:
    url, _ = lab.worker()
    browser = pw.chromium.launch()
    p = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(url + "/static/compare.html")
    assert get(url)["holders"] == 0
    p.click("#run")
    wait(lambda: get(url)["holders"] == 2)
    p.click("#stop")
    expect(p.locator("#run")).to_be_enabled()
    wait(lambda: get(url)["sessions"] == 0)
    p.click("#run")
    expect(p.locator("#run")).to_have_attribute(
        "data-result", "complete", timeout=50000
    )
    assert p.locator("#waves div").count() == 12
    assert set(p.locator("#waves div").all_text_contents()) == {"A", "B"}
    assert p.locator("#payload").inner_text() == "3072 KiB"
    assert not errors, errors
    wait(lambda: get(url)["sessions"] == 0 and get(url)["busy"] == 0)
    p.screenshot(path=out / "comparison.png", full_page=True)
    for width in (320, 390, 1280):
        p.set_viewport_size({"width": width, "height": 880})
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(
        "PASS sender reversal",
        p.locator("#wins").inner_text(),
        "faster, 12 verified peer downloads",
    )
    browser.close()
