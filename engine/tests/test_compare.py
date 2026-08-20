"""Tests for DD373 compare builder + server matching."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.compare import (
    build_compare,
    dd373_job_id_for_label,
    normalize_server_key,
    nth_sorted_unit,
    ta2_unit_by_cumulative_qty,
)


def test_dd373_job_map():
    assert dd373_job_id_for_label("塔2") == "dd373-ta2"
    assert dd373_job_id_for_label("天堂经典") == "dd373-lineage"
    assert dd373_job_id_for_label("sol") == "dd373-sol"


def test_normalize_server_key():
    assert normalize_server_key("지켈[마족]") == "지켈"
    assert normalize_server_key("루터스[천족]") == "루터스"
    assert normalize_server_key("지켈(마족)") == "지켈"
    assert normalize_server_key("월드거래소[천족]") == "월드거래소"
    assert normalize_server_key("魔族（韩服）/지켈吉凱爾 魔2") == "지켈"
    assert normalize_server_key("天族（韩服）/루터스路特斯 天12") == "루터스"
    assert normalize_server_key("天族（韩服）/希埃爾 天1") == "시엘"
    assert normalize_server_key("韩服/泰坦女神瑞亞") == "로엔그린"
    assert normalize_server_key("韩服/戰神馬爾斯") == "케레니스"
    assert normalize_server_key("칼테온2") == "칼테온2"
    assert (
        normalize_server_key("칼테온（卡尔特昂）/칼테온（卡尔特昂）2") == "칼테온2"
    )
    assert normalize_server_key("레지나（雷吉纳）/레지나1") == "레지나1"


def test_ta2_unit_by_cumulative_qty():
    rows = [
        {"quantity": "1亿", "raw": {"unit_per_wan": "0.0248"}},
        {"quantity": "1.2亿", "raw": {"unit_per_wan": "0.021"}},
        {"quantity": "1.5亿", "raw": {"unit_per_wan": "0.022"}},
        {"quantity": "2亿", "raw": {"unit_per_wan": "0.023"}},
        {"quantity": "3亿", "raw": {"unit_per_wan": "0.024"}},
        {"quantity": "5亿", "raw": {"unit_per_wan": "0.025"}},
        {"quantity": "3亿", "raw": {"unit_per_wan": "0.026"}},
    ]
    # 按单价升序累加：1.2+1.5+2=4.7；+3→7.7>5 → 首次越过 0.024
    assert ta2_unit_by_cumulative_qty(rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])) == 0.024


def test_ta2_unit_by_cumulative_qty_last_after_threshold():
    rows = [
        {"quantity": "3亿", "raw": {"unit_per_wan": "0.023"}},
        {"quantity": "4亿", "raw": {"unit_per_wan": "0.024"}},
        {"quantity": "5亿", "raw": {"unit_per_wan": "0.025"}},
    ]
    # 池深 12亿 → 阈值 5；3+4=7>5 → 0.024
    assert ta2_unit_by_cumulative_qty(rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])) == 0.024
    rows.append({"quantity": "7亿", "raw": {"unit_per_wan": "0.026"}})
    # 仍在 0.024 越过，更高价不得覆盖
    assert ta2_unit_by_cumulative_qty(rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])) == 0.024
    rows.append({"quantity": "3亿", "raw": {"unit_per_wan": "0.027"}})
    assert ta2_unit_by_cumulative_qty(rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])) == 0.024
    rows.append({"quantity": "10亿", "raw": {"unit_per_wan": "0.052"}})
    assert ta2_unit_by_cumulative_qty(rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])) == 0.024


def test_ta2_unit_by_cumulative_qty_cascade_threshold():
    """池深不够 5亿时降档：3.5+0.5=4 → 阈值 3 → 取 0.02（非最高价）."""
    from core.compare import ta2_resolve_cum_threshold

    assert ta2_resolve_cum_threshold(600_000_000) == 500_000_000
    assert ta2_resolve_cum_threshold(400_000_000) == 300_000_000
    assert ta2_resolve_cum_threshold(300_000_000) == 300_000_000
    assert ta2_resolve_cum_threshold(200_000_000) == 300_000_000
    assert ta2_resolve_cum_threshold(90_000_000) == 300_000_000

    rows = [
        {"quantity": "3.5亿", "raw": {"unit_per_wan": "0.02"}},
        {"quantity": "0.5亿", "raw": {"unit_per_wan": "0.05"}},
    ]
    assert ta2_unit_by_cumulative_qty(
        rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])
    ) == 0.02


def test_ta2_unit_by_cumulative_qty_fallback():
    rows = [
        {"quantity": "1亿", "raw": {"unit_per_wan": "0.06"}},
        {"quantity": "1.5亿", "raw": {"unit_per_wan": "0.10"}},
    ]
    # 池深 2.5亿 <3亿 → 阈值仍 3，无法越过 → 最高价
    assert ta2_unit_by_cumulative_qty(rows, unit_fn=lambda r: float(r["raw"]["unit_per_wan"])) == 0.10

def test_nth_sorted_unit():
    assert nth_sorted_unit([0.01, 0.02, 0.03, 0.04, 0.05, 0.06], n=5) == 0.05
    assert nth_sorted_unit([0.01, 0.02], n=5) == 0.02
    assert nth_sorted_unit([], n=5) is None
    assert nth_sorted_unit([0.03, 0.01, 0.02]) == 0.01  # default n=1


def test_build_compare_server_match():
    platform = [
        {"unit_price": 100, "quantity": "1억", "server": "월드거래소[천족]"},
        {"unit_price": 7200, "quantity": "3억", "server": "지켈[마족]"},
        {"unit_price": 8000, "quantity": "2억", "server": "루터스[천족]"},
    ]
    dd373 = [
        {
            "server": "魔族（韩服）/지켈吉凱爾 魔2",
            "title": "2亿基纳",
            "quantity": "2亿",
            "raw": {"unit_per_wan": "0.06", "ratio_per_yuan": "16.6"},
        },
        {
            "server": "天族（韩服）/루터스路特斯 天12",
            "title": "3亿基纳",
            "quantity": "3亿",
            "raw": {"unit_per_wan": "0.10", "ratio_per_yuan": "10"},
        },
    ]
    c = build_compare(
        platform, dd373, label="塔2", platform="itembay", kr_compare_rank=4
    )
    assert c["match_mode"] == "server"
    assert set(c["matched_servers"]) == {"지켈", "루터스"}
    # 塔2：≥5000万池内韩站参考第4价（仅2条 → 取最高；各区间选源同口径）
    assert c["sell_price"] == 8000
    assert c["sell_rank"] == 4
    # 池深5亿降档阈值4：2+3=5>4 → 0.10
    assert c["buy_price"] == 0.10
    assert c["buy_rank"] is None
    assert c["buy_mode"] == "cum_qty"
    assert c["best_server"] == "지켈"
    assert len(c["rows"]) == 2


def test_build_compare_ta2_qty_filter():
    """塔2 排除 <5000万；4000만 不计入；7100万计入；累计>5~3亿取价."""
    platform = [
        {"unit_price": 6500, "quantity": "1억", "server": "시엘[천족]"},
        {"unit_price": 6600, "quantity": "1억~10억", "server": "시엘[천족]"},
        {"unit_price": 6700, "quantity": "2억", "server": "시엘[천족]"},
        {"unit_price": 500, "quantity": "4000만", "server": "시엘[천족]"},
    ]
    dd373 = [
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "4000万基纳=80元",
            "quantity": "4000万",
            "raw": {"unit_per_wan": "0.019"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "7100万基纳=100元",
            "quantity": "7100万",
            "raw": {"unit_per_wan": "0.020"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "10000万基纳=247.53元",
            "quantity": "1",
            "raw": {
                "unit_per_wan": "0.0248",
                "full_text": (
                    "库存：1 ￥247.53 10000万基纳=247.53元 "
                    "1元=40.3991万基纳 1万基纳=0.0248元"
                ),
            },
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "1.2亿基纳",
            "quantity": "1.2亿",
            "raw": {"unit_per_wan": "0.021"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "1.5亿基纳",
            "quantity": "1.5亿",
            "raw": {"unit_per_wan": "0.022"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "2亿基纳",
            "quantity": "2亿",
            "raw": {"unit_per_wan": "0.023"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "3亿基纳",
            "quantity": "3亿",
            "raw": {"unit_per_wan": "0.024"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "5亿基纳",
            "quantity": "5亿",
            "raw": {"unit_per_wan": "0.025"},
        },
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "3亿基纳",
            "quantity": "3亿",
            "raw": {"unit_per_wan": "0.026"},
        },
    ]
    c = build_compare(platform, dd373, label="塔2", platform="itembay", kr_compare_rank=4)
    assert c["sell_price"] == 6700
    # ≥5000万累加：0.71+1.2+1.5+2=5.41>5 → 首次越过单价 0.023
    assert c["buy_price"] == 0.023
    assert c["stock"] == 3
    assert c["dd373_count"] == 8


def test_build_compare_dd373_cumulative():
    platform = [{"unit_price": 7000, "quantity": "1억", "server": "지켈[마족]"}]
    dd373 = [
        {
            "server": "魔族（韩服）/지켈",
            "title": f"{i}亿基纳",
            "quantity": f"{i}亿",
            "raw": {"unit_per_wan": str(0.01 * i)},
        }
        for i in range(1, 8)
    ]
    c = build_compare(platform, dd373, label="塔2", platform="itembay", kr_compare_rank=4)
    # 1+2+3=6>5 → 首次越过单价 0.03
    assert c["buy_price"] == 0.03


def test_build_compare_chinese_only_dd373():
    platform = [
        {"unit_price": 910, "quantity": "1000", "server": "시엘[천족]"},
        {"unit_price": 8800, "quantity": "2억", "server": "케레니스"},
    ]
    dd373 = [
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "1.5亿基纳",
            "quantity": "1.5亿",
            "raw": {"unit_per_wan": "0.0109", "ratio_per_yuan": "91.7"},
        },
        {
            "server": "韩服/戰神馬爾斯",
            "title": "2亿基纳",
            "quantity": "2亿",
            "raw": {"unit_per_wan": "0.05", "ratio_per_yuan": "20"},
        },
    ]
    c = build_compare(platform, dd373, label="塔2", platform="itembay", kr_compare_rank=4)
    assert c["match_mode"] == "server"
    assert set(c["matched_servers"]) == {"케레니스"}
    assert c["best_server"] == "케레니스"
    assert c["buy_price"] == 0.05


def test_build_compare_sol_enchant():
    platform = [
        {"unit_price": 500, "quantity": "1000", "server": "칼테온2"},
        {"unit_price": 600, "quantity": "2000", "server": "린델3"},
    ]
    dd373 = [
        {
            "server": "칼테온（卡尔特昂）/칼테온（卡尔特昂）2",
            "raw": {"unit_per_wan": "0.0476", "ratio_per_yuan": "21"},
        },
        {
            "server": "린델（林德尔）/린델（林德尔）3",
            "raw": {"unit_per_wan": "0.04", "ratio_per_yuan": "25"},
        },
    ]
    c = build_compare(platform, dd373, label="sol", platform="itembay")
    assert c["match_mode"] == "server"
    assert set(c["matched_servers"]) == {"칼테온2", "린델3"}
    assert c["best_server"] == "칼테온2"
    # 非塔2：DD373 取最低价
    assert c["buy_price"] == 0.04
    assert c["buy_rank"] == 1
    assert c["sell_rank"] == 1


def test_build_compare_fallback():
    platform = [{"unit_price": 910, "quantity": "1억", "server": "시엘[천족]"}]
    dd373 = [
        {
            "title": "1.2亿基纳",
            "quantity": "1.2亿",
            "raw": {"unit_per_wan": "0.0109", "ratio_per_yuan": "91.7"},
        }
    ]
    c = build_compare(platform, dd373, label="塔2", platform="itembay", kr_compare_rank=4)
    assert c["match_mode"] == "all"
    assert c["stock"] == 1
    assert c["buy_price"] == 0.0109
    assert c["profit_pct"] is not None


if __name__ == "__main__":
    test_dd373_job_map()
    test_normalize_server_key()
    test_ta2_unit_by_cumulative_qty()
    test_ta2_unit_by_cumulative_qty_last_after_threshold()
    test_ta2_unit_by_cumulative_qty_cascade_threshold()
    test_ta2_unit_by_cumulative_qty_fallback()
    test_nth_sorted_unit()
    test_build_compare_server_match()
    test_build_compare_ta2_qty_filter()
    test_build_compare_dd373_cumulative()
    test_build_compare_chinese_only_dd373()
    test_build_compare_sol_enchant()
    test_build_compare_fallback()
    print("compare tests passed")
