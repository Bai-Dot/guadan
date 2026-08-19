"""DD373.com market monitor adapter (API行情，监控不改价)."""

from __future__ import annotations

import os
import re
from typing import Any

from playwright.async_api import BrowserContext, Page, async_playwright

from adapters.base import Listing, MyOrder, PlatformAdapter
from db.database import profile_dir


# Map DD373 game slug → UI label
DD373_URL_LABELS: dict[str, str] = {
    "s-r0f5te": "塔2",
    "s-q0kacj": "天堂经典",
    "s-a9bc2a": "sol",  # SOL:enchant 钻石
}

# Job id → 默认监控页（DB 无 URL 时回退）
DD373_JOB_URLS: dict[str, str] = {
    "dd373-ta2": "https://www.dd373.com/s-r0f5te.html",
    "dd373-lineage": "https://www.dd373.com/s-q0kacj.html",
    "dd373-sol": "https://www.dd373.com/s-a9bc2a-c-rf5hgr.html",
}


def _label_from_url(url: str) -> str:
    for key, label in DD373_URL_LABELS.items():
        if key in (url or ""):
            return label
    return ""


class Dd373Adapter(PlatformAdapter):
    platform = "dd373"

    def __init__(self) -> None:
        self._pw = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self.profile_path = profile_dir("dd373")

    async def ensure_browser(self, headless: bool = False) -> None:
        if self._context:
            return
        if os.environ.get("GUADAN_HEADLESS", "").strip() in ("1", "true", "True"):
            headless = True
        self._pw = await async_playwright().start()
        self._context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_path),
            headless=headless,
            viewport={"width": 1400, "height": 900},
            locale="zh-CN",
        )
        if self._context.pages:
            self._page = self._context.pages[0]
        else:
            self._page = await self._context.new_page()

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Browser not started")
        return self._page

    async def login(self, username: str = "", password: str = "") -> dict[str, Any]:
        await self.ensure_browser(headless=False)
        await self.page.goto(
            "https://www.dd373.com/",
            wait_until="domcontentloaded",
            timeout=60000,
        )
        return await self.check_status()

    async def check_status(self) -> dict[str, Any]:
        await self.ensure_browser(headless=False)
        try:
            await self.page.goto(
                "https://www.dd373.com/",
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
        html = await self.page.content()
        logged_in = bool(
            re.search(r"退出|我的DD373|个人中心|欢迎", html)
        ) and not re.search(r"登录注册|立即登录", html)
        username = ""
        try:
            for sel in [".user-name", ".username", "[class*='user']"]:
                el = self.page.locator(sel).first
                if await el.count() > 0:
                    text = (await el.inner_text()).strip()
                    if text and len(text) < 40:
                        username = text
                        break
        except Exception:
            pass
        return {
            "logged_in": logged_in,
            "username": username,
            "balance": "",
            "profile_path": str(self.profile_path),
        }

    async def fetch_market(
        self,
        url: str,
        label: str = "",
        servers: list[str] | None = None,
    ) -> list[Listing]:
        """拉行情：官方 ApiGetShopList（比例排序），不浏览器抓页.

        塔2 后续由 pick_dd373_unit 过滤基纳≥5000万并按累计阈值取末单价.
        """
        game_label = label or _label_from_url(url)
        try:
            rows = await self._fetch_market_api(game_label, servers)
            self._last_server_select = {  # type: ignore[attr-defined]
                "ok": bool(rows),
                "selected": list({str(r.server) for r in rows if r.server}),
                "error": "" if rows else "api empty",
                "keys": [],
                "source": "ApiGetShopList",
            }
            return rows
        except Exception as exc:
            self._last_server_select = {  # type: ignore[attr-defined]
                "ok": False,
                "selected": [],
                "error": str(exc),
                "keys": [],
                "source": "ApiGetShopList",
            }
            raise

    async def _fetch_market_api(
        self,
        game_label: str,
        servers: list[str] | None = None,
    ) -> list[Listing]:
        from adapters.dd373_api import Dd373ApiClient, shop_row_to_listing_fields

        if not getattr(self, "_api", None):
            self._api = Dd373ApiClient()  # type: ignore[attr-defined]
        api: Dd373ApiClient = self._api  # type: ignore[attr-defined]

        game = await api.resolve_game(game_label)
        if not game:
            raise RuntimeError(f"DD373 未找到游戏: {game_label}")
        game_id = str(game.get("Id") or "")
        shop_type_id = await api.resolve_shop_type_id(game_id, game_label)
        if not game_id or not shop_type_id:
            raise RuntimeError(f"DD373 缺少 GameId/ShopType: {game_label}")

        targets = await api.game_other_ids_for_servers(
            label=game_label,
            game_id=game_id,
            servers=servers,
        )
        if not targets:
            raise RuntimeError(f"DD373 无匹配区服: {game_label} {servers}")

        all_rows: list[Listing] = []
        seen: set[str] = set()
        for other_id, display_server in targets:
            raw_rows = await api.fetch_shop_list(
                game_id=game_id,
                game_other_id=other_id,
                shop_type_id=shop_type_id,
            )
            for row in raw_rows:
                fields = shop_row_to_listing_fields(
                    row, server=display_server, label=game_label
                )
                oid = str(fields.get("order_id") or "") or (
                    f"{fields.get('title')}|{display_server}|{fields.get('total_price')}"
                )
                if oid in seen:
                    continue
                seen.add(oid)
                all_rows.append(
                    Listing(
                        index=len(all_rows) + 1,
                        item_type=str(fields.get("item_type") or "游戏币"),
                        title=str(fields.get("title") or ""),
                        seller=str(fields.get("seller") or "-"),
                        rating=str(fields.get("rating") or "-"),
                        quantity=str(fields.get("quantity") or ""),
                        total_price=int(fields.get("total_price") or 0),
                        unit_price=int(fields.get("unit_price") or 0),
                        time=str(fields.get("time") or "-"),
                        order_id=str(fields.get("order_id") or ""),
                        server=display_server,
                        raw=dict(fields.get("raw") or {}),
                    )
                )
        return all_rows

    async def fetch_my_orders(self) -> list[MyOrder]:
        return []

    async def delist(self, order_id: str) -> bool:
        return False

    async def relist(self, *, order: MyOrder | dict[str, Any], unit_price: int) -> bool:
        return False

    async def close(self) -> None:
        if self._context:
            await self._context.close()
            self._context = None
            self._page = None
        if self._pw:
            await self._pw.stop()
            self._pw = None
