"""Unit tests for DD373 official API mapping."""

from __future__ import annotations

from adapters.dd373_api import shop_row_to_listing_fields
from core.compare import pick_dd373_unit
from core.pricing import listing_quantity, TA2_MIN_QUANTITY


def test_shop_row_to_listing_fields():
    row = {
        "shopno": "DB1",
        "trade": "担保",
        "number": "1",
        "unit": "万基纳",
        "amount": "10000.0",
        "singleprice": "0.0244",
        "price": "244.0",
    }
    f = shop_row_to_listing_fields(row, server="시엘希埃爾 天1", label="塔2")
    assert f["quantity"] == "10000万"
    assert f["raw"]["unit_per_wan"] == 0.0244
    assert f["raw"]["stock"] == 1
    assert listing_quantity(
        {"quantity": f["quantity"], "title": f["title"], "raw": f["raw"]},
        platform="dd373",
    ) == 100_000_000
    assert listing_quantity(
        {"quantity": f["quantity"], "title": f["title"], "raw": f["raw"]},
        platform="dd373",
    ) >= TA2_MIN_QUANTITY
    # 库存 2 → 累计数量翻倍
    f2 = shop_row_to_listing_fields(
        {**row, "number": "2", "price": "175.0", "singleprice": "0.0175"},
        server="카이시넬凱西內爾 天4",
        label="塔2",
    )
    assert f2["raw"]["stock"] == 2
    assert listing_quantity(
        {"quantity": f2["quantity"], "title": f2["title"], "raw": f2["raw"]},
        platform="dd373",
    ) == 200_000_000


def test_pick_from_api_shaped_rows():
    rows = []
    prices = [
        (12000, 0.023),
        (15000, 0.0232),
        (10000, 0.0234),
        (25000, 0.0235),
        (10000, 0.0235),
        (10000, 0.0235),
        (10000, 0.0235),
        (10000, 0.0235),
        (10000, 0.0235),
        (10000, 0.0235),
        (10000, 0.0239),
        (10000, 0.024),
        (10000, 0.0241),
    ]
    # sum wan: 12+15+10+25+10*6+10*3 = 152 → 15.2亿；阈值5，在 0.0235 档越过
    for i, (wan, unit) in enumerate(prices):
        f = shop_row_to_listing_fields(
            {
                "shopno": f"DB{i}",
                "unit": "万基纳",
                "amount": str(float(wan)),
                "singleprice": str(unit),
                "price": str(wan * unit),
                "number": "1",
            },
            server="시엘希埃爾 天1",
            label="塔2",
        )
        rows.append(
            {
                "server": f["server"],
                "title": f["title"],
                "quantity": f["quantity"],
                "unit_price": f["unit_price"],
                "raw": f["raw"],
            }
        )
    u = pick_dd373_unit(rows, label="塔2", server="시엘[천족]")
    # 1.2+1.5+1+2.5=6.2>5 → 0.0235
    assert u is not None
    assert u == 0.0235


if __name__ == "__main__":
    test_shop_row_to_listing_fields()
    test_pick_from_api_shaped_rows()
    print("dd373_api tests passed")
