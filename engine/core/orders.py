"""Order helpers shared by scheduler and adapters."""

from __future__ import annotations

from typing import Any


def is_order_hidden(order: dict[str, Any] | None) -> bool:
    """Whether a hang-order dict is currently hidden on the platform.

    Uses ``raw.hidden`` or status markers: Itemmania ``숨김상태``,
    Itembay ``숨김해제…`` (unhide control ⇒ currently hidden).
    Do not match bare ``숨김`` (hits toolbar / button labels).
    """
    if not isinstance(order, dict):
        return False
    raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
    st = str(order.get("status") or "")
    return bool(raw.get("hidden")) or (
        "숨김상태" in st or st.startswith("숨김해제")
    )


def is_row_hidden(row: dict[str, Any] | None) -> bool:
    """Itemmania scrape-row / order-row hidden flag."""
    if not isinstance(row, dict):
        return False
    return bool(row.get("hidden")) or "숨김상태" in str(row.get("status") or "")
