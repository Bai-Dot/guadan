"""Unit tests for pricing logic."""

from core.pricing import decide_price, filter_listings, market_summary


def sample_listings():
    return [
        {"seller": "A", "unit_price": 100, "total_price": 100},
        {"seller": "B", "unit_price": 110, "total_price": 110},
        {"seller": "C", "unit_price": 120, "total_price": 120},
        {"seller": "ME", "unit_price": 105, "total_price": 105},
    ]


def test_filter_and_p2():
    d = decide_price(
        sample_listings(),
        filter_sellers="A",
        my_name="ME",
        undercut=5,
        dry_run=True,
        live_trade=False,
        require_above_dd373=False,
    )
    # After filter A and ME: B=110, C=120 → P2=120 → target=120（不减）
    assert d.p2 == 120
    assert d.target == 120
    assert d.action == "dry_run"


def test_floor_guard():
    d = decide_price(
        sample_listings(),
        filter_sellers="",
        my_name="ME",
        undercut=5,
        price_floor=200,
        dry_run=True,
        require_above_dd373=False,
    )
    # P2 among competitors A,B,C = 110, target=110 < 200
    assert d.action == "skip"
    assert "下限" in d.reason


def test_already_at_target():
    listings = [
        {"seller": "A", "unit_price": 100, "total_price": 100},
        {"seller": "B", "unit_price": 110, "total_price": 110},
        {"seller": "ME", "unit_price": 110, "total_price": 110},
    ]
    d = decide_price(
        listings,
        my_name="ME",
        undercut=5,
        dry_run=False,
        live_trade=True,
        require_above_dd373=False,
    )
    # competitors A,B → P2=110 → target=110 == my
    assert d.action == "skip"
    assert "无需改价" in d.reason


def test_single_competitor():
    listings = [
        {"seller": "A", "unit_price": 200, "total_price": 200},
        {"seller": "ME", "unit_price": 250, "total_price": 250},
    ]
    d = decide_price(
        listings,
        my_name="ME",
        undercut=5,
        dry_run=True,
        require_above_dd373=False,
    )
    assert d.p2 == 200
    assert d.target == 200


def test_ta2_dd373_kr_pick():
    """塔2：各区间 DD373↔韩网第4选源。"""
    listings = [
        {
            "seller": "A",
            "unit_price": 7000,
            "total_price": 7000,
            "quantity": "1억",
        },
        {
            "seller": "B",
            "unit_price": 7100,
            "total_price": 7100,
            "quantity": "2억",
        },
        {
            "seller": "C",
            "unit_price": 7200,
            "total_price": 7200,
            "quantity": "3억",
        },
        {
            "seller": "D",
            "unit_price": 7300,
            "total_price": 7300,
            "quantity": "1억",
        },
        {
            "seller": "ME",
            "unit_price": 7400,
            "total_price": 7400,
            "quantity": "1억",
        },
    ]
    # 不比价：Bay / Mania 均只用 DD373 反算 → 5870
    d = decide_price(
        listings,
        my_name="ME",
        undercut=5,
        dry_run=True,
        live_trade=False,
        dd373_unit=0.0244,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=False,
    )
    assert d.action == "dry_run"
    assert d.target == 5870

    d_m = decide_price(
        listings,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.0244,
        fx_rate=0.00456,
        label="塔2",
        platform="itemmania",
        require_above_dd373=False,
    )
    # Mania 目标价与 Bay 同为 DD373 反算口径
    assert d_m.target == 5870

    # 不比价时行情高低不影响目标价
    low_market = [
        {"seller": "A", "unit_price": 5000, "total_price": 5000, "quantity": "100만", "server": "시엘"},
        {"seller": "B", "unit_price": 5200, "total_price": 5200, "quantity": "5000만", "server": "시엘"},
        {"seller": "C", "unit_price": 5500, "total_price": 5500, "quantity": "8000만", "server": "시엘"},
        {"seller": "ME", "unit_price": 6000, "total_price": 6000, "quantity": "1억", "server": "시엘"},
    ]
    d_low = decide_price(
        low_market,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.0244,
        fx_rate=0.00456,
        label="塔2",
        platform="itemmania",
        require_above_dd373=False,
    )
    assert d_low.target == 5870

    # 不比价：即使韩站行情换算低于 DD373，仍按公式改价
    d2 = decide_price(
        listings,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.05,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=False,
        cum_qty_max=500_000_000,
    )
    assert d2.action == "dry_run"
    assert d2.target == 12030

    # 比价：DD373>韩网第4低价 → 用 DD373 单价
    # 第4低=7300；DD373 反算 12030 > 7300 → 选 DD373
    d2_ok = decide_price(
        listings,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.05,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=True,
        cum_qty_max=500_000_000,
        kr_compare_rank=4,
    )
    assert d2_ok.action == "dry_run"
    assert d2_ok.target == 12030
    assert "选DD373" in d2_ok.reason

    # 比价：DD373反算 ≤ 韩网第4 → 第4−10 = 7290
    # 0.02 → 反算 ≈4810 < 7300
    d2b = decide_price(
        listings,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.02,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=True,
        cum_qty_max=500_000_000,
        kr_compare_rank=4,
    )
    assert d2b.action == "dry_run"
    assert d2b.target == 7290
    assert "选韩网" in d2b.reason

    # 假单：100만당<400 过滤；千万口径 3500(=350/100만) 也丢
    # 过滤后第4=7300 → 挂 7290
    with_fakes = [
        {
            "seller": "F1",
            "unit_price": 100,
            "total_price": 100,
            "quantity": "1억",
        },
        {
            "seller": "F2",
            "unit_price": 350,
            "total_price": 350,
            "quantity": "1억",
        },
        {
            "seller": "F3",
            "unit_price": 3500,
            "total_price": 3500,
            "quantity": "1억",
        },
        *listings,
    ]
    d2f = decide_price(
        with_fakes,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.02,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=True,
        cum_qty_max=500_000_000,
        kr_compare_rank=4,
    )
    assert d2f.target == 7290
    assert "选韩网" in d2f.reason

    # 不比价：无韩站行情也可改价
    d3 = decide_price(
        [],
        my_name="ME",
        dry_run=True,
        hang_mode=True,
        dd373_unit=0.0244,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=False,
    )
    assert d3.action == "dry_run"
    assert d3.target == 5870

    # 比价：无韩站行情不可改价
    d3b = decide_price(
        [],
        my_name="ME",
        dry_run=True,
        hang_mode=True,
        dd373_unit=0.0244,
        fx_rate=0.00456,
        label="塔2",
        platform="itembay",
        require_above_dd373=True,
        cum_qty_max=500_000_000,
        kr_compare_rank=4,
    )
    assert d3b.action == "skip"
    assert "需韩站比价" in d3b.reason

    d3m = decide_price(
        [],
        my_name="ME",
        dry_run=True,
        hang_mode=True,
        dd373_unit=0.0244,
        fx_rate=0.00456,
        label="塔2",
        platform="itemmania",
        require_above_dd373=False,
    )
    assert d3m.target == 5870


def test_non_ta2_above_dd373_gate():
    """其它游戏：行情首价须 > DD373 才改价。"""
    listings = [
        {"seller": "A", "unit_price": 7000, "total_price": 7000},
        {"seller": "B", "unit_price": 7100, "total_price": 7100},
        {"seller": "ME", "unit_price": 7200, "total_price": 7200},
    ]
    # 7000 × 0.00456 × 0.912 / 1000 ≈ 0.0291 < 0.05 → 跳过
    d = decide_price(
        listings,
        my_name="ME",
        dry_run=True,
        dd373_unit=0.05,
        fx_rate=0.00456,
        label="天堂经典",
        platform="itembay",
        require_above_dd373=True,
    )
    assert d.action == "skip"
    assert "未高于 DD373" in d.reason


def test_ta2_pick_vs_kr():
    from core.pricing import ta2_pick_vs_kr

    tgt, how = ta2_pick_vs_kr(
        dd373_target=8000, kr_ref=7200, platform="itembay", how_dd373="DD373", rank=4
    )
    assert tgt == 8000
    assert "选DD373" in how

    tgt2, how2 = ta2_pick_vs_kr(
        dd373_target=7000, kr_ref=7200, platform="itembay", how_dd373="DD373", rank=4
    )
    assert tgt2 == 7190
    assert "选韩网" in how2
    assert "7200-10=7190" in how2

    # 相等 → 挂韩网第4，不减10
    tgt3, how3 = ta2_pick_vs_kr(
        dd373_target=7200, kr_ref=7200, platform="itembay", rank=4
    )
    assert tgt3 == 7200
    assert "选韩网" in how3
    assert "不-10" in how3

    # DD 反算成 100만당 <400（千万 3500→350）→ 强制跟韩网，即使 DD>第4
    tgt4, how4 = ta2_pick_vs_kr(
        dd373_target=3500, kr_ref=3000, platform="itembay", how_dd373="DD373", rank=4
    )
    assert tgt4 == 2990
    assert "DD换算350<400" in how4
    assert "选DD373" not in how4


def test_ta2_needs_kr_compare():
    from core.pricing import ta2_needs_kr_compare

    assert ta2_needs_kr_compare(300_000_000) is True
    assert ta2_needs_kr_compare(500_000_000) is True
    assert ta2_needs_kr_compare(800_000_000) is True
    assert ta2_needs_kr_compare(1_000_000_000) is True
    assert ta2_needs_kr_compare(1_500_000_000) is True
    assert ta2_needs_kr_compare(1_800_000_000) is True
    assert ta2_needs_kr_compare(10) is True
    assert ta2_needs_kr_compare(3) is True
    assert ta2_needs_kr_compare(5) is True
    assert ta2_needs_kr_compare(None) is True


def test_ta2_unit_from_dd373():
    from core.pricing import ceil_to_tens, mania_round_price, ta2_unit_from_dd373

    assert ceil_to_tens(5866) == 5870
    assert ceil_to_tens(5870) == 5870
    assert ceil_to_tens(1) == 10
    # Mania 单价：个位为零、十位进一（已是整十不变；最低 100）
    assert ceil_to_tens(587) == 590  # 绝不能向下变成 580
    assert mania_round_price(587) == 590
    assert mania_round_price(553) == 560
    assert mania_round_price(560) == 560
    assert mania_round_price(1) == 100
    assert mania_round_price(95) == 100
    assert mania_round_price(101) == 110
    # Bay: 0.0248/0.00456/0.912*1000 ≈ 5964 → 5970
    assert ta2_unit_from_dd373(0.0248, 0.00456, platform="itembay") == 5970
    # Mania 与 Bay 同为千万口径 ×1000
    assert ta2_unit_from_dd373(0.023, 0.00456, platform="itemmania") == 5530
    assert ta2_unit_from_dd373(0.023, 0.00445, platform="itemmania") == 5670
    assert ta2_unit_from_dd373(0.0248, 0.00456, platform="itemmania") == 5970
    assert ta2_unit_from_dd373(0.0244, 0.00456, platform="itemmania") == 5870
    # Bay 同价物理量
    assert ta2_unit_from_dd373(0.023, 0.00456, platform="itembay") == 5530


def test_pick_dd373_unit_server():
    from core.compare import pick_dd373_unit

    rows = [
        {
            "server": "天族（韩服）/希埃爾 天1",
            "title": "7100万基纳",
            "quantity": "7100万",
            "raw": {"unit_per_wan": "0.020"},
        }
    ]
    for i in range(1, 7):
        rows.append(
            {
                "server": "天族（韩服）/希埃爾 天1",
                "title": f"{i}亿基纳",
                "quantity": f"{i}亿",
                "raw": {"unit_per_wan": str(0.020 + i * 0.001)},
            }
        )
    rows.append(
        {
            "server": "魔族（韩服）/지켈",
            "title": "2亿基纳",
            "quantity": "2亿",
            "raw": {"unit_per_wan": "0.099"},
        }
    )
    # ≥5000万累加>5~3亿后末档 0.023；7100万计入；지켈不计入시엘
    assert (
        pick_dd373_unit(rows, label="塔2", server="시엘[천족]") == 0.023
    )
    assert pick_dd373_unit(rows, label="塔2", server="지켈[마족]") == 0.099


def test_pick_dd373_world_all():
    from core.compare import pick_dd373_unit

    rows = []
    for i, srv in enumerate(
        ["시엘", "지켈", "루터스", "콰이링", "루드라", "나니아"], start=1
    ):
        rows.append(
            {
                "server": f"天族（韩服）/{srv}",
                "title": f"{i}亿基纳",
                "quantity": f"{i}亿",
                "raw": {"unit_per_wan": str(0.02 + i * 0.001)},
            }
        )
    # 1+2+3=6>5，末价 0.023
    assert (
        pick_dd373_unit(rows, label="塔2", server="월드거래소(천족)") == 0.023
    )




def test_parse_cn_quantity_yi():
    """10000万 == 1亿；不被库存1/单价换算干扰."""
    from core.pricing import listing_quantity, parse_cn_quantity

    yi = 100_000_000
    assert parse_cn_quantity("10000万") == yi
    assert parse_cn_quantity("10000万基纳=247.53元") == yi
    assert parse_cn_quantity("1亿") == yi
    assert parse_cn_quantity("5000万") == 50_000_000
    assert parse_cn_quantity("7100万") == 71_000_000
    # 库存1 不得与 10000万 粘成 110000万
    assert (
        parse_cn_quantity(
            "1 10000万基纳=247.53元 1元=40.3991万基纳 1万基纳=0.0248元"
        )
        == yi
    )
    # 单价换算在前时仍取包裹总量
    assert (
        parse_cn_quantity(
            "1元=40.3991万基纳 1万基纳=0.0248元 10000万基纳=247.53元"
        )
        == yi
    )
    row = {
        "quantity": "1",
        "title": "10000万基纳=247.53元",
        "raw": {
            "full_text": (
                "库存：1 1元=40.3991万基纳 1万基纳=0.0248元 "
                "10000万基纳=247.53元"
            )
        },
    }
    assert listing_quantity(row, platform="dd373") == yi


def test_summary():
    s = market_summary(sample_listings())
    assert s["sell_price"] == 100
    assert s["stock"] == 4


def test_hang_display_to_cheonman():
    from core.pricing import hang_display_to_cheonman

    range_order = {
        "quantity": "5,000만~3억1,000만",
        "unit_price": 640,
        "title": "게임머니 팝니다",
        "raw": {"card_text": "[5,000만 ~ 3억 1,000만] 100만당 640원"},
    }
    assert hang_display_to_cheonman(640, range_order, platform="itemmania") == 6400
    assert hang_display_to_cheonman(520, range_order, platform="itemmania") == 5200
    assert hang_display_to_cheonman(5160, range_order, platform="itemmania") == 5160


def test_hang_unit_scales():
    from core.pricing import hang_unit_from_order, total_from_unit_qty

    order = {"total_price": 88000, "quantity": "1억", "title": "x"}
    # Itembay / Mania 천만: 1억 = 10 × 千万 → 8800
    assert hang_unit_from_order(order, platform="itembay") == 8800
    assert hang_unit_from_order(order, platform="itemmania") == 8800
    assert (
        total_from_unit_qty(6200, "1억", platform="itemmania") == 62000
    )
    assert total_from_unit_qty(6200, "1억", platform="itembay") == 62000


def test_mania_unit_vs_total_mode():
    """有区间改单价；无区间改总价口径."""
    from core.pricing import (
        hang_unit_from_order,
        is_unit_price_order,
        total_from_unit_qty,
    )

    range_order = {
        "quantity": "5,000만~3억1,000만",
        "unit_price": 640,
        "total_price": 640,
        "title": "게임머니 팝니다",
        "raw": {
            "price_mode": "unit",
            "card_text": "[5,000만 ~ 3억 1,000만] 100만당 640원",
        },
    }
    fixed_order = {
        "quantity": "1억",
        "unit_price": 88000,
        "total_price": 88000,
        "title": "1억 게임머니 팝니다",
        "raw": {
            "price_mode": "total",
            "card_text": "[1억] 1억 게임머니 팝니다. 88,000원",
        },
    }
    assert is_unit_price_order(range_order) is True
    assert is_unit_price_order(fixed_order) is False
    # 即使 price_mode 误标 total，只要数量有区间仍按单价
    assert is_unit_price_order(
        {
            "quantity": "5,000만~3억1,000만",
            "raw": {"price_mode": "total", "card_text": "100만당 640원"},
        }
    ) is True
    assert hang_unit_from_order(range_order, platform="itemmania") == 6400
    assert hang_unit_from_order(fixed_order, platform="itemmania") == 8800
    # 改价目标千万口径 6350：固定单 1억 = 10×1000만 → 63500
    assert total_from_unit_qty(6350, "1억", platform="itemmania") == 63500
    # 区间单文案仍是 100만당：列表价×10 → 千万口径
    assert hang_unit_from_order(
        {**range_order, "unit_price": 635, "total_price": 635},
        platform="itemmania",
    ) == 6350


def test_mania_dd373_scale():
    from core.compare import kr_unit_to_cny

    # 6200원/1000만 × 0.00456 × 0.912 / 1000（Bay / Mania 同口径）
    cny_m = kr_unit_to_cny(6200, 0.00456, label="塔2", platform="itemmania")
    cny_b = kr_unit_to_cny(6200, 0.00456, label="塔2", platform="itembay")
    assert cny_m is not None and cny_b is not None
    assert abs(cny_m - cny_b) < 1e-9


def test_mania_write_unit_price():
    from core.pricing import (
        hang_unit_from_order,
        mania_effective_trade_abs,
        mania_unit_price_digits_abs,
        mania_write_unit_price,
        to_mania_cheonman_unit,
    )

    # 千万挂单：原样写入
    assert mania_write_unit_price(5510, page_trade_abs=10_000_000) == 5510
    # 仍是 100만당 页面：千万价 ÷10
    assert mania_write_unit_price(5510, page_trade_abs=1_000_000) == 551
    assert to_mania_cheonman_unit(640, from_abs=1_000_000) == 6400
    assert to_mania_cheonman_unit(5510, from_abs=10_000_000) == 5510

    # 位数匹配：三位数=百万，四位数=千万
    assert mania_unit_price_digits_abs(640) == 1_000_000
    assert mania_unit_price_digits_abs(580) == 1_000_000
    assert mania_unit_price_digits_abs(5510) == 10_000_000
    assert mania_effective_trade_abs(640, "1,000만당") == 1_000_000
    assert mania_effective_trade_abs(5510, "1,000만당") == 10_000_000
    # 1,000만당 + 三位数错挂 → 折千万口径 ×10
    assert (
        hang_unit_from_order(
            {
                "unit_price": 640,
                "total_price": 640,
                "quantity": "1억~10억",
                "raw": {"card_text": "[1억~10억] 1,000만당 640원"},
            },
            platform="itemmania",
        )
        == 6400
    )
    assert (
        hang_unit_from_order(
            {
                "unit_price": 5510,
                "total_price": 5510,
                "quantity": "1억~10억",
                "raw": {"card_text": "[1억~10억] 1,000만당 5,510원"},
            },
            platform="itemmania",
        )
        == 5510
    )


def test_fill_title_qty_interval():
    from core.pricing import (
        extract_title_qty_interval,
        fill_title_qty_interval,
        parse_kr_qty_abs,
        qty_has_range,
        qty_range_abs,
        resolve_qty_from_title,
        title_qty_interval_empty,
        title_qty_interval_incomplete,
    )

    assert parse_kr_qty_abs("1억") == 100_000_000
    assert parse_kr_qty_abs("5,000만") == 50_000_000
    assert parse_kr_qty_abs("5억") == 500_000_000
    assert qty_range_abs("1억~5억") == (100_000_000, 500_000_000)
    assert qty_range_abs("1억~5,000만") == (100_000_000, 50_000_000)
    assert qty_has_range("1억~5억")
    assert not qty_has_range("1억")
    from core.pricing import qty_needs_sync_to_title, qty_range_valid

    assert qty_range_valid("1억~5억")
    assert not qty_range_valid("1억~5,000만")  # min>max
    assert qty_needs_sync_to_title("1억~5,000만", "1억~5억")
    assert qty_needs_sync_to_title("1억", "1억~5억")
    assert not qty_needs_sync_to_title("1억~5억", "1억~5억")
    assert title_qty_interval_empty("만선저렴키나~~200%안전거래")
    assert not title_qty_interval_empty("만선저렴키나~1억~5억~200%안전거래")
    assert not title_qty_interval_empty("1억 ~ 10억 게임머니 팝니다.")
    assert title_qty_interval_incomplete("1억 게임머니 팝니다.")
    assert title_qty_interval_incomplete("안전저렴키나~1억~200%안전거래")
    assert title_qty_interval_incomplete("안전저렴키나~200%안전거래")
    assert not title_qty_interval_incomplete("안전저렴키나~1억~5억~200%안전거래")
    assert (
        extract_title_qty_interval("안전저렴키나~1억~5억~200%안전거래")
        == "1억~5억"
    )
    assert (
        extract_title_qty_interval("1억 ~ 5억 게임머니 팝니다.") == "1억~5억"
    )
    assert extract_title_qty_interval("만선저렴키나~~200%안전거래") == ""
    assert fill_title_qty_interval(
        "만선저렴키나~~200%안전거래", "1억", "5억"
    ) == "만선저렴키나~1억~5억~200%안전거래"
    # 已有区间也按数量改写（标题 ``~lo~hi~`` 槽）
    assert fill_title_qty_interval(
        "안전저렴키나~1억~5억~200%안전거래", "1억", "10억"
    ) == "안전저렴키나~1억~10억~200%안전거래"
    assert fill_title_qty_interval(
        "만선저렴키나~ ~200%안전거래", "1억", "5억"
    ) == "만선저렴키나~1억~5억~200%안전거래"
    assert fill_title_qty_interval(
        "1억 ~ 5억 게임머니 팝니다.", "1억", "10억"
    ) == "1억 ~ 10억 게임머니 팝니다."
    # 不足区间 → 改成与完整区间相同
    assert fill_title_qty_interval(
        "1억 게임머니 팝니다.", "1억", "5억"
    ) == "1억 ~ 5억 게임머니 팝니다."
    assert fill_title_qty_interval(
        "안전저렴키나~1억~200%안전거래", "1억", "5억"
    ) == "안전저렴키나~1억~5억~200%안전거래"
    assert fill_title_qty_interval(
        "안전저렴키나~200%안전거래", "1억", "5억"
    ) == "안전저렴키나~1억~5억~200%안전거래"
    # 挂单数量缺/不足 → 标题区间回填
    assert (
        resolve_qty_from_title("", "안전저렴키나~1억~5억~200%안전거래")
        == "1억~5억"
    )
    assert (
        resolve_qty_from_title("1억", "안전저렴키나~1억~5억~200%안전거래")
        == "1억~5억"
    )
    assert (
        resolve_qty_from_title(
            "1억",
            "안전저렴키나~1억~5억~200%안전거래",
            use_title_range=False,
        )
        == "1억"
    )
    assert (
        resolve_qty_from_title("1억~10억", "안전저렴키나~1억~5억~200%안전거래")
        == "1억~10억"
    )


def test_exclude_titles_skips_for_fourth():
    """标题相同跳过该单，再从其余取第4价."""
    from core.pricing import ta2_kr_ref_unit

    rows = [
        {
            "seller": "A",
            "title": "안전저렴키나~1억~5억~200%안전거래",
            "unit_price": 7000,
            "quantity": "1억",
        },
        {
            "seller": "B",
            "title": "other-1",
            "unit_price": 7100,
            "quantity": "1억",
        },
        {
            "seller": "C",
            "title": "other-2",
            "unit_price": 7200,
            "quantity": "1억",
        },
        {
            "seller": "D",
            "title": "other-3",
            "unit_price": 7300,
            "quantity": "1억",
        },
        {
            "seller": "E",
            "title": "other-4",
            "unit_price": 7400,
            "quantity": "1억",
        },
    ]
    # 不排除：第4=7300
    p0, _ = ta2_kr_ref_unit(rows, platform="itemmania", rank=4)
    assert p0 == 7300
    # 排除假标题：跳过7000，剩余第4=7400
    p1, kept = ta2_kr_ref_unit(
        rows,
        exclude_titles="안전저렴키나~1억~5억~200%안전거래，dummy",
        platform="itemmania",
        rank=4,
    )
    assert p1 == 7400
    assert all(
        r["title"] != "안전저렴키나~1억~5억~200%안전거래" for r in kept
    )


if __name__ == "__main__":
    test_filter_and_p2()
    test_floor_guard()
    test_already_at_target()
    test_single_competitor()
    test_ta2_dd373_kr_pick()
    test_non_ta2_above_dd373_gate()
    test_ta2_pick_vs_kr()
    test_ta2_needs_kr_compare()
    test_ta2_unit_from_dd373()
    test_pick_dd373_unit_server()
    test_pick_dd373_world_all()
    test_parse_cn_quantity_yi()
    test_summary()
    test_hang_unit_scales()
    test_mania_unit_vs_total_mode()
    test_mania_dd373_scale()
    test_mania_write_unit_price()
    test_fill_title_qty_interval()
    test_exclude_titles_skips_for_fourth()
    print("all pricing tests passed")
