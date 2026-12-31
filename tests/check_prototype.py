"""只检查第一阶段离线原型，在隔离的 Chrome 窗口中使用预设样例。"""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "原型演示.html").as_uri()
INITIAL = ["有依据", "与证据矛盾", "证据不足", "证据不足"]
PASSED = ["有依据"] * 4


def check_flow(page, width, height, screenshots):
    page.set_viewport_size({"width": width, "height": height})

    def click(name):
        page.locator("#" + name).click()

    def expect(labels):
        seen = page.locator("#claims .pill").all_inner_texts()
        assert seen == labels, (width, seen, labels)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width

    def capture(name):
        if screenshots and width == 1366:
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=screenshots / (name + ".png"), full_page=True)

    # T02、T03、T08　保留正确读数，只修订 B，两个推断仍然缺少依据。
    click("reset")
    expect(INITIAL)
    capture("01-初稿核查")
    click("row0")
    assert "50%" in page.locator(".formula").inner_text()
    click("row1")
    assert "10%" in page.locator(".formula").inner_text()
    click("apply")
    expect(["有依据", "待复核", "证据不足", "证据不足"])
    click("check")
    expect(PASSED[:2] + INITIAL[2:])
    assert "10%" in page.locator("#row1 .sentence").inner_text()

    # T04、T05　检查范围收窄和指标修正后留下的实际文字。
    click("row2")
    click("apply")
    click("row3")
    click("apply")
    click("check")
    expect(PASSED)
    assert "两块样屏" in page.locator("#row2 .sentence").inner_text()
    assert "没有测量整机续航" in page.locator("#row3 .sentence").inner_text()
    click("compare")
    assert page.locator("#versions").is_visible()
    assert page.locator("#versions .changed").count() == 3
    if screenshots and width == 1366:
        page.locator("#versions").screenshot(path=screenshots / "02-稿件对照.png")
    click("close")

    # T06　移除记录再恢复。只影响 02、03，恢复后两条都须再次核查。
    click("sourceB")
    click("check")
    expect(["有依据", "来源不可用", "来源不可用", "有依据"])
    assert page.locator("#apply").count() == 0
    capture("03-缺少记录")
    click("sourceB")
    expect(["有依据", "待复核", "待复核", "有依据"])
    click("check")
    expect(PASSED)

    # T07　撤回并复核，恢复原来的数值问题。
    click("row1")
    click("undo")
    expect(["有依据", "待复核", "有依据", "有依据"])
    click("check")
    expect(["有依据", "与证据矛盾", "有依据", "有依据"])
    click("reset")
    expect(INITIAL)
    print(f"{width} × {height}  T02–T08 通过")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", action="store_true", help="同时更新 docs/screenshots 中的三张原型截图")
    screenshots = ROOT / "docs" / "screenshots" if parser.parse_args().screenshots else None
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True,
                                     args=["--disable-background-networking"])
        try:
            context = browser.new_context(offline=True)
            page = context.new_page()
            page.set_default_timeout(4000)
            errors, external = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: external.append(req.url) if req.url != PAGE else None)
            page.goto(PAGE)
            for size in [(1366, 768), (1024, 768), (800, 780), (390, 844), (320, 720)]:
                check_flow(page, *size, screenshots)
            assert not errors, errors
            assert not external, external
            print("离线演示页面通过检查，未发现额外资源请求或脚本错误。")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
