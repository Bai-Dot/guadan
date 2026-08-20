"""Cross-platform price comparison (Itembay/Mania vs DD373)."""

from __future__ import annotations

import re
from typing import Any

from core.server_aliases import to_hangul_server
from core.pricing import (
    TA2_MIN_QUANTITY,
    TA2_KR_MIN_UNIT_PRICE_100MAN,
    TA2_CUMULATIVE_QTY_THRESHOLD,
    TA2_CUMULATIVE_QTY_MIN,
    TA2_CUMULATIVE_QTY_STEP,
    filter_listings_by_min_qty,
    filter_listings_by_min_unit,
    listing_quantity,
    parse_ta2_cum_qty_max,
    parse_ta2_kr_min_unit_100man,
    ta2_cum_qty_band_for,
)

LABEL_TO_DD373_JOB = {
    "塔2": "dd373-ta2",
    "天堂经典": "dd373-lineage",
    "sol": "dd373-sol",
}

# Hangul + optional Chinese paren gloss + optional trailing digits
# e.g. 칼테온2 / 칼테온（卡尔特昂）2 / 레지나1
_HANGUL_GLOSS = re.compile(
    r"([가-힣]+)(?:\s*[（(][^）)]+[）)])?\s*(\d*)"
)
# Cross-server / exchange pools — no 1:1 DD373 server match
_SKIP_SERVER_KEYS = {
    "월드거래소",
    "世界交易所",
    "跨服",
    "跨服专区",
}


def nth_sorted_unit(
    units: list[float],
    *,
    n: int = 1,
) -> float | None:
    """Ascending pick the n-th unit price (1-based). If fewer than n, use last."""
    vals = sorted(u for u in units if u is not None and u > 0)
    if not vals:
        return None
    idx = min(max(1, int(n)), len(vals)) - 1
    return vals[idx]


# DD373 比价（非塔2取最低；塔2 见 ta2_unit_by_cumulative_qty）
DD373_COMPARE_RANK = 5


def ta2_resolve_cum_threshold(
    pool_total: int,
    *,
    max_threshold: int = TA2_CUMULATIVE_QTY_THRESHOLD,
    min_threshold: int = TA2_CUMULATIVE_QTY_MIN,
    step: int = TA2_CUMULATIVE_QTY_STEP,
) -> int:
    """池深够则用上限；不够则按步长下调，最低用下限."""
    th = int(max_threshold)
    floor = int(min_threshold)
    step = max(1, int(step))
    pool = max(0, int(pool_total or 0))
    while pool <= th and th > floor:
        th -= step
    return max(th, floor)


def _cum_qty_max_abs(cum_qty_max: int | None) -> int:
    """设置/入参 → 累计优先上限绝对值."""
    return parse_ta2_cum_qty_max(cum_qty_max)


def ta2_dd373_buy_unit(
    rows: list[dict[str, Any]],
    *,
    cum_qty_max: int | None = None,
) -> tuple[float | None, int, str]:
    """塔2 DD373：累计阈值末单价 + 生效阈值 + 文案档位.

    Returns ``(unit, effective_threshold, band_text)``.
    """
    max_th = _cum_qty_max_abs(cum_qty_max)
    pool = sum(listing_quantity(x, platform="dd373") for x in rows)
    th = ta2_resolve_cum_threshold(pool, max_threshold=max_th)
    unit = ta2_unit_by_cumulative_qty(
        rows, unit_fn=_dd373_unit, threshold=th
    )
    return unit, th, ta2_cum_qty_band_for(max_th)


def ta2_unit_by_cumulative_qty(
    rows: list[dict[str, Any]],
    *,
    threshold: int | None = None,
    unit_fn,
    platform: str = "dd373",
) -> float | None:
    """塔2：≥5000万池内按单价升序累加，取累计首次超过阈值那一档的单价.

    阈值优先上限；池深不够则按步长降到下限（见 TA2_CUMULATIVE_QTY_*）。
    越过阈值后立即停止，不能继续被更高价覆盖。
    若全程累计仍 ≤ 生效阈值，回退为池内最高单价.
    """
    entries: list[tuple[float, int]] = []
    for row in rows:
        unit = unit_fn(row)
        if not unit or unit <= 0:
            continue
        qty = listing_quantity(row, platform=platform)
        if qty <= 0:
            continue
        entries.append((float(unit), qty))
    if not entries:
        return None
    entries.sort(key=lambda x: x[0])
    pool_total = sum(q for _, q in entries)
    th = (
        int(threshold)
        if threshold is not None
        else ta2_resolve_cum_threshold(pool_total)
    )
    total = 0
    picked = entries[-1][0]
    for unit, qty in entries:
        total += qty
        if total > th:
            picked = unit
            break
    return round(picked, 6)


def _platform_sell_rank(
    label: str, *, kr_compare_rank: int | None = None
) -> int | None:
    """韩站参考价档位（塔2 → 须填写第 n；未填返回 None）。"""
    if (label or "") != "塔2":
        return 1
    if kr_compare_rank is None:
        return None
    n = int(kr_compare_rank)
    return n if n >= 1 else None


def _dd373_buy_rank(label: str) -> int:
    """比价面板 DD373 档位（非塔2取最低；塔2改走累计阈值）."""
    return DD373_COMPARE_RANK if (label or "") == "塔2" else 1


def _prepare_compare_listings(
    listings: list[dict[str, Any]],
    *,
    label: str,
    platform: str,
    min_unit_100man: int | None = None,
) -> list[dict[str, Any]]:
    rows = list(listings or [])
    if (label or "") != "塔2":
        return rows
    rows = filter_listings_by_min_qty(
        rows, TA2_MIN_QUANTITY, platform=platform
    )
    # 假单：仅韩站过滤 100만당 < 阈值；DD373 为元/万，不可套用
    if (platform or "").lower() in ("itembay", "itemmania"):
        floor = (
            int(TA2_KR_MIN_UNIT_PRICE_100MAN)
            if min_unit_100man is None
            else max(0, int(min_unit_100man))
        )
        rows = filter_listings_by_min_unit(rows, floor)
    return rows


def _server_platform_unit(
    units: list[float],
    *,
    label: str,
    kr_compare_rank: int | None = None,
) -> float | None:
    rank = _platform_sell_rank(label, kr_compare_rank=kr_compare_rank)
    if rank is None:
        return None
    if rank <= 1:
        return min(units) if units else None
    return nth_sorted_unit(units, n=rank)


def dd373_job_id_for_label(label: str) -> str | None:
    return LABEL_TO_DD373_JOB.get(label or "")


# Itembay / Mania net factor after fees
KR_NET_FACTOR = 0.912
# 基纳: KR 单价口径 → DD373 万
# Itembay / Itemmania: 원/千万(1000만) → ÷1000 = 元侧「万」
KINAH_WAN_PER_CHEONMAN = 1000.0


def kinah_wan_divisor(platform: str = "") -> float:
    """韩站千万 → DD373 万 的换算（Bay / Mania 同为 1000）."""
    _ = platform
    return KINAH_WAN_PER_CHEONMAN


def kr_unit_to_cny(
    kr_unit: float | int | None,
    rate: float | int | None,
    *,
    label: str = "",
    platform: str = "",
) -> float | None:
    """Convert KR market unit price to CNY comparable with DD373.

    Itembay / Itemmania 基纳: 韩币/千万 × rate × 0.912 / 1000 = 元/万
    sol:  韩币/钻 × rate × 0.912 = 元/钻
    """
    try:
        u = float(kr_unit)  # type: ignore[arg-type]
        r = float(rate)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if u <= 0 or r <= 0:
        return None
    cny = u * r * KR_NET_FACTOR
    if (label or "").lower() != "sol":
        cny /= kinah_wan_divisor(platform)
    return cny


def target_above_dd373(
    target_kr: float | int | None,
    dd373_unit: float | int | None,
    rate: float | int | None,
    *,
    label: str = "",
    platform: str = "",
) -> tuple[bool, float | None, str]:
    """Return (ok, target_cny, reason). ok=True when 换算目标价 > DD373.

    用于非塔2改价闸；塔2比价选源见 ``ta2_pick_vs_kr``（韩币直接比）。
    """
    target_cny = kr_unit_to_cny(
        target_kr, rate, label=label, platform=platform
    )
    if target_cny is None:
        return False, None, "缺少汇率或目标价，无法与 DD373 比较"
    try:
        dd = float(dd373_unit)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False, target_cny, "无有效 DD373 单价"
    if dd <= 0:
        return False, target_cny, "无有效 DD373 单价"
    if target_cny <= dd:
        return (
            False,
            target_cny,
            f"目标价换算 {target_cny:.4f} 未高于 DD373 {dd}",
        )
    return True, target_cny, f"目标价换算 {target_cny:.4f} > DD373 {dd}"


def _extract_hangul_key(text: str) -> str:
    """Pull hangul(+digits) out of Itembay / DD373 server snippets."""
    m = _HANGUL_GLOSS.search(text or "")
    if not m:
        return ""
    return m.group(1) + (m.group(2) or "")


def normalize_server_key(server: str) -> str:
    """Normalize Itembay / Itemmania / DD373 server strings to a match key.

    Canonical key is hangul when a DD373 Chinese alias is known.

    Examples:
      지켈[마족]              → 지켈
      월드거래소[천족]         → 월드거래소
      魔族（韩服）/지켈吉凱爾 魔2 → 지켈
      天族（韩服）/希埃爾 天1   → 시엘
      韩服/泰坦女神瑞亞         → 로엔그린
      칼테온2                 → 칼테온2
      칼테온（卡尔特昂）/칼테온（卡尔特昂）2 → 칼테온2
    """
    s = (server or "").strip()
    if not s:
        return ""

    raw = ""

    # Itembay: NAME[faction]  /  Itemmania: NAME(faction)  (ASCII brackets)
    m = re.match(r"^([^\[\]()]+)\s*[\[(][^)\]]+[\])]", s)
    if m:
        raw = m.group(1).strip()
    elif "/" in s:
        # DD373: 区服/服务器名  (prefer right side; keep trailing digits)
        right = s.split("/", 1)[1].strip()
        raw = _extract_hangul_key(right)
        if not raw:
            # Chinese name before trailing 天N/魔N / spaces
            right = re.split(r"\s+", right)[0]
            right = re.sub(r"(天|魔)\d+$", "", right)
            raw = right.strip()
    else:
        raw = _extract_hangul_key(s) or s

    return to_hangul_server(raw) if raw else ""

def _listing_server(row: dict[str, Any]) -> str:
    return str(
        row.get("server")
        or (row.get("raw") or {}).get("server")
        or ""
    ).strip()


def _dd373_unit(row: dict[str, Any]) -> float | None:
    raw = row.get("raw") or {}
    if raw.get("unit_per_wan"):
        try:
            return float(raw["unit_per_wan"])
        except (TypeError, ValueError):
            pass
    up = row.get("unit_price")
    if up:
        try:
            return float(up) / 10000.0
        except (TypeError, ValueError):
            pass
    return None


def pick_dd373_unit(
    listings: list[dict[str, Any]],
    *,
    label: str = "",
    server: str = "",
    servers: list[str] | None = None,
    cum_qty_max: int | None = None,
) -> float | None:
    """DD373 改价用单价：塔2 取同服 ≥5000万 累计阈值末单价；其它取最低.

    ``server`` / ``servers`` 经 normalize 后过滤；都空则用全部韩服挂单.
    世界交易所（월드거래소 천/마）不按具体服过滤，用该阵营「全部」行情.
    ``cum_qty_max``：累计优先上限（绝对值，如 10亿=1_000_000_000）.
    """
    from core.market_align import is_world_exchange_server

    rows = list(listings or [])
    if (label or "") == "塔2":
        rows = filter_listings_by_min_qty(
            rows, TA2_MIN_QUANTITY, platform="dd373"
        )
    keys: set[str] = set()
    world_mode = False
    if server and is_world_exchange_server(server):
        world_mode = True
    if servers and any(is_world_exchange_server(s) for s in servers):
        # 仅世界挂单 → 全服；与具体服混用时仍可按具体服 keys
        if all(is_world_exchange_server(s) for s in servers):
            world_mode = True
    if not world_mode:
        if server:
            k = normalize_server_key(server)
            if k and k not in _SKIP_SERVER_KEYS:
                keys.add(k)
        for s in servers or []:
            if is_world_exchange_server(s):
                continue
            k = normalize_server_key(s)
            if k and k not in _SKIP_SERVER_KEYS:
                keys.add(k)
    filtered: list[dict[str, Any]] = []
    for row in rows:
        sk = normalize_server_key(_listing_server(row))
        if sk in _SKIP_SERVER_KEYS:
            continue
        if keys and sk not in keys:
            continue
        u = _dd373_unit(row)
        if u and u > 0:
            filtered.append(row)
    if (label or "") == "塔2":
        unit, _th, _band = ta2_dd373_buy_unit(
            filtered, cum_qty_max=cum_qty_max
        )
        return unit
    units = [_dd373_unit(row) for row in filtered]
    n = _dd373_buy_rank(label)
    return nth_sorted_unit(units, n=n)


def _platform_unit(row: dict[str, Any]) -> float | None:
    up = row.get("unit_price")
    if not up:
        return None
    try:
        return float(up)
    except (TypeError, ValueError):
        return None


def _index_by_server(
    listings: list[dict[str, Any]],
    unit_fn,
) -> dict[str, list[tuple[float, dict[str, Any]]]]:
    out: dict[str, list[tuple[float, dict[str, Any]]]] = {}
    for row in listings:
        key = normalize_server_key(_listing_server(row))
        if not key or key in _SKIP_SERVER_KEYS:
            continue
        unit = unit_fn(row)
        if not unit or unit <= 0:
            continue
        out.setdefault(key, []).append((unit, row))
    return out


def _row_brief(row: dict[str, Any], unit: float) -> dict[str, Any]:
    raw = row.get("raw") or {}
    return {
        "server": _listing_server(row),
        "title": row.get("title") or "",
        "seller": row.get("seller") or "-",
        "quantity": row.get("quantity") or "-",
        "unit": unit,
        "unit_display": raw.get("unit_per_wan") or unit,
        "ratio": raw.get("ratio_per_yuan"),
        "order_id": row.get("order_id") or "",
        "item_type": row.get("item_type") or "",
    }


def build_compare(
    platform_listings: list[dict[str, Any]],
    dd373_listings: list[dict[str, Any]],
    *,
    label: str = "",
    platform: str = "",
    cum_qty_max: int | None = None,
    min_unit_100man: int | None = None,
    kr_compare_rank: int | None = None,
) -> dict[str, Any]:
    """Build compare payload for UI blue panel.

    Prefer same-server (同区服) pairs between KR site and DD373 韩服.
    Falls back to all-listing mins if no overlapping server keys.

    ``rows`` lists every DD373 listing paired with same-server (or global)
    KR floor unit price — UI applies user FX rate and filters.
    ``cum_qty_max``：塔2 DD373 累计优先上限（绝对值）.
    ``min_unit_100man``：假单过滤阈值（100만당），None 用默认，0 不过滤.
    ``kr_compare_rank``：韩网第几低价，未填则塔2无韩站参考档。
    """
    is_ta2 = (label or "") == "塔2"
    max_th = _cum_qty_max_abs(cum_qty_max)
    band = ta2_cum_qty_band_for(max_th) if is_ta2 else None
    floor_100 = (
        parse_ta2_kr_min_unit_100man(None)
        if min_unit_100man is None
        else max(0, int(min_unit_100man))
    )
    if kr_compare_rank is None:
        rank_n = None
    else:
        try:
            rank_n = int(kr_compare_rank)
        except (TypeError, ValueError):
            rank_n = None
        if rank_n is not None and rank_n < 1:
            rank_n = None

    pl = _prepare_compare_listings(
        platform_listings or [],
        label=label,
        platform=platform,
        min_unit_100man=floor_100,
    )
    dl = _prepare_compare_listings(
        dd373_listings or [], label=label, platform="dd373"
    )
    sell_rank = _platform_sell_rank(label, kr_compare_rank=rank_n)
    buy_rank = _dd373_buy_rank(label)

    pl_by = _index_by_server(pl, _platform_unit)
    dl_by = _index_by_server(dl, _dd373_unit)
    matched = sorted(set(pl_by) & set(dl_by))

    used_pl = pl
    used_dl = dl
    match_mode = "all"
    best_server = ""
    buy_cum_th = None

    # Global KR reference price (skip world-exchange when possible)
    filtered_sell = [
        u
        for x in pl
        for u in [_platform_unit(x)]
        if u
        and u > 0
        and normalize_server_key(_listing_server(x)) not in _SKIP_SERVER_KEYS
    ]
    sell_units = [u for u in (_platform_unit(x) for x in pl) if u and u > 0]
    global_sell = _server_platform_unit(
        filtered_sell or sell_units, label=label, kr_compare_rank=rank_n
    )

    rows: list[dict[str, Any]] = []

    if matched:
        match_mode = "server"
        used_pl = [row for key in matched for _, row in pl_by[key]]
        used_dl = [row for key in matched for _, row in dl_by[key]]
        sell = (
            nth_sorted_unit(
                [u for key in matched for u, _ in pl_by[key]],
                n=sell_rank,
            )
            if sell_rank is not None
            else None
        )
        if is_ta2:
            buy, buy_cum_th, _ = ta2_dd373_buy_unit(
                used_dl, cum_qty_max=cum_qty_max
            )
        else:
            buy = nth_sorted_unit(
                [u for key in matched for u, _ in dl_by[key]],
                n=buy_rank,
            )

        def _server_ref(key: str) -> float | None:
            return _server_platform_unit(
                [u for u, _ in pl_by[key]],
                label=label,
                kr_compare_rank=rank_n,
            )

        best_key = min(
            matched,
            key=lambda k: _server_ref(k) if _server_ref(k) is not None else float("inf"),
        )
        best_server = best_key
        for key in matched:
            pl_ref = _server_ref(key)
            for unit, row in sorted(dl_by[key], key=lambda t: t[0]):
                brief = _row_brief(row, unit)
                brief["server_key"] = key
                brief["platform_unit"] = pl_ref
                rows.append(brief)
    else:
        sell = global_sell
        dd373_units = [u for u in (_dd373_unit(x) for x in dl) if u and u > 0]
        if is_ta2:
            buy, buy_cum_th, _ = ta2_dd373_buy_unit(
                dl, cum_qty_max=cum_qty_max
            )
        else:
            buy = nth_sorted_unit(dd373_units, n=buy_rank)
        for row in dl:
            unit = _dd373_unit(row)
            if not unit or unit <= 0:
                continue
            key = normalize_server_key(_listing_server(row))
            if key in _SKIP_SERVER_KEYS:
                continue
            brief = _row_brief(row, unit)
            brief["server_key"] = key
            brief["platform_unit"] = global_sell
            rows.append(brief)
        rows.sort(key=lambda r: float(r.get("unit") or 0))

    ratios = []
    for x in used_dl:
        raw = x.get("raw") or {}
        if raw.get("ratio_per_yuan"):
            try:
                ratios.append(float(raw["ratio_per_yuan"]))
            except (TypeError, ValueError):
                pass
    best_ratio = max(ratios) if ratios else None

    min_qty = None
    for x in used_pl:
        q = str(x.get("quantity") or "").strip()
        if q:
            min_qty = q
            break

    # Rough default (no FX): KR / 10000 vs 元/万 — UI overrides with user rate
    profit_pct = None
    if sell and buy:
        norm_sell = sell / 10000.0
        profit_pct = round((norm_sell - buy) / buy * 100, 1)

    region = "韩服"
    if matched:
        region = f"韩服·同区服×{len(matched)}"
        if best_server:
            region = f"韩服·{best_server}"
    if is_ta2:
        region = f"{region}·≥5000万"

    return {
        "label": label,
        "platform": platform,
        "sell_price": sell,
        "sell_display": round(sell / 10000, 4) if sell else None,
        "sell_rank": sell_rank,
        "min_qty": TA2_MIN_QUANTITY if is_ta2 else None,
        "stock": len(used_pl),
        "min_sale": min_qty or "-",
        "profit_pct": profit_pct,
        "buy_price": buy,
        "buy_rank": buy_rank if not is_ta2 else None,
        "buy_mode": "cum_qty" if is_ta2 else "rank",
        "buy_cum_qty_threshold": buy_cum_th,
        "buy_cum_qty_band": band,
        "buy_ratio": best_ratio,
        "dd373_count": len(used_dl),
        "region": region,
        "match_mode": match_mode,
        "matched_servers": matched,
        "best_server": best_server or "",
        "pending_buy": "-",
        "min_buy": "-",
        "buyer": "-",
        "rows": rows,
    }
