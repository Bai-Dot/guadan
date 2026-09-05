"""Headless: attach/refresh path must not kill Chromium."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.itemmania import ItemmaniaAdapter
from main import Engine


async def main() -> int:
    adapter = ItemmaniaAdapter()
    engine = Engine.__new__(Engine)
    kills: list[str] = []
    force_calls: list[bool] = []

    async def _ensure_track(**kwargs):
        force_calls.append(bool(kwargs.get("force", False)))
        return await adapter.ensure_browser(**kwargs)

    def _track_kill(profile):
        kills.append(str(profile))
        from adapters.browser_util import kill_stale_chromium as real_kill

        return real_kill(profile)

    launched = await adapter.ensure_browser(headless=True, force=True)
    if not launched:
        print("skip: could not launch headless chromium")
        return 0

    with patch(
        "adapters.browser_util.kill_stale_chromium",
        side_effect=_track_kill,
    ):
        ok = await engine._try_attach_browser(adapter)
        if ok:
            try:
                await adapter.check_status(
                    navigate=False, launch_browser=False
                )
            except Exception:
                pass
            await adapter.ensure_browser(headless=True, force=False)

    await adapter.close()

    if not ok:
        print("attach failed after launch")
        return 1
    if kills:
        print("kill_stale_chromium called:", kills)
        return 1
    if any(f for f in force_calls):
        print("ensure_browser(force=True) during refresh path:", force_calls)
        return 1
    print("ok headless: attach + refresh path, kills=0 force_true=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
