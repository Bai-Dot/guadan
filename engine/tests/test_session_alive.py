"""session_alive must work with installed Playwright Python API."""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.browser_util import launch_persistent, session_alive


def test_session_alive_after_launch():
    async def run():
        profile = Path("data/profiles/_pytest_session_alive")
        pw, ctx, page = await launch_persistent(
            profile,
            headless=True,
            start_url="https://www.itemmania.com/",
        )
        try:
            assert await session_alive(ctx, page) is True
        finally:
            await ctx.close()
            await pw.stop()

    asyncio.run(run())
