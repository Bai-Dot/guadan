"""Tests for DD373 URL label helpers (塔2 only)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.dd373 import _label_from_url


def test_label_from_url():
    assert _label_from_url("https://www.dd373.com/s-r0f5te.html") == "塔2"
    assert _label_from_url("https://www.dd373.com/s-q0kacj.html") == ""
    assert _label_from_url("https://www.dd373.com/s-a9bc2a-c-rf5hgr.html") == ""


if __name__ == "__main__":
    test_label_from_url()
    print("dd373 region tests passed")
