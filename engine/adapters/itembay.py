"""Itembay.com Playwright adapter."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from playwright.async_api import BrowserContext, Page

from adapters.base import Listing, MyOrder, PlatformAdapter
from adapters.parse_util import parse_int as _parse_int
from db.database import profile_dir

_BAD_USERNAMES = {
    "마이페이지",
    "마이베이",
    "마이룸",
    "로그아웃",
    "로그인",
    "홈",
    "mypage",
    "mybay",
    "my page",
    "login",
    "logout",
    "home",
}


def _clean_username(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    t = re.split(r"[\s|/|>]", t)[0].strip()
    t = re.sub(r"Lv\d+.*$", "", t, flags=re.I).strip()
    if not t or len(t) > 30:
        return ""
    if t.lower() in {x.lower() for x in _BAD_USERNAMES}:
        return ""
    if t in _BAD_USERNAMES:
        return ""
    if any(b in t for b in ("마이페이지", "마이베이", "로그아웃", "로그인")):
        return ""
    return t


class ItembayAdapter(PlatformAdapter):
    platform = "itembay"

    def __init__(self) -> None:
        self._pw = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self.profile_path = profile_dir("itembay")
        self._closing_intentionally = False
        self._browser_suppressed = False

    async def ensure_browser(
        self,
        headless: bool = False,
        *,
        foreground: bool = False,
        launch: bool = False,
        force: bool = False,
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

        if force:
            self._browser_suppressed = False

        async with profile_launch_lock(self.profile_path):
            bind_active_page(self, self._context, self._page)
            if self._page and await session_alive(self._context, self._page):
                if foreground and not headless:
                    await show_browser_window(self._page)
                    try:
                        cur = (self._page.url or "").strip()
                        if is_blank_url(cur) or "itembay.com" not in cur:
                            await self._page.goto(
                                "https://www.itembay.com/",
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
                start_url=(
                    "https://www.itembay.com/" if foreground and not headless else None
                ),
            )
            wire_browser_session(self)
            bind_active_page(self, self._context, self._page)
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

        if not await self.ensure_browser(
            headless=False, foreground=True, force=True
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
                "https://www.itembay.com/login",
                wait_until="domcontentloaded",
                timeout=45000,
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
                "https://www.itembay.com/login",
                "https://www.itembay.com/member/login",
            ],
        )
        if not filled:
            try:
                from adapters.browser_util import show_browser_window

                await show_browser_window(self.page)
            except Exception:
                pass
        status = await wait_until_logged_in(
            lambda: self.check_status(navigate=False, launch_browser=False),
            timeout_sec=240,
            interval=3.0,
        )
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

            if await session_alive(self._context, self._page):
                try:
                    await self.page.goto(
                        "https://www.itembay.com/",
                        wait_until="domcontentloaded",
                        timeout=45000,
                    )
                    await dismiss_restore_bubble(self.page)
                    await show_browser_window(self.page)
                    status = await self.check_status(
                        navigate=False, launch_browser=False
                    )
                except Exception:
                    pass
        return status

    async def check_status(
        self, *, navigate: bool = True, launch_browser: bool = False
    ) -> dict[str, Any]:
        """Login state + balance from https://www.itembay.com/mybay/mybayMainView"""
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
            try:
                await self.page.goto(
                    "https://www.itembay.com/mybay/mybayMainView",
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
                await asyncio.sleep(1.0)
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

        # Redirected to login → not logged in
        # 注意：Target_URL 查询参数里可能带 mybay，不能只靠 url 含 mybay 判断
        url = self.page.url or ""
        url_path = url.split("?", 1)[0].lower()
        if re.search(r"/login|/member/login|loginadult", url_path):
            return {
                "logged_in": False,
                "username": "",
                "balance": "",
                "profile_path": str(self.profile_path),
            }

        logged_in = bool(
            re.search(r"로그아웃|마이베이|mybayMainView|마일리지", html, re.I)
        ) and ("login" not in url_path)
        username = ""
        balance = ""

        # Username near profile / header
        # Itembay layout: [Lv1] rbjardin23  (name is AFTER the Lv badge)
        try:
            info = await self.page.evaluate(
                """() => {
                  const bad = /마이페이지|마이베이|마이룸|로그아웃|로그인|^홈$|평균|팔로워|팔로잉|인증/;
                  const clean = (t) => {
                    let s = (t || '').replace(/\\s+/g, ' ').trim();
                    s = s.split(/[\\s|/]/)[0];
                    s = s.replace(/^Lv\\d+$/i, '').trim();
                    if (!s || s.length > 30 || bad.test(s)) return '';
                    if (/^Lv\\d+/i.test(s)) return '';
                    return s;
                  };
                  const out = { username: '', balance: '', sellCount: '' };
                  const body = document.body?.innerText || '';

                  // Primary: Lv1 rbjardin23 (name after level)
                  const afterLv = body.match(/Lv\\s*\\d+\\s+([A-Za-z0-9가-힣_]{2,24})/i);
                  if (afterLv) out.username = clean(afterLv[1]);

                  // DOM: find Lv badge, take next sibling text
                  if (!out.username) {
                    const nodes = Array.from(document.querySelectorAll(
                      'span, div, em, strong, b, a, p'
                    ));
                    for (const el of nodes) {
                      const t = (el.innerText || '').trim();
                      if (!/^Lv\\s*\\d+$/i.test(t)) continue;
                      let n = el.nextElementSibling;
                      for (let i = 0; i < 4 && n; i++) {
                        const u = clean(n.innerText);
                        if (u) { out.username = u; break; }
                        n = n.nextElementSibling;
                      }
                      if (!out.username) {
                        const parent = (el.parentElement?.innerText || '')
                          .replace(/\\s+/g, ' ').trim();
                        const m = parent.match(/Lv\\s*\\d+\\s+([A-Za-z0-9가-힣_]{2,24})/i);
                        if (m) out.username = clean(m[1]);
                      }
                      if (out.username) break;
                    }
                  }

                  // Legacy: name before Lv
                  if (!out.username) {
                    const beforeLv = body.match(
                      /([A-Za-z0-9가-힣_]{2,24})\\s*Lv\\s*\\d+/i
                    );
                    if (beforeLv) out.username = clean(beforeLv[1]);
                  }

                  if (!out.username) {
                    const nameEl = document.querySelector(
                      '.user-name, .member-name, .nickname, [class*="nick"]'
                    );
                    if (nameEl) out.username = clean(nameEl.innerText);
                  }

                  const mil = body.match(/마일리지[\\s\\S]{0,40}?([\\d,]+)\\s*원/);
                  if (mil) out.balance = mil[1].replace(/,/g, '') + '원';
                  const sell = body.match(/판매등록[\\s\\S]{0,20}?(\\d+)\\s*건/);
                  if (sell) out.sellCount = sell[1];
                  return out;
                }"""
            )
            username = _clean_username((info or {}).get("username") or "")
            balance = (info or {}).get("balance") or ""
            if username:
                logged_in = True
        except Exception:
            pass

        if not username:
            try:
                for sel in [
                    ".user-name",
                    ".member-name",
                    ".nickname",
                    "[class*='nick']",
                ]:
                    el = self.page.locator(sel).first
                    if await el.count() > 0:
                        text = _clean_username(await el.inner_text())
                        if text:
                            username = text
                            logged_in = True
                            break
            except Exception:
                pass

        # Fallback: do NOT use login id from credentials here —
        # Itembay seller nick (e.g. rbjardin23) ≠ login id (e.g. mnuo12)

        if not balance:
            try:
                # Prefer 마일리지 block
                mil = self.page.locator("text=마일리지").first
                if await mil.count() > 0:
                    box = mil.locator("xpath=ancestor::*[contains(., '원')][1]")
                    if await box.count() > 0:
                        m = re.search(
                            r"([\d,]+)\s*원", await box.first.inner_text()
                        )
                        if m:
                            balance = m.group(1).replace(",", "") + "원"
            except Exception:
                pass

        return {
            "logged_in": logged_in,
            "username": username,
            "balance": balance,
            "profile_path": str(self.profile_path),
        }

    async def _apply_market_filters(self) -> None:
        """Apply: 거래가능 상품 / 게임머니 / 동일상품 묶기 / 낮은 가격순."""
        page = self.page

        # 1) 게임머니 tab
        try:
            tab = page.locator(".list-tabs button.tab", has_text="게임머니")
            if await tab.count() > 0:
                cls = (await tab.first.get_attribute("class")) or ""
                if "is-active" not in cls:
                    await tab.first.click()
                    await asyncio.sleep(1.2)
        except Exception:
            pass

        # 2) 거래가능 상품 (#chk_state_possible)
        try:
            # open 거래상태 filter panel if collapsed
            state_trigger = page.locator(
                "button, .filter-btn, .filter-trigger, [class*='filter']"
            ).filter(has_text=re.compile(r"거래상태"))
            if await state_trigger.count() > 0:
                try:
                    await state_trigger.first.click(timeout=2000)
                    await asyncio.sleep(0.4)
                except Exception:
                    pass
            chk = page.locator("#chk_state_possible")
            if await chk.count() > 0 and not await chk.is_checked():
                # click label for reliability
                label = page.locator("label.check-item", has_text="거래가능 상품")
                if await label.count() > 0:
                    await label.first.click()
                else:
                    await chk.check(force=True)
                await asyncio.sleep(1.0)
        except Exception:
            pass

        # 3) 동일상품 묶기 toggle ON
        try:
            toggle = page.locator("label.toggle", has_text="동일상품 묶기")
            if await toggle.count() > 0:
                inp = toggle.locator("input[type='checkbox']")
                if await inp.count() > 0 and not await inp.is_checked():
                    await toggle.first.click()
                    await asyncio.sleep(1.0)
        except Exception:
            pass

        # 4) 낮은 가격순 — open sort dropdown then pick lowPrice
        try:
            sort_btn = page.locator("button.sort-btn")
            low = page.locator('li[data-sort="lowPrice"], li[data-value="OrderByPrice0"]')
            already = False
            if await sort_btn.count() > 0:
                btn_text = (await sort_btn.first.inner_text()).strip()
                if "낮은 가격" in btn_text:
                    already = True
            if not already:
                if await sort_btn.count() > 0:
                    await sort_btn.first.click()
                    await asyncio.sleep(0.4)
                if await low.count() > 0:
                    await low.first.click(force=True)
                    await asyncio.sleep(1.2)
        except Exception:
            pass

        # wait for cards
        try:
            await page.wait_for_selector(
                "article.product-card.normal", timeout=8000
            )
        except Exception:
            pass
        await asyncio.sleep(0.6)

    async def _select_servers(self, servers: list[str]) -> dict:
        """Open 서버선택 modal → search → click chips → 적용.

        Returns {ok, opened, selected, applied, error}.
        """
        from core.compare import normalize_server_key

        result = {
            "ok": False,
            "opened": False,
            "selected": [],
            "applied": False,
            "error": "",
            "keys": [],
        }
        if not servers:
            result["error"] = "empty servers"
            return result

        page = self.page
        # Prefer full chip names first (시엘[천족]), then hangul key
        keys: list[str] = []
        for s in servers:
            full = (s or "").strip()
            if full and full not in keys:
                keys.append(full)
            k = (normalize_server_key(s) or "").strip()
            if k and k not in keys:
                keys.append(k)
        result["keys"] = keys
        if not keys:
            result["error"] = "no keys"
            return result

        # 1) Open modal — click exact 「변경」 near 서버전체 (skip if already open)
        try:
            already = await page.evaluate(
                """() => {
                  const inp = document.querySelector("input[placeholder*='서버명을']");
                  const body = document.body.innerText || '';
                  return !!(inp && /서버선택/.test(body));
                }"""
            )
            if already:
                result["opened"] = True
            else:
                opened = await page.evaluate(
                    """() => {
                      const norm = (t) => (t || '').replace(/\\s+/g, ' ').trim();
                      const nodes = Array.from(document.querySelectorAll('button, a, span'));
                      let el = nodes.find(n => {
                        const kids = Array.from(n.childNodes).filter(
                          c => c.nodeType === 3 && norm(c.textContent)
                        );
                        if (kids.length === 1 && norm(kids[0].textContent) === '변경') return true;
                        return norm(n.innerText) === '변경';
                      });
                      if (!el) {
                        el = nodes.find(n => {
                          const t = norm(n.innerText);
                          return t.includes('서버전체') && t.includes('변경') && t.length < 40;
                        });
                      }
                      if (!el) return false;
                      el.click();
                      return true;
                    }"""
                )
                result["opened"] = bool(opened)
                await asyncio.sleep(1.0)
        except Exception as exc:
            result["error"] = f"open: {exc}"
            return result

        if not result["opened"]:
            try:
                loc = page.locator("button, a, span").filter(
                    has_text=re.compile(r"^변경$")
                ).first
                if await loc.count() > 0:
                    await loc.click(timeout=3000, force=True)
                    result["opened"] = True
                    await asyncio.sleep(1.0)
            except Exception:
                pass

        if not result["opened"]:
            result["error"] = "modal not opened"
            return result

        try:
            await page.wait_for_selector(
                "input[placeholder*='서버명을'], text=서버선택",
                timeout=6000,
            )
        except Exception:
            result["error"] = "modal not visible"

        # Helper: click chip inside modal only
        click_chip_js = """(key) => {
          const norm = (t) => (t || '').replace(/\\s+/g, ' ').trim();
          const roots = Array.from(document.querySelectorAll('div, section, aside, dialog'))
            .filter(el => {
              const t = norm(el.innerText);
              return t.includes('서버선택') && t.includes('적용')
                && !!el.querySelector('input') && t.length < 8000;
            });
          const root = roots.sort((a, b) => a.innerText.length - b.innerText.length)[0]
            || document.body;
          const nodes = Array.from(root.querySelectorAll('button, a, li, label, span'));
          const scored = [];
          for (const n of nodes) {
            // own text only (avoid parent wrapping many chips)
            const own = norm(
              Array.from(n.childNodes)
                .filter(c => c.nodeType === 3)
                .map(c => c.textContent || '')
                .join('') || n.innerText
            );
            const t = own.split('\\n')[0].trim();
            if (!t || t.length > 28) continue;
            if (t === '전체' || t === '적용' || t === '초기화' || t === '서버선택' || t === '변경') continue;
            if (t === key || t.startsWith(key + '[') || t.startsWith(key + '(')
                || (t.includes(key) && (t.includes('[') || t.includes('(') || /\\d/.test(t)))) {
              scored.push({ t, n, score: (t === key ? 0 : 1) * 100 + t.length });
            }
          }
          scored.sort((a, b) => a.score - b.score);
          if (!scored.length) return '';
          scored[0].n.click();
          return scored[0].t;
        }"""

        # 2) Prefer search box (placeholder: 서버명을 입력하세요.)
        search = page.locator(
            "input[placeholder*='서버명을'], input[placeholder*='서버']"
        ).first
        for key in keys:
            if any(key in (x or "") or (x or "") in key for x in result["selected"]):
                continue
            picked = ""
            try:
                if await search.count() > 0:
                    await search.fill("")
                    await search.fill(key)
                    await asyncio.sleep(0.55)
                picked = await page.evaluate(click_chip_js, key)
                if picked:
                    result["selected"].append(picked)
                    await asyncio.sleep(0.35)
                    if await search.count() > 0:
                        await search.fill("")
                        await asyncio.sleep(0.2)
            except Exception:
                continue

        # Direct click without search if still empty
        if not result["selected"]:
            for key in keys:
                try:
                    picked = await page.evaluate(click_chip_js, key)
                    if picked:
                        result["selected"].append(picked)
                        await asyncio.sleep(0.35)
                except Exception:
                    continue

        # If still 전체-only: try deselect 전체 then re-click first key
        if not result["selected"] and keys:
            try:
                await page.evaluate(
                    """() => {
                      const nodes = Array.from(document.querySelectorAll('button, a, li, label'));
                      const all = nodes.find(n => (n.innerText || '').trim() === '전체');
                      if (all) all.click();
                    }"""
                )
                await asyncio.sleep(0.3)
                picked = await page.evaluate(click_chip_js, keys[0])
                if picked:
                    result["selected"].append(picked)
            except Exception:
                pass

        # 3) Apply
        try:
            applied = await page.evaluate(
                """() => {
                  const roots = Array.from(document.querySelectorAll('div, section, aside, dialog'))
                    .filter(el => {
                      const t = (el.innerText || '');
                      return t.includes('서버선택') && t.includes('적용') && t.length < 8000;
                    });
                  const root = roots.sort((a, b) => a.innerText.length - b.innerText.length)[0]
                    || document.body;
                  const el = Array.from(root.querySelectorAll('button, a'))
                    .find(n => (n.innerText || '').trim() === '적용');
                  if (!el) return false;
                  el.click();
                  return true;
                }"""
            )
            result["applied"] = bool(applied)
            if not applied:
                apply = page.locator("button, a").filter(
                    has_text=re.compile(r"^적용$")
                ).first
                if await apply.count() > 0:
                    await apply.click(timeout=3000, force=True)
                    result["applied"] = True
            await asyncio.sleep(1.4)
        except Exception as exc:
            result["error"] = f"apply: {exc}"

        result["ok"] = bool(result["selected"] and result["applied"])
        if not result["selected"]:
            result["error"] = result["error"] or "no server chip clicked"
        elif not result["applied"]:
            result["error"] = result["error"] or "apply not clicked"
        return result

    async def fetch_market(
        self, url: str, servers: list[str] | None = None
    ) -> list[Listing]:
        await self.ensure_browser(headless=False)
        await self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(1.5)
        await self._apply_market_filters()
        # Select servers AFTER list filters so tab switches don't wipe modal work
        if servers:
            sel = await self._select_servers(servers)
            if not sel.get("ok"):
                await asyncio.sleep(0.6)
                sel = await self._select_servers(servers)
            self._last_server_select = sel  # type: ignore[attr-defined]
            # re-sort after server filter refresh
            await self._apply_market_filters()

        listings = await self.page.evaluate(
            """() => {
              const cards = Array.from(
                document.querySelectorAll('article.product-card.normal')
              );
              return cards.map((el, idx) => {
                const title = (el.querySelector('.product-title')?.innerText || '').trim();
                const server = (el.querySelector('.server-value')?.innerText || '').trim();
                const seller = (el.querySelector('.seller-name')?.innerText || '').trim();
                const rating = (el.querySelector('.rating')?.innerText || '').trim();
                const time = (el.querySelector('.product-time')?.innerText || '').trim();
                const itemType = (el.querySelector('.product-type')?.innerText || '').trim();
                const qtyEl = el.querySelector('.qty-control, .qty-value');
                const quantity = (el.querySelector('.qty-value')?.innerText
                  || qtyEl?.getAttribute('data-current-qty')
                  || '').trim();
                const unitFromData = qtyEl?.getAttribute('data-base-price') || '';
                const priceB = (el.querySelector('.price b')?.innerText || '').trim();
                const totalFromData = qtyEl?.getAttribute('data-total-price') || '';
                const totalText = (el.querySelector('.total-price b')?.innerText || totalFromData || '').trim();
                const seq = el.querySelector('[data-item-seq]')?.getAttribute('data-item-seq')
                  || el.querySelector('.product-main')?.getAttribute('data-item-seq')
                  || '';
                const link = el.querySelector('.product-main')?.getAttribute('data-link-url') || '';
                return {
                  index: idx + 1,
                  item_type: itemType || '게임머니',
                  title,
                  server,
                  seller,
                  rating,
                  quantity,
                  unit_price_text: priceB || unitFromData,
                  total_price_text: totalText,
                  time,
                  order_id: seq,
                  href: link,
                  className: el.className
                };
              }).filter(r => r.title || r.unit_price_text);
            }"""
        )

        result: list[Listing] = []
        for i, row in enumerate(listings or [], start=1):
            total = _parse_int(row.get("total_price_text", ""))
            unit = _parse_int(row.get("unit_price_text", ""))
            if unit == 0 and total:
                unit = total
            result.append(
                Listing(
                    index=i,
                    item_type=row.get("item_type") or "게임머니",
                    title=row.get("title") or "",
                    seller=row.get("seller") or "",
                    rating=str(row.get("rating") or ""),
                    quantity=str(row.get("quantity") or ""),
                    total_price=total,
                    unit_price=unit,
                    time=row.get("time") or "",
                    order_id=str(row.get("order_id") or ""),
                    server=str(row.get("server") or ""),
                    raw=row,
                )
            )
        return result

    async def _scrape_sell_table(self, *, stage: str) -> list[dict[str, Any]]:
        """Parse current page sell-status table rows."""
        try:
            await self.page.wait_for_selector(
                "table tbody tr, [class*='list'] tr, .mybay",
                timeout=8000,
            )
        except Exception:
            pass

        rows = await self.page.evaluate(
            """(stage) => {
              const out = [];
              const bodyText = document.body?.innerText || '';
              // 空列表文案
              if (/없습니다|暂无|没有/.test(bodyText)
                  && document.querySelectorAll('table tbody tr').length <= 1) {
                // still try parse; empty is fine
              }
              const trs = Array.from(document.querySelectorAll('table tbody tr'));
              for (const tr of trs) {
                const cells = Array.from(tr.querySelectorAll('td')).map(td =>
                  (td.innerText || '').replace(/\\s+/g, ' ').trim()
                );
                if (cells.length < 4) continue;
                const full = cells.join(' | ');
                if (/상품번호|상품제목|선택|결제마감/.test(full) && cells.length < 6) continue;
                if (/없습니다/.test(full)) continue;

                const serial = cells.find(c => /^S\\d{8,}/i.test(c)) || '';
                if (!serial && !cells.some(c => /게임머니|아이템|계정/.test(c))) continue;

                const kind = cells.find(c => /게임머니|아이템|계정|기타/.test(c)) || '게임머니';
                let title = '';
                let game = '';
                let server = '';
                const titleCell = (() => {
                  const tds = Array.from(tr.querySelectorAll('td'));
                  for (const td of tds) {
                    const tx = (td.innerText || '').trim();
                    if (/\\s[-–—]\\s/.test(tx) || tx.includes('>')) return td;
                  }
                  return tr.querySelector('a[href*="item"], a[href*="Detail"], a[href*="sell"], td a')?.closest('td')
                    || tds[3] || tds[2] || null;
                })();
                if (titleCell) {
                  const raw = (titleCell.innerText || '').replace(/\\r/g, '').trim();
                  const lines = raw.split(/\\n+/).map(s => s.trim()).filter(Boolean);
                  title = lines[0] || raw;
                  const gameLine = lines.find(l => /\\s[-–—]\\s/.test(l)) || lines[1] || '';
                  if (gameLine) {
                    const m = gameLine.match(/^(.+?)\\s+[-–—]\\s+(.+)$/);
                    if (m) {
                      game = m[1].trim();
                      server = m[2].trim();
                    }
                  }
                  if (!server) {
                    const chip = titleCell.querySelector('[class*="server"], .server, em, strong, span[style*="color"]');
                    if (chip) {
                      const ct = (chip.innerText || '').trim();
                      if (ct && ct.length < 40) server = ct;
                    }
                  }
                }
                if (!title) {
                  const titleLink = tr.querySelector('a[href*="item"], a[href*="Detail"], a[href*="sell"], td a');
                  title = titleLink ? (titleLink.innerText || '').trim() : (cells[3] || cells[2] || '');
                }
                if (!server && title) {
                  const m2 = title.match(/\\s+[-–—]\\s+(.+)$/);
                  if (m2) server = m2[1].trim();
                }
                if (!game && title) {
                  const parts = title.split(/\\s*>\\s*/);
                  if (parts.length >= 1) game = parts[0].trim();
                  if (!server && parts.length >= 2) server = parts[1].trim();
                }
                let quantity = '';
                for (const c of cells) {
                  if (/수량\\s*[\\d,]+/.test(c)) {
                    quantity = c.replace(/수량\\s*/, '').trim();
                    break;
                  }
                  if (/^[\\d,]+만$|^[\\d,]+억$|^[\\d,]+$/.test(c) && c.length <= 12) {
                    if (!/^S/i.test(c)) { quantity = c; break; }
                  }
                }
                let total = 0;
                for (const c of cells) {
                  if (/원/.test(c)) {
                    const n = c.replace(/[^\\d]/g, '');
                    if (n) { total = parseInt(n, 10); break; }
                  }
                }

                const statusBtns = Array.from(tr.querySelectorAll('button, a'))
                  .map(el => (el.innerText || '').trim())
                  .filter(t => t && t.length < 12);
                const hidden = !!(
                  tr.querySelector('img[alt=\"숨김해제\"], a[title=\"숨김해제\"], a[onclick*=\"fncCheckVisibleItem\"]')
                );
                let status = statusBtns.join('/') || cells[cells.length - 2] || cells[cells.length - 1] || stage;
                if (hidden && !/숨김해제|隐藏/.test(status)) {
                  status = status ? `숨김해제/${status}` : '숨김해제';
                }
                // 状态前缀：판매등록 / 결제대기 / 판매진행
                if (stage && !String(status).startsWith(stage)) {
                  status = status && status !== stage ? `${stage}/${status}` : stage;
                }

                const titleLink = tr.querySelector('a[href*="item"], a[href*="Detail"], a[href*="sell"], td a');
                const href = titleLink ? titleLink.href : '';
                out.push({
                  order_id: serial,
                  order_no: serial,
                  game,
                  server,
                  title: title || (game && server ? `${game} - ${server}` : game),
                  item_type: kind,
                  quantity,
                  total_price: total,
                  unit_price: total,
                  status,
                  stage,
                  hidden,
                  href,
                  cells
                });
              }
              return out;
            }""",
            stage,
        )
        return list(rows or [])

    def _rows_to_orders(self, rows: list[dict[str, Any]]) -> list[MyOrder]:
        result: list[MyOrder] = []
        for r in rows or []:
            if not (r.get("order_id") or r.get("title")):
                continue
            server = str(r.get("server") or "").strip()
            title = str(r.get("title") or "")
            game = str(r.get("game") or "")
            if not server:
                from core.market_align import server_from_order_title

                server = server_from_order_title(
                    f"{title}\n{game}".strip() if game and game not in title else title,
                    game,
                )
            if not server and r.get("cells"):
                from core.market_align import server_from_order_title

                blob = "\n".join(str(c) for c in r["cells"])
                server = server_from_order_title(blob, game)
            stage = str(r.get("stage") or "")
            result.append(
                MyOrder(
                    order_id=str(r.get("order_id") or r.get("order_no") or ""),
                    game=game,
                    title=title,
                    quantity=str(r.get("quantity") or ""),
                    total_price=int(r.get("total_price") or 0),
                    unit_price=int(r.get("unit_price") or 0),
                    status=r.get("status") or stage or "",
                    server=server,
                    raw={**r, "server": server, "stage": stage},
                )
            )
        return result

    async def fetch_my_orders(
        self,
        *,
        stages: list[str] | None = None,
    ) -> list[MyOrder]:
        """Fetch sell-pipeline orders from Itembay mybay status pages.

        stages:
          판매등록 → mybayStatusSellList
          결제대기 → mybayStatusApproveWaitList
          판매진행 → mybayStatusGiveList
        Default: all three.
        """
        if not await self.ensure_browser(headless=False):
            if not await self.ensure_browser(headless=False, force=True):
                raise RuntimeError(
                    "浏览器未连接，请先点「登录」完成登录后再刷新挂单"
                )
        stage_urls = [
            (
                "판매등록",
                "https://www.itembay.com/mybay/status/mybayStatusSellList",
            ),
            (
                "결제대기",
                "https://www.itembay.com/mybay/status/mybayStatusApproveWaitList",
            ),
            (
                "판매진행",
                "https://www.itembay.com/mybay/status/mybayStatusGiveList",
            ),
        ]
        want = {str(s).strip() for s in (stages or []) if str(s).strip()}
        if want:
            stage_urls = [x for x in stage_urls if x[0] in want]

        all_rows: list[dict[str, Any]] = []
        errors: list[str] = []
        for stage, url in stage_urls:
            try:
                await self.page.goto(
                    url, wait_until="domcontentloaded", timeout=45000
                )
                await asyncio.sleep(1.0)
                rows = await self._scrape_sell_table(stage=stage)
                all_rows.extend(rows)
            except Exception as exc:
                errors.append(f"{stage}:{exc}"[:80])

        if not all_rows and errors and len(errors) == len(stage_urls):
            raise RuntimeError(f"无法打开挂单页: {'; '.join(errors)}")

        return self._rows_to_orders(all_rows)

    async def delist(self, order_id: str) -> bool:
        """Itembay 改价走 수정，不必下架。"""
        return True

    async def relist(
        self,
        *,
        order: MyOrder | dict[str, Any],
        unit_price: int,
    ) -> bool:
        """挂单页点「수정」(fncSellEdit) → 改 #basePrice → 상품 등록하기。"""
        await self.ensure_browser(headless=False)
        data = order if isinstance(order, dict) else order.to_dict()
        order_id = str(
            data.get("order_id")
            or (data.get("raw") or {}).get("order_no")
            or ""
        ).strip()
        if not order_id:
            return False
        oid_num = re.sub(r"^S", "", order_id, flags=re.I)

        list_url = "https://www.itembay.com/mybay/status/mybayStatusSellList"

        async def _accept(dialog):  # type: ignore[no-untyped-def]
            try:
                await dialog.accept()
            except Exception:
                pass

        self.page.on("dialog", _accept)

        try:
            await self.page.goto(
                list_url, wait_until="domcontentloaded", timeout=45000
            )
        except Exception:
            return False
        await asyncio.sleep(1.0)

        # 若仍隐藏：先对本单取消隐藏（隐藏时没有 수정 按钮）
        try:
            still_hidden = await self.page.evaluate(
                """({ orderId, oidNum }) => {
                  for (const tr of document.querySelectorAll('table tbody tr')) {
                    const text = tr.innerText || '';
                    if (!text.includes(orderId) && !text.includes(oidNum)) continue;
                    return !!tr.querySelector(
                      'img[alt=\"숨김해제\"], a[title=\"숨김해제\"], a[onclick*=\"fncCheckVisibleItem\"]'
                    );
                  }
                  return false;
                }""",
                {"orderId": order_id, "oidNum": oid_num},
            )
            if still_hidden:
                await self.set_orders_visibility(hide=False, order_ids=[order_id])
                await self.page.goto(
                    list_url, wait_until="domcontentloaded", timeout=45000
                )
                await asyncio.sleep(1.0)
        except Exception:
            pass

        # 点 수정 → fncSellEdit
        opened = False
        try:
            meta = await self.page.evaluate(
                """({ orderId, oidNum }) => {
                  for (const tr of document.querySelectorAll('table tbody tr')) {
                    const text = tr.innerText || '';
                    if (!text.includes(orderId) && !text.includes(oidNum)) continue;
                    const a = tr.querySelector(
                      'a[title=\"수정\"], a[onclick*=\"fncSellEdit\"]'
                    );
                    if (!a) return null;
                    return {
                      onclick: a.getAttribute('onclick') || '',
                      href: a.getAttribute('href') || '',
                    };
                  }
                  return null;
                }""",
                {"orderId": order_id, "oidNum": oid_num},
            )
            if meta and meta.get("onclick"):
                try:
                    async with self.page.expect_navigation(
                        timeout=12000, wait_until="domcontentloaded"
                    ):
                        await self.page.evaluate(
                            """(code) => { (new Function(code))(); }""",
                            meta["onclick"],
                        )
                    opened = True
                except Exception:
                    await self.page.evaluate(
                        """(code) => { (new Function(code))(); }""",
                        meta["onclick"],
                    )
                    await asyncio.sleep(1.5)
                    opened = "sellEdit" in (self.page.url or "") or "sell" in (
                        self.page.url or ""
                    ).lower()
            if not opened:
                # 直接进编辑页
                await self.page.goto(
                    f"https://www.itembay.com/item/sell/sellEdit?iItemSeq={oid_num}",
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
                opened = True
                await asyncio.sleep(1.0)
        except Exception:
            return False

        if "sellEdit" not in (self.page.url or "") and "sell" not in (
            self.page.url or ""
        ).lower():
            return False

        await asyncio.sleep(0.6)

        # 总价 = 行情单价 × 数量口径
        # 编辑页 #amount 常是「1」+ 单位「억」，不能只读数字 1
        from core.market_align import label_from_order
        from core.pricing import total_from_unit_qty

        label = label_from_order(data) or ""
        qty_text = str(data.get("quantity") or "").strip()
        try:
            page_qty = await self.page.evaluate(
                """() => {
                  const amount = (document.getElementById('amount')?.value || '').trim();
                  // 选中的 만/억/조
                  let unit = '';
                  const nodes = Array.from(document.querySelectorAll(
                    'button, a, span, label, li, em, strong'
                  ));
                  for (const el of nodes) {
                    const t = (el.innerText || '').replace(/\\s+/g, '').trim();
                    if (!/^(만|억|조)$/.test(t)) continue;
                    const cls = (el.className || '').toString();
                    const on = el.getAttribute('aria-pressed') === 'true'
                      || /on|active|selected|check/i.test(cls);
                    if (on) { unit = t; break; }
                  }
                  if (!unit) {
                    // 文案里「1억」或 amount 旁
                    const box = document.getElementById('amount')?.closest('div,li,section,tr')
                      || document.body;
                    const m = (box.innerText || '').match(/\\d[\\d,]*\\s*(만|억|조)/);
                    if (m) unit = m[1];
                  }
                  return { amount, unit };
                }"""
            )
            amt = str((page_qty or {}).get("amount") or "").strip()
            ul = str((page_qty or {}).get("unit") or "").strip()
            if amt and ul in ("만", "억", "조"):
                # 页面「1」+「억」→ 优先用完整数量；挂单已有「1억」则仍以挂单为准
                if not qty_text or not re.search(r"[만억조]", qty_text):
                    qty_text = f"{amt}{ul}"
            elif not qty_text and amt:
                qty_text = amt
        except Exception:
            pass

        unit = max(1, int(unit_price))
        total_price = total_from_unit_qty(
            unit, qty_text, label=label, platform="itembay"
        )
        price_plain = str(total_price)
        price_comma = f"{total_price:,}"

        # Playwright 输入，并触发站点单价换算函数
        loc = self.page.locator("#basePrice")
        if await loc.count() == 0:
            return False
        try:
            await loc.first.click(timeout=3000)
            await loc.first.fill("")
            await loc.first.fill(price_plain)
            await asyncio.sleep(0.2)
            await self.page.evaluate(
                """({ priceComma, pricePlain }) => {
                  const el = document.getElementById('basePrice');
                  if (!el) return;
                  // 站点展示常用千分位
                  el.value = priceComma;
                  el.dispatchEvent(new Event('input', { bubbles: true }));
                  el.dispatchEvent(new Event('change', { bubbles: true }));
                  el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
                  el.dispatchEvent(new Event('blur', { bubbles: true }));
                  if (typeof fncSetPriceUnit === 'function') {
                    try { fncSetPriceUnit(); } catch (e) {}
                  }
                  if (window.jQuery) {
                    try { jQuery(el).trigger('input').trigger('change').trigger('blur'); }
                    catch (e) {}
                  }
                }""",
                {"priceComma": price_comma, "pricePlain": price_plain},
            )
        except Exception:
            return False

        # 确认已写入
        try:
            cur = re.sub(r"[^\d]", "", await loc.first.input_value() or "")
            if cur != price_plain:
                await loc.first.fill(price_plain)
                await self.page.evaluate(
                    """(p) => {
                      const el = document.getElementById('basePrice');
                      if (!el) return;
                      el.value = p;
                      if (typeof fncSetPriceUnit === 'function') {
                        try { fncSetPriceUnit(); } catch (e) {}
                      }
                    }""",
                    price_comma,
                )
        except Exception:
            pass

        await asyncio.sleep(0.4)

        # 提交：#imgSubmitButton「상품 등록하기」
        submitted = False
        try:
            btn = self.page.locator("#imgSubmitButton")
            if await btn.count() == 0:
                btn = self.page.get_by_text("상품 등록하기", exact=True)
            if await btn.count() > 0:
                try:
                    async with self.page.expect_navigation(
                        timeout=20000, wait_until="domcontentloaded"
                    ):
                        await btn.last.click(timeout=8000)
                    submitted = True
                except Exception:
                    await btn.last.click(timeout=8000, no_wait_after=True)
                    await asyncio.sleep(2.0)
                    submitted = True
            if not submitted:
                submitted = await self.page.evaluate(
                    """() => {
                      const el = document.getElementById('imgSubmitButton');
                      if (el) { el.click(); return true; }
                      const norm = (s) => (s || '').replace(/\\s+/g, '').trim();
                      for (const n of document.querySelectorAll('a, button')) {
                        if (norm(n.innerText || n.value) === '상품등록하기') {
                          n.click(); return true;
                        }
                      }
                      return false;
                    }"""
                )
        except Exception:
            return False

        if not submitted:
            return False

        await asyncio.sleep(1.2)
        try:
            conf = self.page.locator("button, a, input[type=button]").filter(
                has_text=re.compile(r"^확인$|^예$|确定|OK")
            )
            if await conf.count() > 0 and await conf.first.is_visible():
                await conf.first.click(timeout=2500)
                await asyncio.sleep(0.5)
        except Exception:
            pass

        return True

    async def set_orders_visibility(
        self,
        *,
        hide: bool,
        order_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Bulk hide/show sell listings on mybayStatusSellList.

        hide=True  → 底部 전체선택 → 숨김
        hide=False → Playwright 逐个点击每行 숨김해제（点完再查，直到没有）
        """
        from adapters.browser_util import hide_browser_window, silence_native_dialogs

        await self.ensure_browser(headless=False)
        try:
            await hide_browser_window(self.page)
        except Exception:
            pass
        url = "https://www.itembay.com/mybay/status/mybayStatusSellList"
        cur = (self.page.url or "").split("?", 1)[0].lower()
        if "mybaystatusselllist" not in cur:
            try:
                await self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
            except Exception as exc:
                raise RuntimeError(f"无法打开挂单页: {exc}") from exc
            await asyncio.sleep(1.5)
        else:
            await asyncio.sleep(0.4)
        await silence_native_dialogs(self.page)
        try:
            await self.page.wait_for_selector("table tbody tr", timeout=10000)
        except Exception:
            pass

        # 未登录 / 成人验证页
        cur = (self.page.url or "").split("?", 1)[0].lower()
        if re.search(r"/login|loginadult", cur):
            return {
                "ok": False,
                "hide": hide,
                "action": "숨김" if hide else "숨김해제",
                "select": {"mode": "not-logged-in"},
                "clicked": [],
                "skipped": [f"未登录: {self.page.url}"],
                "scanned": 0,
                "remaining": -1,
            }

        want = {str(x).strip() for x in (order_ids or []) if str(x).strip()}

        # Itembay 隐藏/显示是图片按钮：靠 alt/title/onclick，不是文字
        # 显示: <a title="숨김해제" onclick="fncCheckVisibleItem(...)">
        # 隐藏: <img alt="전체선택" onclick="fncCheckToggle(...)"> + <img alt="숨김" onclick="fncCheckHiddenItem()">

        async def _accept_dialogs() -> None:
            await silence_native_dialogs(self.page)

        def _count_unhide_js() -> str:
            return """() => {
              return document.querySelectorAll(
                'a[title=\"숨김해제\"], a[onclick*=\"fncCheckVisibleItem\"] img[alt=\"숨김해제\"], img[alt=\"숨김해제\"]'
              ).length;
            }"""

        async def _sell_list_page_numbers() -> list[int]:
            try:
                nums = await self.page.evaluate(
                    """() => {
                      const out = new Set();
                      for (const el of document.querySelectorAll(
                        'a, button, span, li, em, strong'
                      )) {
                        const t = (el.innerText || '').trim();
                        if (!/^\\d{1,3}$/.test(t)) continue;
                        const n = parseInt(t, 10);
                        if (n < 1 || n > 80) continue;
                        const box = el.closest(
                          '.paging, .pagination, .page, .paginate, nav, td, div, ul'
                        );
                        const bt = ((box && box.innerText) || '').replace(/\\s+/g, ' ');
                        if (bt.length > 300) continue;
                        if (/S\\d{8,}/.test(bt) && /원/.test(bt)) continue;
                        out.add(n);
                      }
                      return [...out].sort((a, b) => a - b);
                    }"""
                )
                return [int(x) for x in (nums or []) if int(x) >= 1]
            except Exception:
                return []

        async def _click_sell_list_page(page_num: int) -> bool:
            try:
                hit = await self.page.evaluate(
                    """(pageNum) => {
                      const want = String(pageNum);
                      const nodes = Array.from(document.querySelectorAll(
                        'a, button, span, li, em, strong'
                      ));
                      for (const el of nodes) {
                        if ((el.innerText || '').trim() !== want) continue;
                        const box = el.closest(
                          '.paging, .pagination, .page, .paginate, nav, td, div, ul'
                        );
                        const bt = ((box && box.innerText) || '').replace(/\\s+/g, ' ');
                        if (bt.length > 300) continue;
                        if (/S\\d{8,}/.test(bt) && /원/.test(bt)) continue;
                        (el.closest('a') || el).click();
                        return true;
                      }
                      // goPage(n) fallback
                      if (typeof goPage === 'function') {
                        try { goPage(pageNum); return true; } catch (e) {}
                      }
                      return false;
                    }""",
                    int(page_num),
                )
                if hit:
                    await asyncio.sleep(1.0)
                return bool(hit)
            except Exception:
                return False

        if not hide:
            clicked: list[str] = []
            errors: list[str] = []
            hows: list[str] = []
            await _accept_dialogs()
            page_nums = await _sell_list_page_numbers()
            if not page_nums:
                page_nums = [1]

            for i, pn in enumerate(page_nums):
                if i > 0 or pn != 1:
                    if not await _click_sell_list_page(pn):
                        errors.append(f"page{pn}:nav")
                        continue
                for _ in range(40):
                    meta = await self.page.evaluate(
                        """(want) => {
                          const nodes = Array.from(document.querySelectorAll(
                            'a[title=\"숨김해제\"], a[onclick*=\"fncCheckVisibleItem\"]'
                          ));
                          for (const a of nodes) {
                            const tr = a.closest('tr');
                            const serialM = ((tr && tr.innerText) || '').match(/S\\d{8,}/i);
                            const serial = serialM ? serialM[0] : '';
                            const oid = serial.replace(/^S/i, '');
                            if (want.length && serial && !want.includes(serial)
                                && !want.includes(oid)) continue;
                            const img = a.querySelector('img[alt=\"숨김해제\"]');
                            if (!img && (a.getAttribute('title') || '') !== '숨김해제')
                              continue;
                            return {
                              serial: serial || oid || '?',
                              onclick: (a.getAttribute('onclick') || '').slice(0, 240),
                            };
                          }
                          return null;
                        }""",
                        list(want),
                    )
                    if not meta:
                        break

                    serial = meta.get("serial") or "?"
                    onclick = (meta.get("onclick") or "").strip()
                    try:
                        if onclick:
                            await self.page.evaluate(
                                """(code) => { (new Function(code))(); }""",
                                onclick,
                            )
                            how = "fncCheckVisibleItem"
                        else:
                            loc = self.page.locator(
                                f'a[title="숨김해제"][onclick*="{serial.lstrip("Ss")}"]'
                            )
                            if await loc.count() == 0:
                                loc = self.page.locator('a[title="숨김해제"]').first
                            await loc.first.click(timeout=5000, no_wait_after=True)
                            how = "click-img"
                        hows.append(how)
                        clicked.append(serial)
                    except Exception as exc:
                        errors.append(f"{serial}:{exc}"[:120])
                        break

                    await asyncio.sleep(0.7)
                    try:
                        conf = self.page.locator(
                            "button, a, input[type=button]"
                        ).filter(has_text=re.compile(r"^확인$|^예$|确定|OK"))
                        if await conf.count() > 0 and await conf.first.is_visible():
                            await conf.first.click(timeout=2000)
                            await asyncio.sleep(0.35)
                    except Exception:
                        pass

                    if "mybayStatusSellList" not in (self.page.url or ""):
                        try:
                            await self.page.goto(
                                url, wait_until="domcontentloaded", timeout=45000
                            )
                            await asyncio.sleep(0.9)
                            if pn > 1:
                                await _click_sell_list_page(pn)
                        except Exception as exc:
                            errors.append(f"return:{exc}"[:90])
                            break

            remaining = await self.page.evaluate(_count_unhide_js())
            try:
                await hide_browser_window(self.page)
            except Exception:
                pass
            return {
                "ok": bool(clicked) and int(remaining or 0) == 0,
                "hide": False,
                "action": "숨김해제",
                "select": {
                    "mode": "img-alt-fncCheckVisibleItem",
                    "hows": hows,
                    "pages": page_nums,
                },
                "clicked": clicked,
                "skipped": errors,
                "scanned": len(clicked) + int(remaining or 0),
                "remaining": remaining,
            }

        # hide: 有 order_ids → 只勾目标行再 숨김；否则每页 전체선택 → 숨김
        await _accept_dialogs()
        page_nums = await _sell_list_page_numbers()
        if not page_nums:
            page_nums = [1]

        pages_ok: list[int] = []
        clicked_ids: list[str] = []
        page_errors: list[str] = []
        last_select = "none"
        selective = bool(want)

        async def _click_hide_btn() -> bool:
            return bool(
                await self.page.evaluate(
                    """() => {
                      const img = document.querySelector(
                        'img[alt=\"숨김\"], img[title=\"숨김\"]'
                      );
                      if (img) {
                        if (typeof img.onclick === 'function') img.onclick();
                        else if (img.getAttribute('onclick')) {
                          (new Function(img.getAttribute('onclick')))();
                        } else {
                          img.click();
                        }
                        return true;
                      }
                      if (typeof fncCheckHiddenItem === 'function') {
                        fncCheckHiddenItem();
                        return true;
                      }
                      return false;
                    }"""
                )
            )

        async def _confirm_if_any() -> None:
            await asyncio.sleep(0.6)
            try:
                conf = self.page.locator(
                    "button, a, input[type=button]"
                ).filter(has_text=re.compile(r"^확인$|^예$|确定|OK"))
                if await conf.count() > 0 and await conf.first.is_visible():
                    await conf.first.click(timeout=2500)
                    await asyncio.sleep(0.35)
            except Exception:
                pass

        for i, pn in enumerate(page_nums):
            if i > 0 or pn != 1:
                if not await _click_sell_list_page(pn):
                    page_errors.append(f"page{pn}:nav")
                    continue

            select_mode = "none"
            checked_n = 0
            if selective:
                # 只勾选目标挂单，避免监控改价后「重新隐藏」把整页全藏错单
                try:
                    checked_n = int(
                        await self.page.evaluate(
                            """(want) => {
                              let n = 0;
                              for (const tr of document.querySelectorAll(
                                'table tbody tr'
                              )) {
                                const m = (tr.innerText || '').match(/S\\d{8,}/i);
                                const serial = m ? m[0] : '';
                                const oid = serial.replace(/^S/i, '');
                                const cb = tr.querySelector('input[type=checkbox]');
                                if (!cb) continue;
                                const hit = want.length && (
                                  want.includes(serial) || want.includes(oid)
                                  || (serial && want.some(
                                    (w) => serial.includes(w) || w.includes(serial)
                                  ))
                                );
                                if (hit) {
                                  if (!cb.checked) cb.click();
                                  if (cb.checked) n += 1;
                                } else if (cb.checked) {
                                  cb.click();
                                }
                              }
                              return n;
                            }""",
                            list(want),
                        )
                        or 0
                    )
                    select_mode = f"checkboxes:{checked_n}"
                except Exception as exc:
                    select_mode = f"err:{exc}"[:40]
                    checked_n = 0
                await asyncio.sleep(0.35)
                if checked_n <= 0:
                    last_select = select_mode
                    continue
            else:
                try:
                    sel = await self.page.evaluate(
                        """() => {
                          const img = document.querySelector(
                            'img[alt=\"전체선택\"], img[title=\"전체선택\"]'
                          );
                          if (img) {
                            if (typeof img.onclick === 'function') img.onclick();
                            else if (img.getAttribute('onclick')) {
                              (new Function(img.getAttribute('onclick')))();
                            } else {
                              img.click();
                            }
                            return 'img-전체선택';
                          }
                          if (typeof fncCheckToggle === 'function') {
                            const form = document.getElementById('frmMybay');
                            if (form && form.chkRemove) {
                              fncCheckToggle(form.chkRemove, true);
                              return 'fncCheckToggle';
                            }
                          }
                          return '';
                        }"""
                    )
                    if sel:
                        select_mode = sel
                        await asyncio.sleep(0.4)
                except Exception as exc:
                    select_mode = f"err:{exc}"[:40]

                if select_mode in ("none", "") or str(select_mode).startswith("err:"):
                    await self.page.evaluate(
                        """() => {
                          for (const tr of document.querySelectorAll(
                            'table tbody tr'
                          )) {
                            const cb = tr.querySelector('input[type=checkbox]');
                            if (cb && !cb.checked) cb.click();
                          }
                        }"""
                    )
                    select_mode = "checkboxes"
                    await asyncio.sleep(0.35)

            last_select = select_mode
            hide_ok = False
            try:
                await silence_native_dialogs(self.page)
                hide_ok = await _click_hide_btn()
            except Exception as exc:
                page_errors.append(f"page{pn}:{exc}"[:80])
                continue

            await _confirm_if_any()

            if hide_ok:
                pages_ok.append(pn)
                if selective and checked_n:
                    clicked_ids.append(f"page{pn}:{checked_n}")
            else:
                page_errors.append(f"page{pn}:no-숨김")

        if len(page_nums) > 1:
            try:
                await self.page.goto(
                    url, wait_until="domcontentloaded", timeout=45000
                )
                await asyncio.sleep(0.8)
                await silence_native_dialogs(self.page)
            except Exception:
                pass

        # 指定单号但本轮页面上都没勾到 → 视为已隐藏或找不到
        if selective and not pages_ok and not page_errors:
            try:
                await hide_browser_window(self.page)
            except Exception:
                pass
            return {
                "ok": True,
                "hide": True,
                "action": "숨김",
                "select": {"mode": "already-hidden-or-miss", "pages": page_nums},
                "clicked": [],
                "skipped": [],
                "scanned": len(page_nums),
            }

        try:
            await hide_browser_window(self.page)
        except Exception:
            pass
        return {
            "ok": bool(pages_ok),
            "hide": True,
            "action": "숨김",
            "select": {"mode": last_select, "pages": page_nums},
            "clicked": clicked_ids if selective else [f"page{p}" for p in pages_ok],
            "skipped": page_errors
            if page_errors
            else ([] if pages_ok else ["未找到 숨김 图片按钮 / fncCheckHiddenItem"]),
            "scanned": len(page_nums),
        }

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
