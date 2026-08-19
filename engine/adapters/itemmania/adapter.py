"""Itemmania adapter composition root."""

from __future__ import annotations

import re
from typing import Any

from playwright.async_api import BrowserContext, Page

from adapters.base import PlatformAdapter
from db.database import profile_dir

from .forms import ItemmaniaFormsMixin
from .market import ItemmaniaMarketMixin
from .sell_list import ItemmaniaSellListMixin


class ItemmaniaAdapter(
    ItemmaniaFormsMixin,
    ItemmaniaSellListMixin,
    ItemmaniaMarketMixin,
    PlatformAdapter,
):
    platform = "itemmania"

    def __init__(self) -> None:
        self._pw = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self.profile_path = profile_dir("itemmania")

    async def ensure_browser(
        self, headless: bool = False, *, foreground: bool = False
    ) -> None:
        from adapters.browser_util import (
            context_alive,
            launch_persistent,
            show_browser_window,
        )

        if await context_alive(self._context) and self._page:
            # 仅登录等需要前台时抬起；自动化不 bring_to_front，也不在此强制最小化
            if foreground and not headless:
                await show_browser_window(self._page)
            return
        # Dead / closed context → clear and relaunch
        self._context = None
        self._page = None
        if self._pw:
            try:
                await self._pw.stop()
            except Exception:
                pass
            self._pw = None
        self._pw, self._context, self._page = await launch_persistent(
            self.profile_path,
            headless=headless,
            locale="ko-KR",
            foreground=foreground,
        )

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Browser not started")
        return self._page

    HOST = "https://www.itemmania.com"

    async def login(
        self,
        username: str = "",
        password: str = "",
    ) -> dict[str, Any]:
        from adapters.login_util import try_fill_login, wait_until_logged_in

        await self.ensure_browser(headless=False, foreground=True)
        status = await self.check_status(navigate=True)
        if status.get("logged_in"):
            return status

        filled = await try_fill_login(
            self.page,
            username=username,
            password=password,
            login_urls=[
                "https://www.itemmania.com/portal/user/p_login_form.html?returnUrl=https%3A%2F%2Fwww.itemmania.com%2F",
                "https://www.itemmania.com/portal/user/glogin_form.html",
            ],
        )
        if not filled:
            # Still open login page so user can see/complete captcha manually
            try:
                from adapters.browser_util import show_browser_window

                await self.page.goto(
                    "https://www.itemmania.com/portal/user/p_login_form.html?returnUrl=https%3A%2F%2Fwww.itemmania.com%2F",
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
                await show_browser_window(self.page)
            except Exception:
                pass
        # Poll current page only — do NOT reload homepage (avoids refresh loop)
        return await wait_until_logged_in(
            lambda: self.check_status(navigate=False),
            timeout_sec=240,
            interval=3.0,
        )

    async def check_status(self, *, navigate: bool = True) -> dict[str, Any]:
        await self.ensure_browser(headless=False)
        if navigate:
            try:
                await self.page.goto(
                    "https://www.itemmania.com/",
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
            except Exception as exc:
                return {
                    "logged_in": False,
                    "username": "",
                    "balance": "",
                    "error": str(exc),
                }

        try:
            html = await self.page.content()
        except Exception as exc:
            return {
                "logged_in": False,
                "username": "",
                "balance": "",
                "error": str(exc),
            }

        logged_in = bool(
            re.search(r"로그아웃|logout|마이페이지|회원정보", html, re.I)
        ) and not re.search(r"로그인\s*</|href=[\"'][^\"']*login", html[:8000], re.I)
        if re.search(r"로그아웃|logout", html, re.I):
            logged_in = True
        username = ""
        balance = ""

        try:
            for sel in [
                ".user_name",
                ".user-name",
                ".nickname",
                ".member_nick",
            ]:
                el = self.page.locator(sel).first
                if await el.count() > 0:
                    text = (await el.inner_text()).strip()
                    text = re.split(r"\s|Lv", text)[0].strip()
                    if (
                        text
                        and len(text) < 40
                        and "로그인" not in text
                        and text not in ("마이페이지", "마이룸", "로그아웃")
                    ):
                        username = text
                        logged_in = True
                        break
        except Exception:
            pass

        if not username and logged_in:
            try:
                from db.credentials import get_cred

                username = str((get_cred("itemmania") or {}).get("username") or "")
            except Exception:
                pass

        try:
            bal_el = self.page.locator("text=/원/").first
            if await bal_el.count() > 0:
                balance = (await bal_el.inner_text()).strip()
        except Exception:
            pass

        cookies = await self._context.cookies() if self._context else []
        cookie_names = {c["name"].lower() for c in cookies}
        if any("session" in n or "login" in n or "token" in n for n in cookie_names):
            if re.search(r"로그아웃|마이룸|마이페이지", html, re.I):
                logged_in = True

        return {
            "logged_in": logged_in,
            "username": username,
            "balance": balance,
            "profile_path": str(self.profile_path),
        }

    async def delist(self, order_id: str) -> bool:
        """Itemmania 改价走 수정하기，不必下架。"""
        return True

    async def close(self) -> None:
        if self._context:
            await self._context.close()
            self._context = None
            self._page = None
        if self._pw:
            await self._pw.stop()
            self._pw = None
