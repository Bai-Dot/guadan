"""Shared Playwright browser launch helpers (Windows-friendly)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, async_playwright


def _want_headless(headless: bool) -> bool:
    if os.environ.get("GUADAN_HEADLESS", "").strip() in ("1", "true", "True"):
        return True
    return headless


async def context_alive(context: BrowserContext | None) -> bool:
    if context is None:
        return False
    try:
        _ = context.pages
        return True
    except Exception:
        return False


async def set_browser_window_state(page: Page, state: str = "minimized") -> None:
    """Set Chromium window state via CDP: normal | minimized | maximized | fullscreen."""
    try:
        session = await page.context.new_cdp_session(page)
        info = await session.send("Browser.getWindowForTarget")
        wid = info.get("windowId")
        if wid is None:
            return
        await session.send(
            "Browser.setWindowBounds",
            {"windowId": wid, "bounds": {"windowState": state}},
        )
    except Exception:
        pass


async def hide_browser_window(page: Page | None) -> None:
    """Minimize headed browser so automation does not steal focus."""
    if page is None:
        return
    await set_browser_window_state(page, "minimized")


async def show_browser_window(page: Page | None) -> None:
    """Restore and focus browser (login / manual intervention)."""
    if page is None:
        return
    await set_browser_window_state(page, "normal")
    try:
        await page.bring_to_front()
    except Exception:
        pass


# Pages that already have an auto-accept dialog listener (avoid stacking).
_SILENT_DIALOG_PAGES: set[int] = set()


async def silence_native_dialogs(page: Page | None) -> None:
    """Prevent headed Chromium from flashing confirm/alert during automation.

    Playwright's dialog handler still paints a brief native box if confirm()
    actually runs. Stub window.confirm/alert/prompt so tradeProcess / 숨김
    never opens a visible popup; keep dialog.accept as a safety net.
    """
    if page is None:
        return
    pid = id(page)
    if pid not in _SILENT_DIALOG_PAGES:

        async def _accept(dialog):  # type: ignore[no-untyped-def]
            try:
                await dialog.accept()
            except Exception:
                pass

        try:
            page.on("dialog", _accept)
            _SILENT_DIALOG_PAGES.add(pid)
        except Exception:
            pass
        try:
            await page.context.add_init_script(
                """() => {
                  try {
                    window.confirm = () => true;
                    window.alert = () => undefined;
                    window.prompt = (m, d) => (d == null ? '' : String(d));
                  } catch (e) {}
                }"""
            )
        except Exception:
            pass
    # Current document (init_script only applies to later navigations)
    try:
        await page.evaluate(
            """() => {
              try {
                window.confirm = () => true;
                window.alert = () => undefined;
                window.prompt = (m, d) => (d == null ? '' : String(d));
              } catch (e) {}
            }"""
        )
    except Exception:
        pass


async def launch_persistent(
    profile_path: str | Path,
    *,
    headless: bool = False,
    locale: str = "ko-KR",
    extra_args: list[str] | None = None,
    foreground: bool = False,
) -> tuple[Any, BrowserContext, Page]:
    """Start Chromium persistent context and return (playwright, context, page).

    By default the window starts minimized and is not brought to front, so
    hang / reprice / hide automation stays in the background. Pass
    ``foreground=True`` for login flows that need a visible browser.
    """
    headless = _want_headless(headless)
    Path(profile_path).mkdir(parents=True, exist_ok=True)
    # Stale lock can block relaunch after a crash
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        lock = Path(profile_path) / name
        try:
            if lock.exists():
                lock.unlink()
        except OSError:
            pass

    pw = await async_playwright().start()
    args = [
        "--disable-blink-features=AutomationControlled",
    ]
    if foreground and not headless:
        args.append("--start-maximized")
    elif not headless:
        # Keep automation quiet; login can restore via show_browser_window
        args.append("--start-minimized")
    if extra_args:
        args.extend(extra_args)
    try:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_path),
            headless=headless,
            viewport={"width": 1400, "height": 900},
            locale=locale,
            args=args,
        )
    except Exception:
        await pw.stop()
        raise

    page = context.pages[0] if context.pages else await context.new_page()
    if not headless:
        if foreground:
            await show_browser_window(page)
        else:
            await hide_browser_window(page)
        # Always stub confirm for automation (login still works; no confirm UX needed)
        await silence_native_dialogs(page)
    return pw, context, page
