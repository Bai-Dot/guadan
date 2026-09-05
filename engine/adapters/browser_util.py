"""Shared Playwright browser launch helpers (Windows-friendly)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, async_playwright

# Per-platform base CDP ports; offset by instance slot so 多客户端各用各的 Chromium。
_CDP_PORTS: dict[str, int] = {
    "itemmania": 19222,
    "itembay": 19223,
    "dd373": 19224,
}
_CDP_DEFAULT = 19229
# slot 间距须大于平台数量，避免跨 slot 撞端口
_CDP_SLOT_STRIDE = 10
_ENGINE_BASE_PORT = 8765


def instance_slot() -> int:
    """Electron 多开实例位（0..MAX_INSTANCES-1）。"""
    raw = (os.environ.get("GUADAN_INSTANCE_SLOT") or "").strip()
    if raw.isdigit():
        return int(raw)
    # 兼容未传 slot：从引擎端口反推
    port_raw = (os.environ.get("GUADAN_ENGINE_PORT") or "").strip()
    if port_raw.isdigit():
        return max(0, int(port_raw) - _ENGINE_BASE_PORT)
    return 0


def profile_cdp_port(profile_path: str | Path) -> int:
    name = Path(profile_path).name.strip().lower()
    base = _CDP_PORTS.get(name, _CDP_DEFAULT)
    return base + instance_slot() * _CDP_SLOT_STRIDE


def _cdp_endpoint(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def cdp_port_open(port: int) -> bool:
    try:
        with urllib.request.urlopen(
            f"{_cdp_endpoint(port)}/json/version", timeout=1.5
        ):
            return True
    except Exception:
        return False


async def try_reconnect_over_cdp(
    profile_path: str | Path,
) -> tuple[Any, BrowserContext, Page] | None:
    """Attach to Chromium still running for this profile (window open, Python refs lost)."""
    port = profile_cdp_port(profile_path)
    if not cdp_port_open(port):
        return None
    pw = await async_playwright().start()
    try:
        browser = await pw.chromium.connect_over_cdp(
            _cdp_endpoint(port), timeout=5000
        )
        contexts = browser.contexts
        if not contexts:
            await pw.stop()
            return None
        context = contexts[0]
        page = None
        for p in context.pages:
            if not p.is_closed():
                page = p
                break
        if page is None:
            page = (
                context.pages[0]
                if context.pages
                else await context.new_page()
            )
        return pw, context, page
    except Exception:
        try:
            await pw.stop()
        except Exception:
            pass
        return None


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


async def session_alive(
    context: BrowserContext | None, page: Page | None = None
) -> bool:
    """Context + page 均可响应（窗口被关后 context 可能仍误判存活）."""
    if context is None:
        return False
    try:
        p = page
        if p is None:
            pages = context.pages
            if not pages:
                return False
            p = pages[0]
        if p.is_closed():
            return False
        await asyncio.wait_for(p.evaluate("() => true"), timeout=3.0)
        return True
    except Exception:
        return False


def bind_active_page(
    adapter: Any,
    context: BrowserContext | None,
    page: Page | None,
) -> Page | None:
    """Sync adapter._page from context when refs were cleared but Chromium still open."""
    if context is None:
        adapter._page = None
        return None
    adapter._context = context
    p = page
    try:
        if p is None or p.is_closed():
            p = None
            for candidate in context.pages:
                if not candidate.is_closed():
                    p = candidate
                    break
    except Exception:
        p = None
    adapter._page = p
    return p


def is_blank_url(url: str) -> bool:
    u = (url or "").strip().lower()
    return not u or u.startswith("about:") or u in ("chrome://newtab/",)


async def dismiss_restore_bubble(page: Page | None) -> None:
    """Dismiss Chromium crash-restore infobar without clicking 「恢复」."""
    if page is None:
        return
    try:
        await page.keyboard.press("Escape")
    except Exception:
        pass


def mark_profile_clean(profile_path: str | Path) -> None:
    """Avoid Chromium reopening with 'did not shut down correctly' on next launch."""
    root = Path(profile_path)
    variations = root / "Variations"
    try:
        if variations.exists():
            variations.unlink()
    except OSError:
        pass
    prefs = root / "Default" / "Preferences"
    try:
        if not prefs.exists():
            return
        import json

        data = json.loads(prefs.read_text(encoding="utf-8"))
        profile = data.setdefault("profile", {})
        profile["exit_type"] = "Normal"
        data["profile"] = profile
        prefs.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def clear_profile_locks(profile_path: str | Path) -> None:
    """清理 Chromium 残留锁，避免关窗后无法重启."""
    root = Path(profile_path)
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile"):
        lock = root / name
        try:
            if lock.exists():
                lock.unlink()
        except OSError:
            pass


_profile_launch_locks: dict[str, asyncio.Lock] = {}


def profile_launch_lock(profile_path: str | Path) -> asyncio.Lock:
    key = str(Path(profile_path).resolve()).lower()
    lock = _profile_launch_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _profile_launch_locks[key] = lock
    return lock


def kill_stale_chromium(profile_path: str | Path) -> None:
    """Terminate orphaned Chromium processes still using this profile dir."""
    root = str(Path(profile_path).resolve())
    if not root:
        return
    if os.name == "nt":
        _kill_chromium_windows(root)
    else:
        _kill_chromium_posix(root)


def _kill_chromium_windows(profile_root: str) -> None:
    safe = profile_root.replace("'", "''")
    script = f"""
$dir = '{safe}'
Get-CimInstance Win32_Process |
  Where-Object {{
    ($_.Name -eq 'chrome.exe' -or $_.Name -eq 'chromium.exe') -and
    $_.CommandLine -and $_.CommandLine.Contains($dir)
  }} |
  ForEach-Object {{
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  }}
"""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def _kill_chromium_posix(profile_root: str) -> None:
    try:
        subprocess.run(
            ["pkill", "-f", profile_root],
            capture_output=True,
            timeout=10,
        )
    except Exception:
        pass


async def _cleanup_playwright(pw: Any | None) -> None:
    if pw is None:
        return
    try:
        await pw.stop()
    except Exception:
        pass


def wire_browser_session(adapter: Any) -> None:
    """Clear adapter refs when the user closes Chromium (not our close())."""
    ctx = getattr(adapter, "_context", None)
    if ctx is None:
        return

    def _on_close() -> None:
        if getattr(adapter, "_closing_intentionally", False):
            return
        adapter._browser_suppressed = True
        adapter._context = None
        adapter._page = None
        pw = getattr(adapter, "_pw", None)
        adapter._pw = None
        profile = getattr(adapter, "profile_path", None)
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_after_user_closed(pw, profile))
        except RuntimeError:
            if profile:
                kill_stale_chromium(profile)

    try:
        ctx.on("close", _on_close)
    except Exception:
        pass


async def _after_user_closed(pw: Any | None, profile: str | Path | None) -> None:
    await _cleanup_playwright(pw)
    if profile:
        kill_stale_chromium(profile)
        clear_profile_locks(profile)


_window_state: dict[int, str] = {}


async def set_browser_window_state(page: Page, state: str = "minimized") -> None:
    """Set Chromium window state via CDP: normal | minimized | maximized | fullscreen."""
    pid = id(page)
    if _window_state.get(pid) == state:
        return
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
        _window_state[pid] = state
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


def is_execution_context_destroyed(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return (
        "execution context was destroyed" in msg
        or "most likely because of a navigation" in msg
        or "cannot find context with specified id" in msg
        or "target closed" in msg
    )


async def safe_evaluate(
    page: Page,
    expression: str,
    arg: Any = None,
    *,
    retries: int = 2,
) -> Any:
    """``page.evaluate`` with retry when navigation tears down the JS context."""
    last: BaseException | None = None
    for attempt in range(max(1, retries + 1)):
        try:
            if arg is None:
                return await page.evaluate(expression)
            return await page.evaluate(expression, arg)
        except Exception as exc:
            last = exc
            if not is_execution_context_destroyed(exc) or attempt >= retries:
                raise
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            await asyncio.sleep(0.35 * (attempt + 1))
    assert last is not None
    raise last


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
    start_url: str | None = None,
) -> tuple[Any, BrowserContext, Page]:
    """Start Chromium persistent context and return (playwright, context, page).

    By default the window starts minimized and is not brought to front, so
    hang / reprice / hide automation stays in the background. Pass
    ``foreground=True`` for login flows that need a visible browser.
    """
    headless = _want_headless(headless)
    Path(profile_path).mkdir(parents=True, exist_ok=True)
    kill_stale_chromium(profile_path)
    clear_profile_locks(profile_path)
    mark_profile_clean(profile_path)

    pw = await async_playwright().start()
    cdp_port = profile_cdp_port(profile_path)
    args = [
        "--disable-blink-features=AutomationControlled",
        "--disable-session-crashed-bubble",
        "--disable-features=InfiniteSessionRestore,SessionRestore",
        "--no-first-run",
        "--no-default-browser-check",
        f"--remote-debugging-port={cdp_port}",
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
    except Exception as exc:
        await pw.stop()
        msg = str(exc)
        if "Executable doesn't exist" in msg or "chrome.exe" in msg.lower():
            from runtime_paths import playwright_chromium_hint

            raise RuntimeError(
                f"{msg}\n\n{playwright_chromium_hint()}"
            ) from exc
        raise

    page = context.pages[0] if context.pages else await context.new_page()
    await silence_native_dialogs(page)
    if start_url:
        try:
            await page.goto(
                start_url, wait_until="domcontentloaded", timeout=45000
            )
            await dismiss_restore_bubble(page)
        except Exception:
            pass
    if not headless:
        if foreground:
            await show_browser_window(page)
        else:
            await hide_browser_window(page)
    return pw, context, page
