"""Align market listings with my-order servers; skip first row."""

from __future__ import annotations

import re
from typing import Any

from core.compare import normalize_server_key

# Job label → keywords in 挂单 title/game
LABEL_GAME_HINTS: dict[str, list[str]] = {
    "塔2": ["아이온2", "아이온", "aion2", "aion"],
    "天堂经典": ["리니지클래식", "리니지", "lineage"],
    "sol": ["솔", "인챈트", "sol", "enchant", "SOL"],
}


def server_from_order_title(title: str, game: str = "") -> str:
    """Parse server from 挂单 text.

    Itembay format (primary): '솔:인챈트 - 칼테온2' → '칼테온2'
    Itemmania: '아이온2 / 루드라(마족)' → '루드라(마족)'
    Legacy '>' format: '아이온2 > 콰이링[마족] > 1억' → '콰이링[마족]'
    """
    t = (title or "").strip()
    if not t:
        return (game or "").strip()

    # Prefer "게임 - 서버" (server after dash, e.g. red-box on sell list)
    for line in t.splitlines():
        line = line.strip()
        if re.search(r"\s[-–—]\s", line):
            parts = re.split(r"\s+[-–—]\s+", line, maxsplit=1)
            if len(parts) >= 2 and parts[1].strip():
                return parts[1].strip()

    m = re.search(r"^.+?\s+[-–—]\s+(.+)$", t, re.M)
    if m:
        right = m.group(1).strip().splitlines()[0].strip()
        if right and not right.startswith("수량"):
            return right

    # Itemmania: game / server(faction)
    m = re.search(
        r"[/>|]\s*([가-힣A-Za-z0-9]+[(\[](?:천족|마족)[)\]])",
        t,
    )
    if m:
        return m.group(1).strip()

    # Legacy: game > server > ...
    parts = [p.strip() for p in t.split(">") if p.strip()]
    if len(parts) >= 2:
        return parts[1]
    return (game or "").strip()


def _order_blob(order: dict[str, Any]) -> str:
    """Combine fields used for game-label detection (Itemmania cards often
    put 아이온2 in game/server, while title is only '게임머니 팝니다')."""
    raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
    parts = [
        order.get("game") or "",
        order.get("title") or "",
        order.get("server") or "",
        order.get("status") or "",
        raw.get("game") or "",
        raw.get("server") or "",
        raw.get("title") or "",
        raw.get("card_text") or "",
        raw.get("meta") or "",
        raw.get("href") or "",
    ]
    return " ".join(str(p) for p in parts if p).lower()


def order_matches_label(order: dict[str, Any], label: str) -> bool:
    hints = LABEL_GAME_HINTS.get(label or "", [])
    if not hints:
        return True
    blob = _order_blob(order)
    return any(h.lower() in blob for h in hints)


def label_from_order(order: dict[str, Any]) -> str | None:
    """Detect job label (塔2 / 天堂经典 / sol) from hang-order game/title/server."""
    blob = _order_blob(order)
    # Prefer more specific hints first
    for label, hints in (
        ("sol", LABEL_GAME_HINTS["sol"]),
        ("天堂经典", LABEL_GAME_HINTS["天堂经典"]),
        ("塔2", LABEL_GAME_HINTS["塔2"]),
    ):
        if any(h.lower() in blob for h in hints):
            return label
    return None


def enrich_order_game_server(order: dict[str, Any]) -> dict[str, Any]:
    """Fill game/server from Itemmania card: ul.subject 제2항 = 서버."""
    o = dict(order or {})
    raw = dict(o.get("raw") or {}) if isinstance(o.get("raw"), dict) else {}
    blob = " ".join(
        str(x)
        for x in (
            o.get("game"),
            o.get("title"),
            o.get("server"),
            raw.get("card_text"),
            raw.get("meta"),
            raw.get("title"),
        )
        if x
    )
    if not str(o.get("server") or "").strip():
        # Prefer: 아이온2 월드거래소(마족) — server right after game name
        m = re.search(
            r"(?:아이온2|아이온|리니지클래식|리니지)\s+"
            r"([가-힣A-Za-z0-9]+[(\[](?:천족|마족)[)\]])",
            blob,
        )
        if m:
            o["server"] = m.group(1)
        else:
            m = re.search(
                r"([가-힣A-Za-z0-9]+)\s*[/>|]\s*"
                r"([가-힣A-Za-z0-9]+[(\[](?:천족|마족)[)\]])",
                blob,
            )
            if m:
                if not str(o.get("game") or "").strip():
                    o["game"] = m.group(1)
                o["server"] = m.group(2)
            else:
                sm = re.search(
                    r"([가-힣A-Za-z0-9]+)[(\[](?:천족|마족)[)\]]",
                    blob,
                )
                if sm:
                    o["server"] = sm.group(0)
    if not str(o.get("game") or "").strip():
        gm = re.search(
            r"(아이온2|아이온|리니지클래식|리니지|솔\s*:?\s*인챈트|인챈트)",
            blob,
            re.I,
        )
        if gm:
            o["game"] = gm.group(1)
    if not str(o.get("server") or "").strip():
        o["server"] = server_from_order_title(
            str(o.get("title") or blob), str(o.get("game") or "")
        )
    raw["game"] = o.get("game") or raw.get("game") or ""
    raw["server"] = o.get("server") or raw.get("server") or ""
    if blob and not raw.get("card_text"):
        raw["card_text"] = blob[:350]
    o["raw"] = raw
    return o


def raw_servers_from_orders(
    orders: list[dict[str, Any]],
    *,
    label: str = "",
) -> list[str]:
    """Display server names from 挂单 (for UI click), e.g. '칼테온2', '콰이링[마족]'."""
    out: list[str] = []
    seen: set[str] = set()
    for o in orders or []:
        o = enrich_order_game_server(o)
        if label and not order_matches_label(o, label):
            continue
        raw = str(o.get("server") or "").strip()
        if not raw:
            raw = server_from_order_title(
                str(o.get("title") or ""), str(o.get("game") or "")
            )
        raw = raw.strip()
        if not raw:
            continue
        # 天/魔世界交易所须按阵营分别保留，不能都折叠成「월드거래소」
        if is_world_exchange_server(raw):
            key = f"world:{faction_region_for_server(raw) or raw}"
        else:
            key = normalize_server_key(raw) or raw
        if key in seen:
            continue
        seen.add(key)
        out.append(raw)
    return out


def faction_region_for_server(server: str) -> str | None:
    """Map hangul faction to DD373 游戏区 chip."""
    s = server or ""
    if "마족" in s or "魔族" in s:
        return "魔族（韩服）"
    if "천족" in s or "天族" in s:
        return "天族（韩服）"
    return None


def is_world_exchange_server(server: str) -> bool:
    """월드거래소(천족/마족) = 天族/魔族世界交易所（跨服池）."""
    s = (server or "").replace(" ", "")
    return any(
        x in s
        for x in ("월드거래소", "世界交易所", "跨服专区", "跨服")
    )


def servers_from_orders(
    orders: list[dict[str, Any]],
    *,
    label: str = "",
) -> set[str]:
    """Normalized server keys from 挂单 that match this game label."""
    return {
        normalize_server_key(s) or s
        for s in raw_servers_from_orders(orders, label=label)
        if s
    }


def filter_listings_by_servers(
    listings: list[dict[str, Any]],
    server_keys: set[str],
) -> list[dict[str, Any]]:
    """Keep market rows whose server matches 挂单 servers. No keys → keep all."""
    if not server_keys:
        return list(listings or [])
    out: list[dict[str, Any]] = []
    for row in listings or []:
        s = str(row.get("server") or (row.get("raw") or {}).get("server") or "")
        key = normalize_server_key(s)
        if key in server_keys:
            out.append(row)
            continue
        # e.g. 挂单「칼테온2」 vs 行情「칼테온2」 / partial hangul
        if any(k and (k == key or k in s or (key and key in k)) for k in server_keys):
            out.append(row)
    return out


def skip_first_listing(
    listings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """从第二条开始：丢弃排序后的第一条行情."""
    rows = list(listings or [])
    if len(rows) <= 1:
        return rows
    return rows[1:]


def reindex_listings(listings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for i, row in enumerate(listings or [], start=1):
        copy = dict(row)
        copy["index"] = i
        out.append(copy)
    return out


def align_market_to_orders(
    listings: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    *,
    label: str = "",
    skip_first: bool = True,
) -> list[dict[str, Any]]:
    """Filter by 挂单同区服, optionally drop first row, reindex."""
    keys = servers_from_orders(orders, label=label)
    rows = filter_listings_by_servers(listings, keys)
    # Sort by unit price so「第一条」=最低价
    def _unit(x: dict[str, Any]) -> float:
        try:
            return float(x.get("unit_price") or 0)
        except (TypeError, ValueError):
            return 0

    rows = sorted(rows, key=_unit)
    if skip_first:
        rows = skip_first_listing(rows)
    return reindex_listings(rows)
