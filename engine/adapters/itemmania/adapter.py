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
    HOST = "https://www.itemmania.com"

    def __init__(self) -> None:
        self._pw = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self.profile_path = profile_dir("itemmania")
        self._closing_intentionally = False
        self._browser_suppressed = False

    async def ensure_browser(
        self,
        headless: bool = False,
        *,
        foreground: bool = False,
        launch: bool = False,
        force: bool = False,
        start_url: str | None = None,
    ) -> bool:
        _ = launch
        from adapters.browser_util import (
            bind_active_page,
            clear_profile_locks,
            dismiss_restore_bubble,
            is_blank_url,
            kill_stale_chromium,
            launch_persistent,
            profile_launch_lock,
            session_alive,
            show_browser_window,
            try_reconnect_over_cdp,
            wire_browser_session,
        )

        if not start_url and not headless:
            start_url = self.HOST + "/"

        if force:
            self._browser_suppressed = False

        async with profile_launch_lock(self.profile_path):
            bind_active_page(self, self._context, self._page)
            if self._page and await session_alive(self._context, self._page):
                if foreground and not headless:
                    await show_browser_window(self._page)
                    try:
                        cur = (self._page.url or "").strip()
                        if is_blank_url(cur) or "itemmania.com" not in cur:
                            await self._page.goto(
                                self.HOST + "/",
                                wait_until="domcontentloaded",
                                timeout=45000,
                            )
                            await dismiss_restore_bubble(self._page)
                    except Exception:
                        pass
                return True
            if self._context is not None or self._pw is not None:
                self._browser_suppressed = True
            self._context = None
            self._page = None
            if not force:
                return False
            reconnected = await try_reconnect_over_cdp(self.profile_path)
            if reconnected:
                self._pw, self._context, self._page = reconnected
                wire_browser_session(self)
                bind_active_page(self, self._context, self._page)
                if self._page and await session_alive(self._context, self._page):
                    if foreground and not headless:
                        await show_browser_window(self._page)
                    return True
            await self.close()
            kill_stale_chromium(self.profile_path)
            clear_profile_locks(self.profile_path)
            self._pw, self._context, self._page = await launch_persistent(
                self.profile_path,
                headless=headless,
                locale="ko-KR",
                foreground=foreground,
                start_url=start_url,
            )
            wire_browser_session(self)
            bind_active_page(self, self._context, self._page)
            if self._page and not headless and start_url:
                try:
                    cur = (self._page.url or "").strip()
                    if is_blank_url(cur):
                        await self._page.goto(
                            start_url,
                            wait_until="domcontentloaded",
                            timeout=45000,
                        )
                        await dismiss_restore_bubble(self._page)
                except Exception:
                    pass
            return bool(
                self._page
                and await session_alive(self._context, self._page)
            )

    @property
    def page(self) -> Page:
        from adapters.browser_util import bind_active_page

        if not self._page:
            bind_active_page(self, self._context, self._page)
        if not self._page:
            raise RuntimeError(
                "浏览器未连接，请先点「登录」或「启动浏览器」"
            )
        return self._page

    async def login(
        self,
        username: str = "",
        password: str = "",
    ) -> dict[str, Any]:
        from adapters.login_util import try_fill_login, wait_until_logged_in

        login_url = (
            "https://www.itemmania.com/portal/user/p_login_form.html"
            "?returnUrl=https%3A%2F%2Fwww.itemmania.com%2F"
        )
        if not await self.ensure_browser(
            headless=False,
            foreground=True,
            force=True,
            start_url=login_url,
        ):
            return {
                "logged_in": False,
                "username": "",
                "balance": "",
                "error": "无法启动浏览器",
            }
        from adapters.browser_util import bind_active_page

        bind_active_page(self, self._context, self._page)
        try:
            await self.page.goto(
                login_url, wait_until="domcontentloaded", timeout=45000
            )
        except Exception:
            pass
        status = await self.check_status(navigate=False, launch_browser=False)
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
        status = await wait_until_logged_in(
            lambda: self.check_status(navigate=False, launch_browser=False),
            timeout_sec=240,
            interval=3.0,
        )
        if not status.get("logged_in"):
            try:
                status = await self.check_status(
                    navigate=True, launch_browser=False
                )
            except Exception:
                pass
        if not status.get("logged_in") and not filled:
            status = dict(status or {})
            status["fill_failed"] = True
            status["error"] = (
                "已读取账号，但未能自动填入登录框，请在浏览器中手动填写或重试登录"
            )
        if status.get("logged_in"):
            from adapters.browser_util import (
                dismiss_restore_bubble,
                session_alive,
                show_browser_window,
            )

            if not await session_alive(self._context, self._page):
                return status
            try:
                await self.page.goto(
                    self.HOST + "/",
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
                await dismiss_restore_bubble(self.page)
                await show_browser_window(self.page)
                status = await self.check_status(navigate=False, launch_browser=False)
            except Exception:
                pass
        return status

    async def check_status(
        self, *, navigate: bool = True, launch_browser: bool = False
    ) -> dict[str, Any]:
        if not await self.ensure_browser(
            headless=False, force=launch_browser
        ):
            return {
                "logged_in": False,
                "username": "",
                "balance": "",
                "browser_closed": True,
                "profile_path": str(self.profile_path),
            }
        if navigate:
            from adapters.browser_util import is_blank_url

            sell_url = (
                "https://www.itemmania.com/myroom/sell/sell_regist.html"
                "?strRelationType=regist"
            )
            try:
                cur = (self.page.url or "").strip()
                if is_blank_url(cur):
                    await self.page.goto(
                        sell_url,
                        wait_until="domcontentloaded",
                        timeout=45000,
                    )
            except Exception:
                pass
            try:
                await self.page.goto(
                    sell_url,
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
            except Exception:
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
            re.search(
                r"로그아웃|logout|마이페이지|회원정보|마이룸|myroom",
                html,
                re.I,
            )
        )
        if re.search(r"로그아웃|logout|마이룸", html, re.I):
            logged_in = True
        try:
            cur_url = (self.page.url or "").lower()
            if "itemmania.com" in cur_url and "p_login" not in cur_url:
                if "/myroom/" in cur_url or "sell_regist" in cur_url:
                    logged_in = True
        except Exception:
            pass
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
        self._closing_intentionally = True
        profile = self.profile_path
        try:
            if self._context:
                try:
                    await self._context.close()
                except Exception:
                    pass
                self._context = None
                self._page = None
            if self._pw:
                try:
                    await self._pw.stop()
                except Exception:
                    pass
                self._pw = None
        finally:
            self._closing_intentionally = False
        from adapters.browser_util import clear_profile_locks, kill_stale_chromium

        kill_stale_chromium(profile)
        clear_profile_locks(profile)
