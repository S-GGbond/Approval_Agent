import asyncio
import os
from pathlib import Path
from playwright.async_api import async_playwright

TOKEN = os.environ.get("MACC_TOKEN", "")
BASE = os.environ.get("MACC_BASE", "http://127.0.0.1:8799") + "/?token=" + TOKEN


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        await page.goto(BASE)
        await page.wait_for_selector("#approvalLayout:not([hidden])")
        assert await page.locator("#queueCount").inner_text() == "01"
        assert "npm test" in await page.locator("#commandText").inner_text()
        await page.locator("#detailsToggle").click()
        assert await page.locator("#detailsToggle").get_attribute("aria-expanded") == "true"
        assert "ui-review-session" in await page.locator("#requestDetails").inner_text()
        await page.locator("#eventsTab").click()
        await page.wait_for_selector("#eventsTabPanel:not([hidden])")
        assert "PreToolUse" in await page.locator("#fullEventList").inner_text()
        await page.locator("#approvalTab").click()
        await page.screenshot(path="design-demos/production-round2-desktop.png")

        await page.set_viewport_size({"width": 375, "height": 812})
        await page.wait_for_timeout(300)
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        for selector in ("#approveButton", "#rejectButton"):
            box = await page.locator(selector).bounding_box()
            assert box["height"] >= 44
        await page.screenshot(path="design-demos/production-round2-mobile.png")
        await page.locator("#approveButton").click()
        await page.wait_for_selector("#emptyState:not([hidden])")
        assert "已批准" in await page.locator("#emptySummary").inner_text()
        await page.screenshot(path="design-demos/production-empty-mobile.png")

        bad = await browser.new_page(viewport={"width": 375, "height": 812})
        await bad.goto("http://127.0.0.1:8799/?token=wrong")
        await bad.wait_for_selector("#offlineBanner:not([hidden])")
        assert "连接失败" in await bad.locator("#connectionLabel").inner_text()
        assert not errors, errors
        await browser.close()
        print("UI_DESKTOP_MOBILE_INTERACTIONS_PASS")


if __name__ == "__main__":
    asyncio.run(main())