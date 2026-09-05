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


def _expected_chromium_revision() -> str:
    """Match installed Playwright driver's default chromium revision."""
    try:
        import json

        import playwright

        browsers_json = (
            Path(playwright.__file__).resolve().parent
            / "driver"
            / "package"
            / "browsers.json"
        )
        if browsers_json.is_file():
            data = json.loads(browsers_json.read_text(encoding="utf-8"))
            for row in data.get("browsers") or []:
                if row.get("name") == "chromium" and row.get("installByDefault"):
                    return str(row.get("revision") or "").strip()
    except Exception:
        pass
    return ""


def _chromium_exe(browsers_dir: Path) -> Path | None:
    """Return chrome.exe for the revision Playwright expects."""
    if not browsers_dir.is_dir():
        return None
    rev = _expected_chromium_revision()
    if rev:
        exe = browsers_dir / f"chromium-{rev}" / "chrome-win64" / "chrome.exe"
        if exe.is_file():
            return exe
        return None
    for d in sorted(browsers_dir.glob("chromium-*"), reverse=True):
        exe = d / "chrome-win64" / "chrome.exe"
        if exe.is_file():
            return exe
    return None


def bundled_playwright_dirs() -> list[Path]:
    """Candidate browser dirs (first match with chrome.exe wins)."""
    root = engine_root()
    out: list[Path] = []
    seen: set[Path] = set()

    def add(p: Path) -> None:
        try:
            rp = p.resolve()
        except OSError:
            rp = p
        if rp in seen:
            return
        seen.add(rp)
        out.append(p)

    add(root / "ms-playwright")
    if not getattr(sys, "frozen", False):
        add(root / "dist" / "guadan-engine" / "ms-playwright")
    return out


def ensure_playwright_browsers_env() -> None:
    """Point PLAYWRIGHT_BROWSERS_PATH at a dir that actually has chromium."""
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        cur = Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"])
        if _chromium_exe(cur):
            return
    for bundled in bundled_playwright_dirs():
        if _chromium_exe(bundled):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(bundled)
            return


def playwright_chromium_hint() -> str:
    """Human hint when launch fails (dev vs packaged)."""
    if getattr(sys, "frozen", False):
        return "安装包内浏览器缺失，请重新运行 build-release.bat 打包。"
    return (
        "未找到 Chromium。请在 engine 目录执行：\n"
        "  set PLAYWRIGHT_BROWSERS_PATH=%CD%\\ms-playwright\n"
        "  python -m playwright install chromium\n"
        "或先运行 build_engine.bat（会使用 dist\\guadan-engine\\ms-playwright）。"
    )
