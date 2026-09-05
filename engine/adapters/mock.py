"""Mock adapters for offline UI / pipeline testing. Set GUADAN_MOCK=1."""

from __future__ import annotations

import asyncio
import os
import random
from typing import Any

from adapters.base import Listing, MyOrder, PlatformAdapter


def use_mock() -> bool:
    return os.environ.get("GUADAN_MOCK", "").strip() in ("1", "true", "True", "yes")


class MockAdapter(PlatformAdapter):
    def __init__(self, platform: str) -> None:
        self.platform = platform
        self._logged_in = True
        self._my_price = 100
        self._order_id = f"{platform}-order-1"

    async def ensure_browser(self, headless: bool = False, **kwargs: Any) -> bool:
        return True

    async def login(self, username: str = "", password: str = "") -> dict[str, Any]:
        await asyncio.sleep(0.3)
        self._logged_in = True
        return {
            "logged_in": True,
            "username": username or f"demo_{self.platform}",
            "balance": "812,117원",
            "profile_path": "",
        }

    async def check_status(self, navigate: bool = False, launch_browser: bool = False):
        return {
            "logged_in": self._logged_in,
            "username": f"demo_{self.platform}",
            "balance": "812,117원",
            "profile_path": "",
        }

    async def fetch_market(self, url: str) -> list[Listing]:
        await asyncio.sleep(0.2)
        base = random.choice([90, 95, 100, 105, 110])
        sellers = ["alpha샵", "beta거래", "gamma", "demo_" + self.platform, "rival9"]
        out: list[Listing] = []
        for i, seller in enumerate(sellers, start=1):
            unit = base + i * 5
            if seller.startswith("demo_"):
                unit = self._my_price
            qty = 1000 * i
            out.append(
                Listing(
                    index=i,
                    item_type="游戏币",
                    title=f"[Mock] {self.platform} gold pack #{i} | {url[-24:]}",
                    seller=seller if not seller.startswith("demo_") else f"demo_{self.platform}",
                    rating="4.9",
                    quantity=str(qty),
                    total_price=unit * 10,
                    unit_price=unit,
                    time=f"{i}分钟前",
                    order_id=self._order_id if seller.startswith("demo_") else f"m-{i}",
                )
            )
        out.sort(key=lambda x: x.unit_price)
        for i, row in enumerate(out, start=1):
            row.index = i
        return out

    async def fetch_my_orders(self) -> list[MyOrder]:
        return [
            MyOrder(
                order_id=self._order_id,
                game="流放2",
                title="[Mock] my listing",
                quantity="10000",
                total_price=self._my_price * 10,
                unit_price=self._my_price,
                status="판매중",
            )
        ]

    async def delist(self, order_id: str) -> bool:
        await asyncio.sleep(0.2)
        return True

    async def relist(self, *, order: MyOrder | dict[str, Any], unit_price: int) -> bool:
        await asyncio.sleep(0.2)
        self._my_price = int(unit_price)
        return True

    async def close(self) -> None:
        return None
