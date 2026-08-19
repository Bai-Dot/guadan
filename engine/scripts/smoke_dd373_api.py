"""Smoke: DD373 ApiGetShopList → ≥5000万累计阈值末单价."""
from __future__ import annotations

import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(__file__).rsplit("\\scripts", 1)[0])

from adapters.dd373 import Dd373Adapter
from core.compare import pick_dd373_unit
from core.pricing import listing_quantity, TA2_MIN_QUANTITY


async def main() -> None:
    ad = Dd373Adapter()
    rows = await ad.fetch_market(
        "https://www.dd373.com/s-r0f5te.html",
        label="塔2",
        servers=["시엘[천족]"],
    )
    dicts = [r.to_dict() for r in rows]
    print("fetched", len(dicts))
    big = [
        r
        for r in dicts
        if listing_quantity(r, platform="dd373") >= TA2_MIN_QUANTITY
    ]
    print(">=5000万", len(big))
    for r in big[:12]:
        print(
            r.get("server"),
            r.get("quantity"),
            "unit",
            (r.get("raw") or {}).get("unit_per_wan"),
            "qty",
            listing_quantity(r, platform="dd373"),
        )
    unit = pick_dd373_unit(dicts, label="塔2", server="시엘[천족]")
    print("pick_dd373_unit", unit)
    print("last_select", getattr(ad, "_last_server_select", None))


if __name__ == "__main__":
    asyncio.run(main())
