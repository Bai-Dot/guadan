"""Shared login form helpers for Korean marketplaces."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from playwright.async_api import Page


async def try_fill_login(
    page: Page,
    *,
    username: str,
    password: str,
    login_urls: list[str],
) -> bool:
    """Navigate to login pages and attempt to fill + submit. Returns True if submitted."""
    if not username or not password:
        return False

    for url in login_urls:
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception:
            continue
        await asyncio.sleep(1.0)

        user_sels = [
            "input[name='user_id']",
            "input[name='userid']",
            "input[name='userId']",
            "input[name='mb_id']",
            "input[name='id']",
            "input[name='login_id']",
            "input[id*='user' i]",
            "input[id*='login' i]",
            "input[type='text']",
            "input[type='email']",
        ]
        pass_sels = [
            "input[name='user_password']",
            "input[name='password']",
            "input[name='passwd']",
            "input[name='user_pw']",
            "input[name='userPw']",
            "input[name='mb_password']",
            "input[type='password']",
        ]

        user_el = None
        for sel in user_sels:
            loc = page.locator(sel).first
            try:
                if await loc.count() > 0 and await loc.is_visible():
                    user_el = loc
                    break
            except Exception:
                continue
        pass_el = None
        for sel in pass_sels:
            loc = page.locator(sel).first
            try:
                if await loc.count() > 0 and await loc.is_visible():
                    pass_el = loc
                    break
            except Exception:
                continue

        if not user_el or not pass_el:
            # try click login entry then re-scan
            try:
                entry = page.locator("a, button").filter(
                    has_text=re.compile(r"로그인|Login|登入|登录")
                ).first
                if await entry.count() > 0:
                    await entry.click()
                    await asyncio.sleep(1.2)
                    continue
            except Exception:
                pass
            continue

        try:
            await user_el.fill("")
            await user_el.fill(username)
            await pass_el.fill("")
            await pass_el.fill(password)
            await asyncio.sleep(0.3)

            submit = page.locator(
                "button[type='submit'], input[type='submit'], button, a, input[type='button']"
            ).filter(has_text=re.compile(r"로그인|Login|登入|登录|확인"))
            if await submit.count() > 0:
                await submit.first.click()
            else:
                await pass_el.press("Enter")
            await asyncio.sleep(2.5)
            return True
        except Exception:
            continue
    return False


async def wait_until_logged_in(
    check_fn,
    *,
    timeout_sec: int = 240,
    interval: float = 3.0,
) -> dict[str, Any]:
    """Poll login state. check_fn must NOT navigate/reload the page."""
    steps = max(1, int(timeout_sec / interval))
    last: dict[str, Any] = {}
    for _ in range(steps):
        last = await check_fn()
        if last.get("logged_in"):
            return last
        await asyncio.sleep(interval)
    return last or await check_fn()
