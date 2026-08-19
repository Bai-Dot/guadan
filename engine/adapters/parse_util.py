"""Tiny shared parsing helpers for adapters."""

from __future__ import annotations

import re


def parse_int(text: str) -> int:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else 0
