"""Integration: launch should not leave visible URL as about:blank."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.browser_util import is_blank_url
from adapters.itemmania import ItemmaniaAdapter
from main import Engine


async def main() -> int:
    adapter = ItemmaniaAdapter()
    engine = Engine.__new__(Engine)
    kills: list[str] = []

    def _track_kill(profile):
        kills.append(str(profile))
        from adapters.browser_util import kill_stale_chromium as real

        return real(profile)

    home = "https://www.itemmania.com/"
    ok = await adapter.ensure_browser(
        headless=True,
        foreground=True,
        force=True,
        start_url=home,
    )
    if not ok:
        print("FAIL: ensure_browser returned False")
        return 1

    url = (adapter.page.url or "").strip()
    if is_blank_url(url):
        print("FAIL: still blank after launch:", url)
        await adapter.close()
        return 1
    if "itemmania.com" not in url.lower():
        print("FAIL: unexpected url:", url)
        await adapter.close()
        return 1
    print("ok launch url:", url[:80])

    with patch(
        "adapters.browser_util.kill_stale_chromium",
        side_effect=_track_kill,
    ):
        attached = await engine._try_attach_browser(adapter)
        await adapter.check_status(navigate=True, launch_browser=False)

    url2 = (adapter.page.url or "").strip()
    if kills:
        print("FAIL: kill_stale during refresh path:", kills)
        await adapter.close()
        return 1
    if not attached:
        print("FAIL: attach failed on live session")
        await adapter.close()
        return 1
    if is_blank_url(url2):
        print("FAIL: blank after refresh navigate:", url2)
        await adapter.close()
        return 1
    if "sell_regist" not in url2 and "itemmania.com" not in url2.lower():
        print("WARN: refresh url unexpected:", url2[:80])

    print("ok refresh path: kills=0 url=", url2[:80])
    await adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
