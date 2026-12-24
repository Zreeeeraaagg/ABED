import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labstack import Lab, ROOT, wait, get
from playwright.sync_api import sync_playwright, expect

day = 5
(ROOT / f"reports/day0{day}").mkdir(parents=True, exist_ok=True)
with Lab() as lab, sync_playwright() as w:
    u, _ = lab.worker(8030 + day)
    b = w.chromium.launch()
    p = b.new_page()
    p.goto(u)
    p.check("#share")
    expect(p.locator("#sharing")).to_contain_text("Connected")
    for i in range(8):
        p.click("#load")
        expect(p.locator("#source")).to_have_text("Local cache" if i else "Origin")
    expect(p.locator("#tracker")).to_contain_text("assisted")
    for width in (320, 390, 1280):
        p.set_viewport_size(dict(width=width, height=900))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.screenshot(path=ROOT / f"reports/day0{day}/dashboard.png", full_page=True)
    p.uncheck("#share")
    wait(lambda: get(u)["sessions"] == 0)
    path = ROOT / "reports"
    p.goto((path / "index.html").as_uri())
    for width in (320, 390, 1280):
        p.set_viewport_size(dict(width=width, height=900))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    links = p.locator("a").evaluate_all("els=>els.map(a=>a.getAttribute('href'))")
    assert all((path / x).is_file() for x in links)
    print(u, len(links), "links verified. UI and reports fit 320, 390, 1280.")
    b.close()
