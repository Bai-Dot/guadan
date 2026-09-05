"""Shared login form helpers for Korean marketplaces."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from playwright.async_api import Frame, Page

_USER_SELS = [
    "input[name='user_id']",
    "input[name='userid']",
    "input[name='userId']",
    "input[name='mb_id']",
    "input[name='id']",
    "input[name='login_id']",
    "input[name='mem_id']",
    "input[id='user_id']",
    "input[id*='user' i]",
    "input[id*='login' i]",
    "input[type='text']",
    "input[type='email']",
]
_PASS_SELS = [
    "input[name='user_password']",
    "input[name='password']",
    "input[name='passwd']",
    "input[name='user_pw']",
    "input[name='userPw']",
    "input[name='mb_password']",
    "input[id='user_password']",
    "input[id='password']",
    "input[type='password']",
]


def _scopes(page: Page) -> list[Page | Frame]:
    """Main page first, then iframes (login forms often sit in frames)."""
    out: list[Page | Frame] = [page]
    try:
        for fr in page.frames:
            if fr is page.main_frame:
                continue
            out.append(fr)
    except Exception:
        pass
    return out


async def _find_visible(scope: Page | Frame, selectors: list[str]):
    for sel in selectors:
        loc = scope.locator(sel).first
        try:
            if await loc.count() <= 0:
                continue
            # attached but briefly hidden → wait a bit
            try:
                await loc.wait_for(state="visible", timeout=2500)
            except Exception:
                if not await loc.is_visible():
                    continue
            return loc
        except Exception:
            continue
    return None


async def _type_value(loc, value: str) -> None:
    """Fill that also works on picky/React-controlled inputs."""
    await loc.click(timeout=5000)
    try:
        await loc.fill("")
    except Exception:
        pass
    try:
        await loc.fill(value)
    except Exception:
        pass
    # verify; if empty, fall back to keyboard
    try:
        current = await loc.input_value(timeout=2000)
    except Exception:
        current = ""
    if (current or "") != value:
        try:
            await loc.click(timeout=3000)
            await loc.press("Control+A")
            await loc.press("Backspace")
        except Exception:
            pass
        await loc.press_sequentially(value, delay=25)


async def _try_fill_in_scope(
    scope: Page | Frame,
    *,
    username: str,
    password: str,
) -> bool:
    user_el = await _find_visible(scope, _USER_SELS)
    pass_el = await _find_visible(scope, _PASS_SELS)
    if not user_el or not pass_el:
        return False

    await _type_value(user_el, username)
    await _type_value(pass_el, password)
    await asyncio.sleep(0.35)

    submit = scope.locator(
        "button[type='submit'], input[type='submit'], button, a, input[type='button']"
    ).filter(has_text=re.compile(r"로그인|Login|登入|登录|확인"))
    try:
        if await submit.count() > 0:
            await submit.first.click(timeout=5000)
        else:
            await pass_el.press("Enter")
    except Exception:
        try:
            await pass_el.press("Enter")
        except Exception:
            return False
    await asyncio.sleep(2.0)
    return True


async def _click_login_entry(page: Page) -> bool:
    try:
        entry = page.locator("a, button").filter(
            has_text=re.compile(r"로그인|Login|登入|登录")
        ).first
        if await entry.count() > 0:
            await entry.click(timeout=5000)
            await asyncio.sleep(1.5)
            return True
    except Exception:
        pass
    return False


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
        await asyncio.sleep(1.2)

        # up to 2 passes per URL: after optional「로그인」click, re-scan same page
        for _pass in range(2):
            for scope in _scopes(page):
                try:
                    if await _try_fill_in_scope(
                        scope, username=username, password=password
                    ):
                        return True
                except Exception:
                    continue
            # form not ready / behind entry link → click then retry same URL
            if _pass == 0:
                clicked = await _click_login_entry(page)
                if not clicked:
                    break
            else:
                break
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
        if last.get("browser_closed"):
            return last
        await asyncio.sleep(interval)
    return last or await check_fn()
