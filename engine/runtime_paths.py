"""Resolve engine root / data dir for source and frozen (PyInstaller) builds."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def engine_root() -> Path:
    if getattr(sys, "frozen", False):
        # onedir: exe next to _internal; keep data beside exe
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    env = (os.environ.get("GUADAN_DATA_DIR") or "").strip()
    if env:
        p = Path(env)
    else:
        p = engine_root() / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ensure_playwright_browsers_env() -> None:
    """Prefer bundled browsers next to the exe when packaged."""
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        return
    bundled = engine_root() / "ms-playwright"
    if bundled.is_dir():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(bundled)
