"""Ensure refresh_orders attaches browser without force relaunch."""

import asyncio
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from main import Engine


class _TrackAdapter:
    """Minimal adapter stub that records ensure_browser(force=...)."""

    def __init__(self, *, alive: bool = False, attach_ok: bool = False) -> None:
        self.profile_path = Path("/tmp/guadan-test-itemmania")
        self._context = MagicMock() if alive else None
        self._page = MagicMock() if alive else None
        self._pw = None
        self.calls: list[dict[str, Any]] = []
        self._attach_ok = attach_ok

    async def ensure_browser(
        self,
        headless: bool = False,
        *,
        foreground: bool = False,
        launch: bool = False,
        force: bool = False,
    ) -> bool:
        self.calls.append(
            {
                "headless": headless,
                "foreground": foreground,
                "launch": launch,
                "force": force,
            }
        )
        return self._attach_ok

    async def check_status(self, navigate: bool = False, launch_browser: bool = False):
        return {
            "logged_in": True,
            "username": "test_user",
            "balance": "100",
            "profile_path": str(self.profile_path),
        }

    async def fetch_my_orders(self):
        from adapters.base import MyOrder

        return [
            MyOrder(
                order_id="o1",
                game="塔2",
                title="test",
                quantity="100",
                total_price=1000,
                unit_price=100,
                status="판매중",
            )
        ]


async def _session_alive_true(ctx, page):
    return ctx is not None and page is not None


async def _session_alive_false(ctx, page):
    return False


def test_try_attach_browser_never_force_true():
    async def run():
        engine = Engine.__new__(Engine)
        adapter = _TrackAdapter(attach_ok=True)
        with patch(
            "adapters.browser_util.session_alive",
            new=AsyncMock(side_effect=_session_alive_false),
        ):
            with patch(
                "adapters.browser_util.bind_active_page",
                return_value=None,
            ):
                with patch(
                    "adapters.browser_util.try_reconnect_over_cdp",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "adapters.browser_util.cdp_port_open",
                        return_value=False,
                    ):
                        ok = await engine._try_attach_browser(adapter)
        assert ok is True
        assert len(adapter.calls) == 1
        assert adapter.calls[0]["force"] is False

    asyncio.run(run())


def test_ensure_user_browser_uses_force_true_when_attach_fails():
    async def run():
        engine = Engine.__new__(Engine)
        adapter = _TrackAdapter(attach_ok=False)
        with patch(
            "adapters.browser_util.session_alive",
            new=AsyncMock(side_effect=_session_alive_false),
        ):
            with patch(
                "adapters.browser_util.bind_active_page",
                return_value=None,
            ):
                with patch(
                    "adapters.browser_util.try_reconnect_over_cdp",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "adapters.browser_util.cdp_port_open",
                        return_value=False,
                    ):
                        ok = await engine._ensure_user_browser(adapter)
        assert ok is False
        assert len(adapter.calls) == 2
        assert adapter.calls[0]["force"] is False
        assert adapter.calls[1]["force"] is True

    asyncio.run(run())


def test_refresh_orders_does_not_force_relaunch():
    async def run():
        engine = Engine.__new__(Engine)
        adapter = _TrackAdapter(attach_ok=True)
        engine.adapters = {"itemmania": adapter}
        engine.db = MagicMock()
        engine.db.upsert_account = AsyncMock()
        engine.db.get_account = AsyncMock(return_value={})
        engine.scheduler = MagicMock()
        engine.scheduler.platform_status.return_value = {}
        engine.scheduler._platform_status = {}
        engine.scheduler.log = AsyncMock()
        lock = MagicMock()
        lock.__aenter__ = AsyncMock(return_value=None)
        lock.__aexit__ = AsyncMock(return_value=None)
        engine.scheduler.adapter_lock = MagicMock(return_value=lock)
        engine._fill_my_name = AsyncMock()
        engine._orders_cache = {"itemmania": []}
        engine.broadcast_event = AsyncMock()

        with patch(
            "adapters.browser_util.session_alive",
            new=AsyncMock(side_effect=_session_alive_false),
        ):
            with patch(
                "adapters.browser_util.bind_active_page",
                return_value=None,
            ):
                with patch(
                    "adapters.browser_util.try_reconnect_over_cdp",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "adapters.browser_util.cdp_port_open",
                        return_value=False,
                    ):
                        result = await engine.dispatch(
                            "platform.refresh_orders",
                            {"platform": "itemmania"},
                        )

        assert len(result.get("orders") or []) == 1
        assert adapter.calls
        assert all(c["force"] is False for c in adapter.calls)

    asyncio.run(run())


def test_refresh_orders_fails_gracefully_when_not_attached():
    async def run():
        engine = Engine.__new__(Engine)
        adapter = _TrackAdapter(attach_ok=False)
        engine.adapters = {"itemmania": adapter}
        engine.scheduler = MagicMock()
        engine.scheduler.log = AsyncMock()

        with patch(
            "adapters.browser_util.session_alive",
            new=AsyncMock(side_effect=_session_alive_false),
        ):
            with patch(
                "adapters.browser_util.bind_active_page",
                return_value=None,
            ):
                with patch(
                    "adapters.browser_util.try_reconnect_over_cdp",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "adapters.browser_util.cdp_port_open",
                        return_value=False,
                    ):
                        result = await engine.dispatch(
                            "platform.refresh_orders",
                            {"platform": "itemmania"},
                        )

        assert result.get("logged_in") is False
        assert result.get("error")
        assert all(c["force"] is False for c in adapter.calls)

    asyncio.run(run())
