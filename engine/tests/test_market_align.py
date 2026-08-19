"""Tests for market ↔ 挂单 server align + skip first."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.market_align import (
    align_market_to_orders,
    server_from_order_title,
    servers_from_orders,
    skip_first_listing,
)


def test_server_from_title():
    assert server_from_order_title("솔:인챈트 - 칼테온2") == "칼테온2"
    assert (
        server_from_order_title("2,382다이아 일괄 판매합니다.\n솔:인챈트 - 칼테온2")
        == "칼테온2"
    )
    assert (
        server_from_order_title("아이온2 > 콰이링[마족] > 1억 키나")
        == "콰이링[마족]"
    )
    assert server_from_order_title("리니지클래식 - 케레니스") == "케레니스"


def test_servers_from_orders():
    orders = [
        {"title": "아이온2 > 콰이링[마족] > 1억", "game": "아이온2", "server": "콰이링[마족]"},
        {"title": "리니지클래식 > 케레니스 > 87만", "game": "리니지클래식"},
        {"title": "다이아\n솔:인챈트 - 칼테온2", "game": "솔:인챈트", "server": "칼테온2"},
    ]
    keys = servers_from_orders(orders, label="塔2")
    assert "콰이링" in keys
    assert "케레니스" not in keys
    raw = __import__("core.market_align", fromlist=["raw_servers_from_orders"]).raw_servers_from_orders(
        orders, label="sol"
    )
    assert any("칼테온2" in x for x in raw)


def test_align_skip_first():
    orders = [
        {"title": "아이온2 > 지켈[마족] > x", "server": "지켈[마족]", "game": "아이온2"},
    ]
    market = [
        {"unit_price": 100, "server": "지켈[마족]", "title": "a"},
        {"unit_price": 200, "server": "지켈[마족]", "title": "b"},
        {"unit_price": 300, "server": "지켈[마족]", "title": "c"},
        {"unit_price": 50, "server": "시엘[천족]", "title": "other"},
    ]
    out = align_market_to_orders(market, orders, label="塔2", skip_first=True)
    # Only 지켈; sorted 100,200,300; skip first → 200,300
    assert len(out) == 2
    assert out[0]["unit_price"] == 200
    assert out[0]["index"] == 1
    assert out[1]["unit_price"] == 300


def test_skip_first_alone():
    assert skip_first_listing([{"a": 1}]) == [{"a": 1}]
    assert len(skip_first_listing([{"a": 1}, {"a": 2}])) == 1


def test_world_exchange_servers():
    from core.market_align import (
        faction_region_for_server,
        is_world_exchange_server,
        raw_servers_from_orders,
    )

    assert is_world_exchange_server("월드거래소(천족)") is True
    assert is_world_exchange_server("월드거래소(마족)") is True
    assert is_world_exchange_server("월드거래소[천족]") is True
    assert is_world_exchange_server("시엘[천족]") is False
    assert faction_region_for_server("월드거래소(천족)") == "天族（韩服）"
    assert faction_region_for_server("월드거래소(마족)") == "魔族（韩服）"
    # 天/魔世界须同时保留
    raw = raw_servers_from_orders(
        [
            {
                "game": "아이온2",
                "server": "월드거래소(천족)",
                "title": "아이온2 월드거래소(천족)",
            },
            {
                "game": "아이온2",
                "server": "월드거래소(마족)",
                "title": "아이온2 월드거래소(마족)",
            },
        ],
        label="塔2",
    )
    assert len(raw) == 2


def test_pick_dd373_world_all():
    """世界交易所：不按具体服过滤，取全部行情累计>5~3亿单价."""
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


if __name__ == "__main__":
    test_server_from_title()
    test_servers_from_orders()
    test_align_skip_first()
    test_skip_first_alone()
    test_world_exchange_servers()
    print("market_align tests passed")
