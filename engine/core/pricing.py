"""Pricing helpers: filter sellers, decide target unit, floor/ceiling guards."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class PricingDecision:
    action: str  # skip | dry_run | relist
    target: int | None
    p2: int | None
    my_price: int | None
    reason: str
    filtered_count: int
    listings: list[dict[str, Any]]


def _parse_sellers(raw: str) -> set[str]:
    if not raw:
        return set()
    return {s.strip().lower() for s in raw.split(",") if s.strip()}


def _parse_titles(raw: str) -> list[str]:
    """拆分排除标题：支持英文逗号 / 中文逗号。"""
    if not raw:
        return []
    return [
        re.sub(r"\s+", " ", p).strip()
        for p in re.split(r"[,，]", str(raw))
        if re.sub(r"\s+", " ", p).strip()
    ]


def _norm_title(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def title_is_excluded(title: str, exclude_titles: str | list[str] = "") -> bool:
    """标题与任一排除项规范化后相同 → 跳过该单."""
    blocked = (
        exclude_titles
        if isinstance(exclude_titles, list)
        else _parse_titles(exclude_titles)
    )
    if not blocked:
        return False
    t = _norm_title(title)
    if not t:
        return False
    blocked_n = {_norm_title(x) for x in blocked if _norm_title(x)}
    return t in blocked_n


def filter_listings(
    listings: list[dict[str, Any]],
    filter_sellers: str = "",
    exclude_my_name: str = "",
    exclude_titles: str = "",
) -> list[dict[str, Any]]:
    """Exclude configured sellers/titles (and optionally self) then sort by unit price."""
    blocked = _parse_sellers(filter_sellers)
    my = exclude_my_name.strip().lower()
    skip_titles = _parse_titles(exclude_titles)
    out: list[dict[str, Any]] = []
    for item in listings:
        seller = str(item.get("seller", "")).strip().lower()
        if seller and seller in blocked:
            continue
        if my and seller == my:
            continue
        if title_is_excluded(str(item.get("title") or ""), skip_titles):
            continue
        try:
            unit = int(float(item.get("unit_price", 0)))
        except (TypeError, ValueError):
            continue
        if unit <= 0:
            continue
        copy = dict(item)
        copy["unit_price"] = unit
        out.append(copy)
    out.sort(key=lambda x: (x["unit_price"], x.get("total_price", 0)))
    return out


# 塔2改价（单一口径）
# - DD373：同服≥5000万累加；优先>上限，池深不够按步长降至下限；/汇率/0.912×口径
# - 各挂单计算上限区间均比价选源：
#   韩币单价直接比 — DD373反算>韩网第 n → 用DD373；
#   DD373反算<韩网第 n → 用韩网第 n 减10；
#   DD373反算=韩网第 n → 用韩网第 n（不减10）。
#   假单：先滤 100만당 < 阈值（可配置，默认400）再取第 n（可配置，默认4）；
#   若 DD 反算成 100만당 < 阈值 → 不用 DD，跟韩网第 n −10
# - 挂单：一单一单（先单独解隐，再算价改价）
TA2_MIN_QUANTITY = 50_000_000
TA2_CUMULATIVE_QTY_THRESHOLD = 500_000_000  # 优先上限（默认 5亿）
TA2_CUMULATIVE_QTY_MIN = 300_000_000  # 降档下限
TA2_CUMULATIVE_QTY_STEP = 100_000_000  # 降档步长
# UI 可选挂单计算上限（亿）
TA2_CUM_QTY_MAX_YI_OPTIONS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18)
# 假单过滤 + DD 过低判定：均按 100만당 口径（千万价 ÷10）；阈值可配置，0=不过滤
# 韩网展示价 100만당 < 阈值视为假单；DD 反算 100만당 < 阈值则不采用 DD
TA2_KR_MIN_UNIT_PRICE_100MAN = 400
# DD373 反算 < 韩网第 n 时：挂单 = 第 n 低价 − 该值；相等则挂第 n（不减）
TA2_KR_UNDERCUT = 10


def parse_ta2_kr_min_unit_100man(raw: Any) -> int:
    """解析假单过滤阈值（100만당）。空/非法 → 默认 400；0 表示不过滤。"""
    if raw is None or raw == "":
        return int(TA2_KR_MIN_UNIT_PRICE_100MAN)
    try:
        n = int(float(str(raw).strip().replace(",", "")))
    except (TypeError, ValueError):
        return int(TA2_KR_MIN_UNIT_PRICE_100MAN)
    return max(0, n)


def parse_ta2_kr_compare_rank(raw: Any) -> int | None:
    """解析韩网比价档位（1-based）。空/非法 → None（无默认，须自行填写）。"""
    if raw is None or raw == "":
        return None
    try:
        n = int(float(str(raw).strip().replace(",", "")))
    except (TypeError, ValueError):
        return None
    if n < 1:
        return None
    return n


def cheonman_as_100man(cheonman_unit: int | float) -> int:
    """원/1000만 口径 → 100만당 数字（÷10）."""
    try:
        n = int(float(cheonman_unit))
    except (TypeError, ValueError):
        return 0
    if n <= 0:
        return 0
    return max(1, int(round(n / 10)))


def _qty_yi_num(n: int) -> int:
    """500_000_000 → 5."""
    return int(n) // 100_000_000


def _platform_short(platform: str) -> str:
    p = (platform or "").lower()
    if p == "itemmania":
        return "Mania"
    if p == "itembay":
        return "Bay"
    return "平台"


def parse_ta2_cum_qty_max(raw: Any) -> int:
    """解析设置值 → 累计上限绝对值（默认 5亿）.

    接受 ``5`` / ``5억`` / ``500000000``.
    """
    default = TA2_CUMULATIVE_QTY_THRESHOLD
    if raw is None or raw == "":
        return default
    s = str(raw).strip().replace(",", "")
    m = re.search(r"([\d.]+)\s*억", s)
    if m:
        try:
            yi = int(float(m.group(1)))
        except (TypeError, ValueError):
            return default
    else:
        try:
            n = float(s)
        except (TypeError, ValueError):
            return default
        if n >= 100_000_000:
            yi = int(n) // 100_000_000
        else:
            yi = int(n)
    if yi in TA2_CUM_QTY_MAX_YI_OPTIONS or 3 <= yi <= 50:
        return yi * 100_000_000
    return default


def ta2_cum_qty_band_for(max_threshold: int | None = None) -> str:
    """如 ``5~3亿`` / ``10~3亿``."""
    max_th = parse_ta2_cum_qty_max(
        max_threshold if max_threshold is not None else TA2_CUMULATIVE_QTY_THRESHOLD
    )
    return f"{_qty_yi_num(max_th)}~{_qty_yi_num(TA2_CUMULATIVE_QTY_MIN)}亿"


def _above_dd373_skip_reason(
    p1: int,
    gate_reason: str,
    cny: float | None,
    *,
    platform: str = "",
) -> str:
    """非塔2比价未过闸时的统一文案（行情须高于 DD373）."""
    if "未高于 DD373" in (gate_reason or ""):
        if cny is not None:
            return f"行情首价 {p1}（≈{cny:.4f}元）未高于 DD373，不变"
        return f"行情首价 {p1} 未高于 DD373，不变"
    if "缺少汇率" in (gate_reason or ""):
        return (
            f"行情首价 {p1}：请先填写 {_platform_short(platform)} "
            "汇率后再与 DD373 比价"
        )
    if "缺少" in (gate_reason or "") or "无有效" in (gate_reason or ""):
        return f"行情首价 {p1}：{gate_reason}"
    return gate_reason or "未高于 DD373，不变"


def ceil_to_tens(n: int | float) -> int:
    """个位为零，十位进一（已是整十则不变）.

    先去小数再进十：587→590，586.7→590；不能向下取整成 580。
    """
    x = int(float(n))  # 去小数
    if x <= 0:
        return 0
    return ((x + 9) // 10) * 10


def mania_round_price(n: int | float) -> int:
    """Itemmania 写入价：个位为零，十位进一（最低 100）."""
    return max(100, ceil_to_tens(n))


def ta2_unit_from_dd373(
    dd373_unit: float | int | None,
    fx_rate: float | int | None,
    *,
    platform: str = "",
) -> int | None:
    """塔2 DD373 反算目标单价.

    DD373 累计阈值末单价(元/万) / 汇率 / 0.912 × 口径 → 去小数 → 整十进一.
    Itembay / Itemmania 口径 ×1000（원/千万·1000만당）.
    """
    try:
        dd = float(dd373_unit)  # type: ignore[arg-type]
        rate = float(fx_rate)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if dd <= 0 or rate <= 0:
        return None
    from core.compare import KR_NET_FACTOR, kinah_wan_divisor

    scale = kinah_wan_divisor(platform)  # mania/bay 均为 1000
    raw = dd / rate / KR_NET_FACTOR * scale
    n = ceil_to_tens(raw)  # 去小数 → 整十进一
    if (platform or "").lower() == "itemmania":
        n = mania_round_price(n)
    return n if n > 0 else None


def ta2_target_unit(
    *,
    dd373_unit: float | int | None,
    fx_rate: float | int | None,
    platform: str = "",
    cum_qty_max: int | None = None,
) -> tuple[int | None, str]:
    """塔2目标价：(target, how). Bay / Mania 均只用 DD373 反算."""
    band = ta2_cum_qty_band_for(cum_qty_max)
    how = f"DD373累计>{band}/汇率/0.912×口径"
    return ta2_unit_from_dd373(dd373_unit, fx_rate, platform=platform), how


def listing_unit_as_100man(row: dict[str, Any]) -> int:
    """行情展示单价 → 100만당 口径（假单阈值用）.

    三位数 / 明确 100만당 → 原样；四位数 / 千万당 → ÷10。
    """
    try:
        unit = int(float(row.get("unit_price", 0)))
    except (TypeError, ValueError):
        return 0
    if unit <= 0:
        return 0
    raw = row.get("raw") if isinstance(row.get("raw"), dict) else {}
    blob = " ".join(
        str(x)
        for x in (
            row.get("quantity"),
            row.get("title"),
            raw.get("card_text"),
            raw.get("unit_scale"),
        )
        if x
    )
    trade_abs = mania_effective_trade_abs(unit, blob)
    if trade_abs >= 10_000_000:
        return max(1, int(round(unit / 10)))
    return unit


def filter_listings_by_min_unit(
    listings: list[dict[str, Any]],
    min_unit_100man: int,
) -> list[dict[str, Any]]:
    """Keep rows whose 100만당-equivalent unit >= ``min_unit_100man``（滤假单）."""
    if min_unit_100man <= 0:
        return list(listings or [])
    floor = int(min_unit_100man)
    return [
        row
        for row in (listings or [])
        if listing_unit_as_100man(row) >= floor
    ]


def ta2_kr_ref_unit(
    listings: list[dict[str, Any]],
    *,
    filter_sellers: str = "",
    my_name: str = "",
    exclude_titles: str = "",
    platform: str = "",
    rank: int | None = None,
    min_unit_100man: int | None = None,
) -> tuple[int | None, list[dict[str, Any]]]:
    """塔2韩网参考单价：≥5000万池、100만당≥阈值 后最低价起第 n 档 + 过滤后列表.

    排除标题相同的挂单后再取第 n（不足则取过滤后最高档）。
    ``min_unit_100man``：假单过滤阈值，None 用默认，0 不过滤。
    """
    from core.compare import nth_sorted_unit

    n = int(rank) if rank is not None else 0
    floor = (
        int(TA2_KR_MIN_UNIT_PRICE_100MAN)
        if min_unit_100man is None
        else max(0, int(min_unit_100man))
    )
    competitors = filter_listings(
        listings,
        filter_sellers=filter_sellers,
        exclude_my_name=my_name,
        exclude_titles=exclude_titles,
    )
    competitors = filter_listings_by_min_qty(
        competitors, TA2_MIN_QUANTITY, platform=platform
    )
    competitors = filter_listings_by_min_unit(competitors, floor)
    if n < 1:
        return None, competitors
    if not competitors:
        return None, competitors
    units = [int(c["unit_price"]) for c in competitors]
    pref = nth_sorted_unit(units, n=n)
    if pref is None:
        return None, competitors
    return int(pref), competitors


def ta2_pick_vs_kr(
    *,
    dd373_target: int,
    kr_ref: int,
    platform: str = "",
    how_dd373: str = "",
    min_unit_100man: int | None = None,
    rank: int | None = None,
) -> tuple[int, str]:
    """比价选源：韩币单价直接比。

    - DD 反算成 100만당 < 阈值 → 不用 DD，挂韩网第 n −10
    - 否则：DD反算 > 韩网第 n → 用 DD；
      DD反算 < 韩网第 n → 挂第 n −10；
      DD反算 = 韩网第 n → 挂第 n（不减10）
    ``min_unit_100man``：阈值，None 用默认，0 不强制跟韩网。
    ``rank``：韩网第几低价，必须 ≥1。
    """
    if rank is None or int(rank) < 1:
        raise ValueError("请填写比价第几（≥1）")
    rank = max(1, int(rank))
    under = int(TA2_KR_UNDERCUT)
    floor_100 = (
        int(TA2_KR_MIN_UNIT_PRICE_100MAN)
        if min_unit_100man is None
        else max(0, int(min_unit_100man))
    )
    base = how_dd373 or "DD373反算"
    dd_t = int(dd373_target)
    kr_t = int(kr_ref)
    if (platform or "").lower() == "itemmania":
        kr_t = mania_round_price(kr_t)
    dd_100 = cheonman_as_100man(dd_t)
    force_kr = floor_100 > 0 and dd_100 < floor_100

    def _hang_kr(note: str, *, undercut: int | None = None) -> tuple[int, str]:
        cut = under if undercut is None else int(undercut)
        hang = max(1, kr_t - cut)
        if (platform or "").lower() == "itemmania":
            hang = mania_round_price(hang)
        return hang, note.format(hang=hang)

    if force_kr:
        return _hang_kr(
            f"DD换算{dd_100}<{floor_100}(100만)·韩网第{rank}-{under}={{hang}}"
        )
    if dd_t > kr_t:
        return dd_t, f"{base}·选DD373({dd_t}>{kr_t}第{rank})"
    if dd_t == kr_t:
        return _hang_kr(
            f"韩网第{rank}低价 {{hang}}·选韩网(与DD373反算{dd_t}相等，不-{under})",
            undercut=0,
        )
    return _hang_kr(
        f"韩网第{rank}低价 {kr_t}-{under}={{hang}}·选韩网(<DD373反算{dd_t})"
    )


def parse_cn_quantity(text: str) -> int:
    """Parse DD373 quantity text: 7100万 / 10000万(=1亿) / 1.5亿.

    Keep spaces so stock ``1`` + ``10000万`` is not glued into ``110000万``.
    Prefer package totals (``10000万基纳=247.53元``); ignore unit-rate lines
    like ``1万基纳=0.0248元`` / ``1元=40.3991万基纳``.
    """
    t = (text or "").replace(",", "").strip()
    if not t:
        return 0
    if "~" in t or "～" in t or re.search(r"[~\-–—]", t):
        t = re.split(r"[~\-–—～]", t, maxsplit=1)[0].strip()

    m = re.search(r"([\d.]+)\s*亿", t)
    if m:
        return int(float(m.group(1)) * 100_000_000)

    # Package total: N万…=M元 — take the largest N (10000万 = 1亿)
    pkg = [
        int(float(m.group(1)) * 10_000)
        for m in re.finditer(r"([\d.]+)\s*万[^=]{0,12}=\s*[\d.]+\s*元", t)
        if float(m.group(1)) > 1  # skip unit-rate 「1万…=」
    ]
    if pkg:
        return max(pkg)

    # Strip ratio snippets, then first remaining N万
    cleaned = re.sub(r"1\s*元\s*=\s*[\d.]+\s*万", " ", t)
    cleaned = re.sub(r"1\s*万[^=]*=\s*[\d.]+\s*元", " ", cleaned)
    m = re.search(r"([\d.]+)\s*万", cleaned)
    if m:
        return int(float(m.group(1)) * 10_000)

    digits = re.sub(r"[^\d]", "", t)
    return int(digits) if digits else 0


def listing_stock(row: dict[str, Any] | None) -> int:
    """DD373 库存份数（可买几份同规格）；默认 1.

    来源：``raw.number`` / ``raw.stock``，或文案 ``库存：2``.
    """
    if not isinstance(row, dict):
        return 1
    raw = row.get("raw") if isinstance(row.get("raw"), dict) else {}
    for key in ("number", "stock", "库存"):
        v = raw.get(key) if isinstance(raw, dict) else None
        if v is None and key in row:
            v = row.get(key)
        if v is None:
            continue
        try:
            n = int(float(str(v).strip()))
        except (TypeError, ValueError):
            continue
        if n > 0:
            return n
    blob = " ".join(
        str(x)
        for x in (
            raw.get("full_text") if isinstance(raw, dict) else "",
            raw.get("card_text") if isinstance(raw, dict) else "",
            row.get("title"),
            row.get("quantity"),
        )
        if x
    )
    m = re.search(r"库存\s*[:：]?\s*(\d+)", blob)
    if m:
        try:
            n = int(m.group(1))
            if n > 0:
                return n
        except ValueError:
            pass
    return 1


def listing_quantity(row: dict[str, Any], *, platform: str = "") -> int:
    """Best-effort quantity from a market row (KR hangul or DD373 万/亿).

    DD373：单份数量 × 库存份数（如 10000万 × 库存2 = 2亿）.
    """
    qty = str(row.get("quantity") or "").strip()
    title = str(row.get("title") or "").strip()
    raw = row.get("raw") if isinstance(row.get("raw"), dict) else {}
    extra = str(raw.get("full_text") or raw.get("card_text") or "")
    if (platform or "").lower() == "dd373":
        # Prefer title/qty (含 10000万=1亿)；full_text 易混入单价换算
        base = 0
        for src in (title, qty):
            if src and re.search(r"[万亿]", src):
                v = parse_cn_quantity(src)
                if v > 0:
                    base = v
                    break
        if base <= 0:
            base = parse_cn_quantity(" ".join(x for x in (qty, title, extra) if x))
        if base <= 0:
            return 0
        stock = listing_stock(row)
        return base * max(1, stock)
    blob = " ".join(x for x in (qty, title, extra) if x)
    return parse_quantity(blob or qty or title)


def filter_listings_by_min_qty(
    listings: list[dict[str, Any]],
    min_qty: int,
    *,
    platform: str = "",
) -> list[dict[str, Any]]:
    """Keep rows whose parsed quantity meets ``min_qty`` (range uses min segment)."""
    if min_qty <= 0:
        return list(listings or [])
    out: list[dict[str, Any]] = []
    for row in listings or []:
        if listing_quantity(row, platform=platform) >= min_qty:
            out.append(row)
    return out


def parse_quantity(text: str) -> int:
    """Parse KR quantity text: 2,382 / 87만 / 1억."""
    t = (text or "").replace(",", "").replace(" ", "").strip()
    # Range → use first (min) segment for rough size; unit-price orders ignore this
    if "~" in t or "～" in t or re.search(r"[~\-–—]", t):
        t = re.split(r"[~\-–—～]", t, maxsplit=1)[0].strip()
    if not t:
        return 0
    m = re.search(r"([\d.]+)\s*억", t)
    if m:
        return int(float(m.group(1)) * 100_000_000)
    m = re.search(r"([\d.]+)\s*만", t)
    if m:
        return int(float(m.group(1)) * 10_000)
    m = re.search(r"([\d.]+)\s*천", t)
    if m:
        return int(float(m.group(1)) * 1_000)
    digits = re.sub(r"[^\d]", "", t)
    return int(digits) if digits else 0


# ---------------------------------------------------------------------------
# KR quantity / title interval helpers
# ``안전저렴키나~1억~5억~200%안전거래`` 中间槽 = 数量区间
# ---------------------------------------------------------------------------

def split_quantity_range(text: str) -> tuple[str, str]:
    """Split ``1억~10억`` / ``1억 ～ 10억`` into (min, max) display texts."""
    t = (text or "").replace(",", "").strip()
    if not t:
        return "", ""
    parts = re.split(r"\s*[~\-–—～]\s*", t, maxsplit=1)
    if len(parts) == 1:
        q = parts[0].strip()
        return q, q
    return parts[0].strip(), parts[1].strip()


def parse_kr_qty_abs(text: str) -> int:
    """Parse KR quantity to absolute: ``1억`` / ``5,000만`` / ``2조``."""
    t = (text or "").replace(",", "").replace(" ", "").strip()
    if not t:
        return 0
    m = re.search(r"([\d.]+)\s*조", t)
    if m:
        return int(float(m.group(1)) * 1_000_000_000_000)
    m = re.search(r"([\d.]+)\s*억", t)
    if m:
        return int(float(m.group(1)) * 100_000_000)
    m = re.search(r"([\d.]+)\s*만", t)
    if m:
        return int(float(m.group(1)) * 10_000)
    digits = re.sub(r"[^\d]", "", t)
    return int(digits) if digits else 0


def qty_range_abs(text: str) -> tuple[int, int]:
    """Return (min_abs, max_abs) for ``1억~5억`` / single qty."""
    lo, hi = split_quantity_range(text)
    a, b = parse_kr_qty_abs(lo), parse_kr_qty_abs(hi)
    if a and not b:
        b = a
    if b and not a:
        a = b
    return a, b


def qty_has_range(text: str) -> bool:
    """True if text contains a min~max separator."""
    t = text or ""
    return "~" in t or "～" in t


def qty_range_valid(text: str) -> bool:
    """True if text has a range and min_abs <= max_abs."""
    if not qty_has_range(text):
        return False
    lo, hi = qty_range_abs(text)
    return lo > 0 and hi > 0 and lo <= hi


def qty_needs_sync_to_title(
    page_qty: str,
    title_iv: str,
    *,
    incomplete: bool = False,
) -> bool:
    """页面数量是否应改写成标题区间（缺/乱序/绝对值不一致）."""
    if not title_iv or not qty_has_range(title_iv):
        return False
    want_lo, want_hi = qty_range_abs(title_iv)
    if want_lo <= 0 or want_hi < want_lo:
        return False
    if incomplete or not page_qty or not qty_has_range(page_qty):
        return True
    cur_lo, cur_hi = qty_range_abs(page_qty)
    return (
        cur_lo <= 0
        or cur_hi <= 0
        or cur_lo > cur_hi
        or cur_lo != want_lo
        or cur_hi != want_hi
    )


_KR_QTY_SLOT = re.compile(r"^[\d,.]+[만억조]$")
_KR_QTY_TOKEN = re.compile(r"[\d,.]+\s*[만억조]")
# 两端必须带单位，避免 ``1억~200%`` 误判为区间
_TITLE_QTY_RANGE = re.compile(
    r"([\d,.]+\s*[만억조])\s*[~\-–—～]\s*([\d,.]+\s*[만억조])"
)
_DEFAULT_TITLE_QTY_RANGE = re.compile(
    r"^([\d,.]+\s*[만억조])\s*[~\-–—～]\s*([\d,.]+\s*[만억조])"
    r"(\s*게임머니\s*팝니다\.?.*)$",
    re.I,
)
_DEFAULT_TITLE_QTY_SINGLE = re.compile(
    r"^([\d,.]+\s*[만억조])(\s*게임머니\s*팝니다\.?.*)$",
    re.I,
)


def extract_title_qty_interval(title: str) -> str:
    """从标题取出数量区间槽 ``1억~5억``.

    ``안전저렴키나~1억~5억~200%안전거래`` → ``1억~5억``
    ``1억 ~ 5억 게임머니 팝니다.`` → ``1억~5억``
    """
    t = (title or "").strip()
    if not t:
        return ""
    parts = [p.strip() for p in t.split("~")]
    if len(parts) >= 4:
        lo, hi = parts[1], parts[2]
        if lo and hi and _KR_QTY_SLOT.match(lo) and _KR_QTY_SLOT.match(hi):
            return f"{lo}~{hi}"
    m = _TITLE_QTY_RANGE.search(t)
    if not m:
        return ""
    lo = re.sub(r"\s+", "", m.group(1))
    hi = re.sub(r"\s+", "", m.group(2))
    return f"{lo}~{hi}" if lo and hi else ""


def title_qty_interval_empty(title: str) -> bool:
    """自定义标题区间槽为空：``prefix~~suffix``."""
    t = (title or "").strip()
    if not t:
        return False
    if re.search(r"~[\s]*~", t):
        return True
    parts = t.split("~")
    if len(parts) >= 4:
        lo, hi = parts[1].strip(), parts[2].strip()
        if not lo or not hi:
            return True
        if not _KR_QTY_SLOT.match(lo) or not _KR_QTY_SLOT.match(hi):
            return True
    return False


def title_qty_interval_incomplete(title: str) -> bool:
    """标题无完整 min~max（单边 / 缺槽 / 默认单数量）."""
    t = (title or "").strip()
    if not t or extract_title_qty_interval(t):
        return False
    if title_qty_interval_empty(t) or _DEFAULT_TITLE_QTY_SINGLE.match(t):
        return True
    parts = [p.strip() for p in t.split("~")]
    if len(parts) == 2:
        return True
    if len(parts) == 3:
        mid = parts[1]
        return (not mid) or bool(
            _KR_QTY_SLOT.match(mid) or _KR_QTY_TOKEN.search(mid)
        )
    return False


def fill_title_qty_interval(
    title: str,
    qty_min: str,
    qty_max: str,
) -> str:
    """把标题数量区间改写成 ``qty_min~qty_max``（完整/空/不足一律对齐）.

    自定义 ``안전저렴키나~1억~5억~200%…`` / ``~~`` / ``~1억~``
    默认 ``1억 ~ 5억 게임머니…`` / ``1억 게임머니…``
    """
    t = (title or "").strip()
    if not t:
        return t
    lo = (qty_min or "").strip() or (qty_max or "").strip() or "1억"
    hi = (qty_max or "").strip() or lo
    slot = f"{lo}~{hi}"

    if re.search(r"~[\s]*~", t):
        return re.sub(r"~[\s]*~", f"~{slot}~", t, count=1)

    # 默认标题优先，避免 ``1억 ~ 5억 게임머니`` 被按两段自定义模板误插
    dm = _DEFAULT_TITLE_QTY_RANGE.match(t)
    if dm:
        return f"{lo} ~ {hi}{dm.group(3)}"
    sm = _DEFAULT_TITLE_QTY_SINGLE.match(t)
    if sm:
        return f"{lo} ~ {hi}{sm.group(2)}"

    parts = t.split("~")
    if len(parts) >= 4:
        mid_lo, mid_hi = parts[1].strip(), parts[2].strip()
        writable = (
            (not mid_lo and not mid_hi)
            or (
                bool(_KR_QTY_SLOT.match(mid_lo or ""))
                and bool(_KR_QTY_SLOT.match(mid_hi or ""))
            )
            or title_qty_interval_empty(t)
        )
        if writable:
            parts[1], parts[2] = lo, hi
            return "~".join(parts)

    if len(parts) == 3:
        mid = parts[1].strip()
        if not mid or _KR_QTY_SLOT.match(mid) or _KR_QTY_TOKEN.search(mid):
            return f"{parts[0]}~{slot}~{parts[2]}"

    if len(parts) == 2:
        return f"{parts[0]}~{slot}~{parts[1]}"

    if _TITLE_QTY_RANGE.search(t):
        return _TITLE_QTY_RANGE.sub(slot, t, count=1)

    if _KR_QTY_TOKEN.search(t) and not extract_title_qty_interval(t):
        return _KR_QTY_TOKEN.sub(slot, t, count=1)

    return t


def resolve_qty_from_title(
    qty: str,
    title: str,
    *,
    card_text: str = "",
    use_title_range: bool = True,
) -> str:
    """数量缺/不足/无效时，用标题 ``1억~5억`` 槽补全.

    ``use_title_range=False``：保留单边数量（``수량 : N`` 总价单）.
    """
    q = (qty or "").strip()
    title_iv = extract_title_qty_interval(title) or extract_title_qty_interval(
        card_text
    )
    if not title_iv:
        if not q:
            tm = re.search(
                r"([\d,.]+\s*[만억천]?)\s*게임머니",
                f"{title} {card_text}",
            )
            if tm:
                return tm.group(1).replace(" ", "")
        return q
    if use_title_range and (
        not q or not qty_has_range(q) or not qty_range_valid(q)
    ):
        return title_iv
    return q


def kinah_unit_base(platform: str = "") -> int:
    """行情单价口径对应的基纳数量.

    Itembay / Itemmania: 원/千万·1000만 (10_000_000)
    （Mania 挂单现多为 1,000만당，与 Bay 千万同口径）
    """
    return 10_000_000


def mania_trade_unit_abs(text: str) -> int:
    """从文案识别分割单位绝对值：100만=1e6，1000만/천만=1e7；默认千万."""
    t = str(text or "")
    if re.search(r"1,?000\s*만\s*당|천만\s*당|\(\s*천만", t):
        return 10_000_000
    if re.search(r"100\s*만\s*당|\(\s*100만", t):
        return 1_000_000
    return 10_000_000


def mania_unit_price_digits_abs(price: int | float) -> int | None:
    """按单价位数匹配당位口径.

    百万单价三位数（100–999）→ 100만
    千万单价四位数（1000–9999）→ 1000만
    其余无法判断则返回 None。
    """
    try:
        p = int(float(price))
    except (TypeError, ValueError):
        return None
    if 100 <= p <= 999:
        return 1_000_000
    if 1000 <= p <= 9999:
        return 10_000_000
    return None


def mania_effective_trade_abs(
    price: int | float,
    text: str = "",
) -> int:
    """综合位数与文案：位数优先（修 1,000만당+三位数错挂）."""
    dig = mania_unit_price_digits_abs(price)
    if dig is not None:
        return dig
    return mania_trade_unit_abs(text)


def to_mania_cheonman_unit(price: int | float, *, from_abs: int) -> int:
    """任意당位单价 → 원/1000만(천만) 口径."""
    try:
        p = int(float(price))
    except (TypeError, ValueError):
        return 0
    if p <= 0:
        return 0
    base = 10_000_000
    fa = int(from_abs or base)
    if fa <= 0:
        fa = base
    if fa == base:
        return p
    return max(1, int(round(p * (base / fa))))


def mania_write_unit_price(cheonman_unit: int, *, page_trade_abs: int) -> int:
    """千万口径目标价 → 写入页面「N만당」字段的数字."""
    try:
        u = int(cheonman_unit)
    except (TypeError, ValueError):
        return 0
    if u <= 0:
        return 0
    pa = int(page_trade_abs or 10_000_000)
    if pa <= 0:
        pa = 10_000_000
    if pa == 10_000_000:
        return u
    # 页面仍是 100만당：千万价 ÷10
    return max(1, int(round(u * (pa / 10_000_000))))


def is_fixed_qty_order(order: dict[str, Any] | None) -> bool:
    """「수량 : N」且无区间 → 固定数量总价单（如 [수량 : 5억] 50,000원）.

    标题含 ``~1억~5억~`` 或 bracket ``[1억~5억]`` 时仍是分单单价。
    交易中列表可能临时显示 ``[수량 : 5억]``（买家买了 5 亿），不能据此判总价单。
    """
    if not order:
        return False
    raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
    blob = " ".join(
        str(x)
        for x in (
            order.get("quantity"),
            order.get("title"),
            raw.get("quantity"),
            raw.get("card_text"),
            raw.get("title"),
        )
        if x
    )
    if not re.search(r"수량\s*[:：]", blob):
        return False

    title = str(order.get("title") or raw.get("title") or "")
    if extract_title_qty_interval(title):
        return False

    qty = str(order.get("quantity") or raw.get("quantity") or "").strip()
    if qty_has_range(qty):
        return False

    for m in re.finditer(r"\[([^\]]+)\]", blob):
        inner = m.group(1)
        if re.search(r"[~～]", inner) and not re.search(r"수량\s*[:：]", inner):
            return False

    if re.search(r"100\s*만\s*당|1,?000\s*만\s*당|천만\s*당", blob):
        return False

    return True


def is_unit_price_order(order: dict[str, Any] | None) -> bool:
    """Itemmania：有区间/100만당 → 改单价；无区间 → 改总价.

    区间信号优先于 price_mode（避免误标 total 后仍按总价写）.
    """
    if not order:
        return False
    raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
    blob = " ".join(
        str(x)
        for x in (
            order.get("title"),
            order.get("quantity"),
            order.get("status"),
            raw.get("card_text"),
            raw.get("title"),
            raw.get("quantity"),
            raw.get("price_mode"),
        )
        if x
    )
    qty_only = " ".join(
        str(x)
        for x in (order.get("quantity"), raw.get("quantity"))
        if x
    )
    # 「수량 : N」固定数量 → 总价（勿被整卡/邻近 만당 或误标 price_mode 带偏）
    if is_fixed_qty_order(order):
        return False
    # 强信号：100만당·천만당(1000만당) 单价展示
    if re.search(r"100\s*만\s*당|1,?000\s*만\s*당|천만\s*당", blob):
        return True
    # 数量段含区间（勿因标题里的符号误判）
    if re.search(r"[~\-–—～]", qty_only) and re.search(
        r"[\d,.]+.*[만억]", qty_only
    ):
        return True
    if re.search(r"[\d,.]+\s*[만억]\s*[~\-–—]\s*[\d,.]+\s*[만억]", blob):
        return True
    mode = str(raw.get("price_mode") or order.get("price_mode") or "").lower()
    if mode in ("unit", "split", "분할", "per_100man"):
        return True
    if mode in ("total", "일반", "fixed"):
        return False
    return False


def hang_display_to_cheonman(
    display: int | float,
    order: dict[str, Any] | None,
    *,
    platform: str = "",
) -> int:
    """挂单表格手动填写的展示单价 → 引擎改价用的 원/1000만 口径."""
    try:
        p = int(float(display))
    except (TypeError, ValueError):
        return 0
    if p <= 0 or not order:
        return 0
    plat = (platform or "").lower()
    if plat == "itemmania" and is_unit_price_order(order):
        raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
        blob = " ".join(
            str(x)
            for x in (
                order.get("quantity"),
                order.get("title"),
                raw.get("card_text"),
                raw.get("unit_scale"),
            )
            if x
        )
        return to_mania_cheonman_unit(
            p, from_abs=mania_effective_trade_abs(p, blob)
        )
    return p


def _mania_list_unit_unreliable(order: dict[str, Any], u: int, blob: str) -> bool:
    """区间单列表价无 ``만당`` 且数字过大 → 多为交易中成交额，不能当单价."""
    if u <= 0:
        return True
    title = str(order.get("title") or "")
    raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
    if not extract_title_qty_interval(title) and not is_unit_price_order(order):
        return False
    if re.search(r"100\s*만\s*당|1,?000\s*만\s*당|천만\s*당", blob):
        return False
    st = str(order.get("status") or raw.get("status") or "")
    if u >= 15000 or ("거래" in st and "중" in st.replace(" ", "")):
        return True
    return False


def hang_unit_from_order(
    order: dict[str, Any] | None,
    *,
    label: str = "",
    platform: str = "",
) -> int | None:
    """挂单列表「价格」→ 折算行情同口径单价.

    sol: 总价 ÷ 数量(钻)
    Itembay 基纳: 원/千万 → 总价 ÷ (数量/千万)
    Itemmania 基纳:
      - 일반(无区间): 总价 ÷ (数量/1000만)
      - 분할(有区间 / 100만당·1000만당): 列表价折算到 원/1000만
    """
    if not order:
        return None
    try:
        total = int(
            float(order.get("total_price") or order.get("unit_price") or 0)
        )
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    raw = order.get("raw") if isinstance(order.get("raw"), dict) else {}
    title = str(order.get("title") or raw.get("title") or "")
    title_iv = extract_title_qty_interval(title)
    blob = " ".join(
        str(x)
        for x in (
            order.get("quantity"),
            title,
            raw.get("card_text"),
            raw.get("unit_scale"),
        )
        if x
    )
    # Itemmania 区间单：只读「N만당」单价；禁止用 total÷数量（交易中列表会显示成交额）
    if (platform or "").lower() == "itemmania" and (
        is_unit_price_order(order) or title_iv
    ):
        try:
            u = int(float(order.get("unit_price") or 0))
        except (TypeError, ValueError):
            u = 0
        if u <= 0:
            u = total
        if _mania_list_unit_unreliable(order, u, blob):
            return None
        return to_mania_cheonman_unit(
            u, from_abs=mania_effective_trade_abs(u, blob)
        )
    if (platform or "").lower() == "itemmania" and title_iv:
        return None
    qty = parse_quantity(str(order.get("quantity") or ""))
    if qty <= 1:
        return total
    if (label or "").lower() == "sol":
        return max(1, total // qty)
    base = kinah_unit_base(platform)
    buckets = qty // base
    if buckets > 0:
        return max(1, total // buckets)
    return max(1, int(round(total * base / qty)))


def total_from_unit_qty(
    unit: int,
    qty_text: str,
    *,
    label: str = "",
    platform: str = "",
) -> int:
    """目标单价 × 数量 → 写入编辑页的总价.

    sol: 单价(원/钻) × 钻数
    Itembay: 单价(원/千万) × (数量÷千万)
    Itemmania: 单价(원/1000만) × (数量÷1000만)  —— 1억 = 10 × 1000만
    """
    unit = max(1, int(unit))
    qty = parse_quantity(qty_text)
    if qty <= 0:
        return unit
    if (label or "").lower() == "sol":
        return unit * qty
    base = kinah_unit_base(platform)
    buckets = qty // base
    if buckets > 0:
        return unit * buckets
    return max(1, int(round(unit * qty / base)))


def find_my_listing(
    listings: list[dict[str, Any]], my_name: str
) -> dict[str, Any] | None:
    if not my_name:
        return None
    name = my_name.strip().lower()
    mine = [
        x
        for x in listings
        if str(x.get("seller", "")).strip().lower() == name
    ]
    if not mine:
        return None
    mine.sort(key=lambda x: int(float(x.get("unit_price", 0))))
    return mine[0]


def decide_price(
    listings: list[dict[str, Any]],
    *,
    filter_sellers: str = "",
    my_name: str = "",
    exclude_titles: str = "",
    undercut: int = 0,
    price_floor: float | None = None,
    price_ceiling: float | None = None,
    dry_run: bool = True,
    live_trade: bool = False,
    dd373_unit: float | None = None,
    fx_rate: float | None = None,
    label: str = "",
    platform: str = "",
    require_above_dd373: bool = True,
    hang_mode: bool = False,
    my_price_override: int | None = None,
    cum_qty_max: int | None = None,
    min_unit_100man: int | None = None,
    kr_compare_rank: int | None = None,
) -> PricingDecision:
    """
    非塔2：跟第二价 P2；``require_above_dd373`` 时行情首价须 > DD373。
    塔2：DD373 反算后与韩网第 n 比价选源。

    hang_mode: 按挂单改价，不要求市场里出现「我的名字」。
    my_price_override: 挂单折算单价，用于「已是目标价」判断。
    undercut: 保留参数但忽略。
    cum_qty_max: 塔2累计取价优先上限（绝对值）.
    min_unit_100man: 假单过滤阈值（100만당），None 用默认，0 不过滤。
    kr_compare_rank: 韩网第几低价比价，未填则无法比价选源。
    """
    is_ta2 = (label or "") == "塔2"
    floor_100 = (
        int(TA2_KR_MIN_UNIT_PRICE_100MAN)
        if min_unit_100man is None
        else max(0, int(min_unit_100man))
    )
    kr_rank = (
        max(1, int(kr_compare_rank))
        if kr_compare_rank is not None and int(kr_compare_rank) >= 1
        else None
    )
    my_listing = find_my_listing(listings, my_name)
    if my_price_override is not None:
        try:
            my_price = int(my_price_override)
        except (TypeError, ValueError):
            my_price = None
    else:
        my_price = int(float(my_listing["unit_price"])) if my_listing else None

    if is_ta2:
        target, how = ta2_target_unit(
            dd373_unit=dd373_unit,
            fx_rate=fx_rate,
            platform=platform,
            cum_qty_max=cum_qty_max,
        )
        empty: list[dict[str, Any]] = []
        if target is None:
            return PricingDecision(
                action="skip",
                target=None,
                p2=None,
                my_price=my_price,
                reason=(
                    f"塔2改价需 DD373 单价与 {_platform_short(platform)} 汇率"
                ),
                filtered_count=0,
                listings=empty,
            )
        competitors = empty
        p2 = None
        # 比价选源：韩币直接比 — DD>第n用DD；DD=第n挂第n不减10；DD<第n用第n−10
        if kr_rank is None:
            return PricingDecision(
                action="skip",
                target=target,
                p2=None,
                my_price=my_price,
                reason="请填写「比价第几」后再与韩网比价",
                filtered_count=0,
                listings=empty,
            )
        p_ref, competitors = ta2_kr_ref_unit(
            listings,
            filter_sellers=filter_sellers,
            my_name=my_name,
            exclude_titles=exclude_titles,
            platform=platform,
            rank=kr_rank,
            min_unit_100man=floor_100,
        )
        if p_ref is None:
            return PricingDecision(
                action="skip",
                target=target,
                p2=None,
                my_price=my_price,
                reason=(
                    "塔2须韩站比价，当前无有效行情"
                ),
                filtered_count=len(competitors),
                listings=competitors,
            )
        target, how = ta2_pick_vs_kr(
            dd373_target=int(target),
            kr_ref=p_ref,
            platform=platform,
            how_dd373=how,
            min_unit_100man=floor_100,
            rank=kr_rank,
        )
    else:
        competitors = filter_listings(
            listings,
            filter_sellers=filter_sellers,
            exclude_my_name=my_name,
            exclude_titles=exclude_titles,
        )
        p1 = 0
        p2 = None
        if competitors:
            p1 = int(competitors[0]["unit_price"])
            p2 = (
                competitors[0]["unit_price"]
                if len(competitors) == 1
                else competitors[1]["unit_price"]
            )
        how = "跟第二价 P2"
        if not competitors:
            return PricingDecision(
                action="skip",
                target=None,
                p2=None,
                my_price=my_price,
                reason="过滤后无有效挂单",
                filtered_count=0,
                listings=competitors,
            )
        target = max(1, int(p2 or 0))
        if (platform or "").lower() == "itemmania":
            target = mania_round_price(target)

        if require_above_dd373:
            from core.compare import target_above_dd373

            ok, cny, gate_reason = target_above_dd373(
                p1, dd373_unit, fx_rate, label=label, platform=platform
            )
            if not ok:
                return PricingDecision(
                    action="skip",
                    target=target,
                    p2=p2,
                    my_price=my_price,
                    reason=_above_dd373_skip_reason(
                        p1, gate_reason or "", cny, platform=platform
                    ),
                    filtered_count=len(competitors),
                    listings=competitors,
                )

    if price_floor is not None and target < float(price_floor):
        return PricingDecision(
            action="skip",
            target=target,
            p2=p2,
            my_price=my_price,
            reason=f"目标价 {target} 低于下限 {price_floor}",
            filtered_count=len(competitors),
            listings=competitors,
        )

    if price_ceiling is not None and target > float(price_ceiling):
        return PricingDecision(
            action="skip",
            target=target,
            p2=p2,
            my_price=my_price,
            reason=f"目标价 {target} 高于上限 {price_ceiling}",
            filtered_count=len(competitors),
            listings=competitors,
        )

    if my_price is not None and my_price == target:
        return PricingDecision(
            action="skip",
            target=target,
            p2=p2,
            my_price=my_price,
            reason=f"已是目标价 {target}，无需改价",
            filtered_count=len(competitors),
            listings=competitors,
        )

    # 挂单模式：直接可对已知挂单改价，不依赖市场里搜到自己
    if hang_mode:
        if dry_run or not live_trade:
            return PricingDecision(
                action="dry_run",
                target=target,
                p2=p2,
                my_price=my_price,
                reason=f"Dry-run: 挂单将改价 → {target}（{how}）",
                filtered_count=len(competitors),
                listings=competitors,
            )
        return PricingDecision(
            action="relist",
            target=target,
            p2=p2,
            my_price=my_price,
            reason=f"挂单实盘改价 → {target}（{how}）",
            filtered_count=len(competitors),
            listings=competitors,
        )

    if not my_name:
        return PricingDecision(
            action="skip",
            target=target,
            p2=p2,
            my_price=None,
            reason="未设置「我的名字」，仅计算目标价",
            filtered_count=len(competitors),
            listings=competitors,
        )

    if my_listing is None:
        return PricingDecision(
            action="skip",
            target=target,
            p2=p2,
            my_price=None,
            reason="市场中未找到自己的挂单",
            filtered_count=len(competitors),
            listings=competitors,
        )

    if dry_run or not live_trade:
        return PricingDecision(
            action="dry_run",
            target=target,
            p2=p2,
            my_price=my_price,
            reason=f"Dry-run: 将改价 {my_price} → {target}（{how}）",
            filtered_count=len(competitors),
            listings=competitors,
        )

    return PricingDecision(
        action="relist",
        target=target,
        p2=p2,
        my_price=my_price,
        reason=f"实盘改价 {my_price} → {target}（{how}）",
        filtered_count=len(competitors),
        listings=competitors,
    )


def market_summary(listings: list[dict[str, Any]]) -> dict[str, Any]:
    if not listings:
        return {"sell_price": None, "stock": 0, "buy_price": None, "profit_pct": None}
    prices = []
    for x in listings:
        try:
            prices.append(int(float(x.get("unit_price", 0))))
        except (TypeError, ValueError):
            pass
    prices = [p for p in prices if p > 0]
    if not prices:
        return {"sell_price": None, "stock": 0, "buy_price": None, "profit_pct": None}
    sell = min(prices)
    # Placeholder buy side — UI shows sell as market low
    return {
        "sell_price": sell,
        "stock": len(listings),
        "buy_price": sell,
        "profit_pct": None,
    }
