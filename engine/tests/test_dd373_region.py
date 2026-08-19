"""Tests for DD373 Korean-server filter helpers."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.dd373 import _is_kr_listing, _label_from_url


def test_label_from_url():
    assert _label_from_url("https://www.dd373.com/s-r0f5te.html") == "塔2"
    assert _label_from_url("https://www.dd373.com/s-q0kacj.html") == "天堂经典"
    assert (
        _label_from_url("https://www.dd373.com/s-a9bc2a-c-rf5hgr.html") == "sol"
    )


def test_is_kr_listing():
    assert _is_kr_listing("天族（韩服）/希埃爾", "塔2") is True
    assert _is_kr_listing("魔族（韩服）/지켈吉凱爾 魔2", "塔2") is True
    assert _is_kr_listing("天族（台服）/希埃爾", "塔2") is False
    assert _is_kr_listing("天族（台服）/普雷奇翁 天7", "塔2") is False
    assert _is_kr_listing("韩服/泰坦女神瑞亞", "天堂经典") is True
    assert _is_kr_listing("台服/泰坦女神瑞亞", "天堂经典") is False
    assert _is_kr_listing("国服/某某", "塔2") is False
    # No region marker → reject for 塔2 / 天堂经典
    assert _is_kr_listing("希埃爾", "塔2") is False
    assert _is_kr_listing("", "塔2") is False
    # sol(SOL:enchant): hangul zone/server ok; 台服 rejected
    assert (
        _is_kr_listing("칼테온（卡尔特昂）/칼테온（卡尔特昂）2", "sol") is True
    )
    assert _is_kr_listing("", "sol") is False
    assert _is_kr_listing("台服/x", "sol") is False


if __name__ == "__main__":
    test_label_from_url()
    test_is_kr_listing()
    print("dd373 region tests passed")
