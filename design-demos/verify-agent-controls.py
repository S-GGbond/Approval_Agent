import asyncio
import json
import os
import urllib.request
from playwright.async_api import async_playwright

TOKEN = os.environ.get("MACC_TOKEN", "")
BASE = os.environ.get("MACC_BASE", "http://127.0.0.1:8700")


def api(path, payload=None, method=None):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"x-hook-token": TOKEN, "content-type": "application/json"},
        method=method or ("POST" if payload is not None else "GET"),
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def hook(agent, tool, target):
    tool_input = {"command": target} if tool == "Bash" else {"file_path": target}
    return api(f"/api/hooks/{agent}/PreToolUse", {
        "session_id": f"controls-{agent}",
        "tool_name": tool,
        "tool_input": tool_input,
        "cwd": "/tmp",
        "hook_event_name": "PreToolUse",
    })


async def main():
    await asyncio.to_thread(api, "/api/hooks/auto-rules", {
        "rules": {"codebuddy": {"mode": "manual"}, "claude": {"mode": "manual"}}
    }, "PUT")
    tasks = [
        asyncio.create_task(asyncio.to_thread(hook, "codebuddy", "Bash", "echo codebuddy-batch")),
        asyncio.create_task(asyncio.to_thread(hook, "claude", "Bash", "echo claude-batch")),
    ]
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        await page.goto(BASE + "/?token=" + TOKEN)
        await page.wait_for_function("document.getElementById('headerCount').textContent === '2'")
        await page.locator('#agentFilters [data-agent="claude"]').click()
        assert await page.locator("#queueCount").inner_text() == "01"
        assert "claude-batch" in await page.locator("#commandText").inner_text()
        await page.screenshot(path="design-demos/production-agent-filter.png")
        await page.locator("#batchApproveButton").click()
        await page.wait_for_selector("#confirmBackdrop:not([hidden])")
        assert "1 条" in await page.locator("#confirmMessage").inner_text()
        await page.locator("#confirmOk").click()
        await page.wait_for_function("document.getElementById('headerCount').textContent === '1'")
        assert len(await asyncio.to_thread(api, "/api/hooks/pending")) == 1
        await page.locator('#agentFilters [data-agent="all"]').click()
        await page.locator("#batchApproveButton").click()
        await page.wait_for_selector("#confirmBackdrop:not([hidden])")
        await page.locator("#confirmOk").click()
        await page.wait_for_function("document.getElementById('headerCount').textContent === '0'")
        await asyncio.gather(*tasks)
        assert not await asyncio.to_thread(api, "/api/hooks/pending")

        await page.locator("#settingsButton").click()
        await page.wait_for_selector("#settingsBackdrop:not([hidden])")
        await page.locator('input[data-agent="codebuddy"][value="read_only"]').check()
        await page.locator("#settingsSave").click()
        await page.wait_for_selector("#settingsBackdrop", state="hidden")
        automatic_read = await asyncio.to_thread(hook, "codebuddy", "Read", "/tmp/example.txt")
        assert automatic_read["hookSpecificOutput"]["permissionDecision"] == "allow"
        manual_bash = asyncio.create_task(asyncio.to_thread(hook, "codebuddy", "Bash", "echo still-manual"))
        await page.wait_for_function("document.getElementById('headerCount').textContent === '1'")
        current = (await asyncio.to_thread(api, "/api/hooks/pending"))[0]
        await asyncio.to_thread(api, "/api/hooks/decisions/" + current["id"], {"behavior": "allow", "reason": "controls test"})
        await manual_bash

        await page.locator("#settingsButton").click()
        await page.locator('input[data-agent="claude"][value="all"]').check()
        await page.locator("#settingsSave").click()
        await page.wait_for_selector("#confirmBackdrop:not([hidden])")
        assert "高危" in await page.locator("#confirmMessage").inner_text()
        await page.locator("#confirmOk").click()
        await page.wait_for_selector("#settingsBackdrop", state="hidden")
        automatic_bash = await asyncio.to_thread(hook, "claude", "Bash", "echo auto-all-test")
        assert automatic_bash["hookSpecificOutput"]["permissionDecision"] == "allow"
        rules = await asyncio.to_thread(api, "/api/hooks/auto-rules")
        assert len(rules["recent_auto"]) >= 2

        await page.locator("#settingsButton").click()
        await page.wait_for_selector("#autoActivityList")
        assert "auto-approved" in await page.locator("#autoActivityList").inner_text()
        await page.screenshot(path="design-demos/production-auto-settings.png")
        await page.locator("#settingsClose").click()

        mobile_task = asyncio.create_task(asyncio.to_thread(hook, "codebuddy", "Bash", "echo mobile-agent"))
        await page.set_viewport_size({"width": 375, "height": 812})
        await page.wait_for_function("document.getElementById('headerCount').textContent === '1'")
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        await page.screenshot(path="design-demos/production-agent-mobile.png")
        await page.locator("#settingsButton").click()
        await page.wait_for_selector("#settingsBackdrop:not([hidden])")
        assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        await page.locator("#settingsClose").click()
        current = (await asyncio.to_thread(api, "/api/hooks/pending"))[0]
        await asyncio.to_thread(api, "/api/hooks/decisions/" + current["id"], {"behavior": "allow", "reason": "mobile test"})
        await mobile_task
        assert not errors, errors
        await browser.close()
    await asyncio.to_thread(api, "/api/hooks/auto-rules", {
        "rules": {"codebuddy": {"mode": "manual"}, "claude": {"mode": "manual"}}
    }, "PUT")
    print("AGENT_FILTER_BATCH_AUTO_RULES_MOBILE_PASS")


if __name__ == "__main__":
    asyncio.run(main())