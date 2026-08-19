"""Shared types and base adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Listing:
    index: int = 0
    item_type: str = ""
    title: str = ""
    seller: str = ""
    rating: str = ""
    quantity: str = ""
    total_price: int = 0
    unit_price: int = 0
    time: str = ""
    order_id: str = ""
    server: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class MyOrder:
    order_id: str = ""
    game: str = ""
    title: str = ""
    quantity: str = ""
    total_price: int = 0
    unit_price: int = 0
    status: str = ""
    server: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PlatformAdapter(ABC):
    platform: str = ""

    @abstractmethod
    async def ensure_browser(self, headless: bool = False) -> None:
        ...

    @abstractmethod
    async def login(
        self,
        username: str = "",
        password: str = "",
    ) -> dict[str, Any]:
        """Open login page; credentials optional; captcha may need manual help."""

    @abstractmethod
    async def check_status(self) -> dict[str, Any]:
        """Return {logged_in, username, balance}."""

    @abstractmethod
    async def fetch_market(self, url: str) -> list[Listing]:
        ...

    @abstractmethod
    async def fetch_my_orders(self) -> list[MyOrder]:
        ...

    @abstractmethod
    async def delist(self, order_id: str) -> bool:
        ...

    @abstractmethod
    async def relist(
        self,
        *,
        order: MyOrder | dict[str, Any],
        unit_price: int,
    ) -> bool:
        ...

    @abstractmethod
    async def close(self) -> None:
        ...
