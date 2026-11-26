import asyncio
import json
import os
import urllib.request
from playwright.async_api import async_playwright

TOKEN = os.environ.get("MACC_TOKEN", "")
BASE = os.environ.get("MACC_BASE", "http://127.0.0.1:8700")


def api(path, payload=None):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"x-hook-token": TOKEN, "content-type": "application/json"},
        method="POST" if payload is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())


async def main():
    pending = await asyncio.to_thread(api, "/api/hooks/pending")
    assert not pending
    hook = asyncio.create_task(asyncio.to_thread(api, "/api/hooks/codebuddy/PreToolUse", {
        "session_id": "traffic-light-check",
        "tool_name": "Bash",
        "tool_input": {"command": "echo traffic-light-check"},
        "cwd": "/tmp",
        "hook_event_name": "PreToolUse",
    }))
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        await page.goto(BASE + "/?token=" + TOKEN)
        await page.wait_for_selector("#trafficYellow.on", timeout=10000)
        assert "有待审批" in await page.locator("#trafficLights").get_attribute("aria-label")
        await page.screenshot(path="design-demos/production-traffic-yellow.png")
        current = (await asyncio.to_thread(api, "/api/hooks/pending"))[0]
        await asyncio.to_thread(api, "/api/hooks/decisions/" + current["id"], {"behavior": "allow", "reason": "traffic light test"})
        await page.wait_for_selector("#trafficGreen.on", timeout=10000)
        assert "正常空闲" in await page.locator("#trafficLights").get_attribute("aria-label")
        await page.screenshot(path="design-demos/production-traffic-green.png")
        await page.goto(BASE + "/?token=wrong")
        await page.wait_for_selector("#trafficRed.on", timeout=10000)
        assert "连接异常" in await page.locator("#trafficLights").get_attribute("aria-label")
        await browser.close()
    await hook
    print("TRAFFIC_LIGHTS_RED_YELLOW_GREEN_PASS")


if __name__ == "__main__":
    asyncio.run(main())