"""DD373 官方比例商品 API（无需浏览器抓页）.

文档: https://kf.dd373.com/helpdetail/dc862c7b70d74880968d2386e544b5bf.html
区服: https://kf.dd373.com/helpdetail/e5675fb48f6a42e4a59ae5712b132965.html
"""

from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
from typing import Any

from core.compare import normalize_server_key
from core.market_align import faction_region_for_server, is_world_exchange_server

GAME_API = "https://game.dd373.com"
GOODS_API = "https://goods.dd373.com/Api/Goods/UserCenter/ApiGetShopList"

# URL slug / Identify → 游戏
GAME_IDENTIFY: dict[str, str] = {
    "塔2": "r0f5te",
    "天堂经典": "q0kacj",
    "sol": "a9bc2a",
}

# 比例类商品类型名（GameGoodsType.Name）
SHOP_TYPE_NAME: dict[str, str] = {
    "塔2": "基纳",
    "天堂经典": "游戏币",
    "sol": "钻石",
}

# 韩服游戏区名
REGION_BY_FACTION: dict[str, str] = {
    "天族（韩服）": "天族（韩服）",
    "魔族（韩服）": "魔族（韩服）",
    "韩服": "韩服",
}


def _http_get_json(url: str, timeout: float = 25.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; guadan/1.0)",
            "Referer": "https://www.dd373.com/",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def http_get_json(url: str, timeout: float = 25.0) -> dict[str, Any]:
    return await asyncio.to_thread(_http_get_json, url, timeout)


def _ok_data(payload: dict[str, Any]) -> Any:
    if str(payload.get("StatusCode")) != "0":
        return None
    sd = payload.get("StatusData") or {}
    if str(sd.get("ResultCode")) != "0":
        return None
    return sd.get("ResultData")


class Dd373ApiClient:
    """Resolve game/region/server IDs and fetch ratio shop lists."""

    def __init__(self) -> None:
        self._game_cache: dict[str, dict[str, Any]] = {}
        self._shop_cache: dict[str, str] = {}
        self._region_cache: dict[str, list[dict[str, Any]]] = {}
        self._server_cache: dict[str, list[dict[str, Any]]] = {}

    async def resolve_game(self, label: str) -> dict[str, Any] | None:
        label = label or ""
        if label in self._game_cache:
            return self._game_cache[label]
        identify = GAME_IDENTIFY.get(label)
        if not identify:
            return None
        # keyword 对中文更稳；再用 Identify 精确匹配
        keywords = {
            "塔2": "永恒之塔2",
            "天堂经典": "天堂:经典版",
            "sol": "SOL:enchant",
        }
        kw = keywords.get(label, label)
        url = f"{GAME_API}/api/game/list?keyword={urllib.parse.quote(kw)}"
        data = _ok_data(await http_get_json(url))
        rows = list(data or [])
        hit = next((x for x in rows if (x.get("Identify") or "") == identify), None)
        if not hit and rows:
            hit = rows[0]
        if not hit:
            return None
        self._game_cache[label] = hit
        return hit

    async def resolve_shop_type_id(self, game_id: str, label: str) -> str | None:
        key = f"{game_id}|{label}"
        if key in self._shop_cache:
            return self._shop_cache[key]
        want = SHOP_TYPE_NAME.get(label, "游戏币")
        url = f"{GAME_API}/Api/GameGoodsType/List?parentId={game_id}"
        data = _ok_data(await http_get_json(url)) or {}
        types = list(data.get("GameGoodsType") or [])
        hit = next((t for t in types if (t.get("Name") or "") == want), None)
        if not hit:
            # 回退：Property=游戏币
            hit = next(
                (t for t in types if (t.get("Property") or "") == "游戏币"),
                None,
            )
        if not hit:
            return None
        tid = str(hit.get("Id") or "")
        if tid:
            self._shop_cache[key] = tid
        return tid or None

    async def list_regions(self, game_id: str) -> list[dict[str, Any]]:
        if game_id in self._region_cache:
            return self._region_cache[game_id]
        url = f"{GAME_API}/Api/GameOther/List?parentId={game_id}"
        data = _ok_data(await http_get_json(url)) or {}
        rows = list(data.get("GameOther") or [])
        self._region_cache[game_id] = rows
        return rows

    async def list_servers(self, region_id: str) -> list[dict[str, Any]]:
        if region_id in self._server_cache:
            return self._server_cache[region_id]
        url = f"{GAME_API}/Api/GameOther/List?parentId={region_id}"
        data = _ok_data(await http_get_json(url)) or {}
        rows = list(data.get("GameOther") or [])
        self._server_cache[region_id] = rows
        return rows

    def _pick_region(
        self,
        regions: list[dict[str, Any]],
        *,
        label: str,
        server: str | None = None,
        region_name: str | None = None,
    ) -> dict[str, Any] | None:
        if region_name:
            hit = next(
                (r for r in regions if (r.get("Name") or "") == region_name),
                None,
            )
            if hit:
                return hit
        if label == "天堂经典":
            return next(
                (r for r in regions if (r.get("Name") or "") == "韩服"),
                None,
            )
        if label == "sol":
            # sol：一级「游戏区」即服组（칼테온…），按挂单服名匹配
            if server:
                key = normalize_server_key(server)
                for r in regions:
                    if normalize_server_key(str(r.get("Name") or "")) == key:
                        return r
                    # 칼테온2 → 칼테온
                    rn = normalize_server_key(str(r.get("Name") or ""))
                    if key and rn and (key.startswith(rn) or rn.startswith(key)):
                        return r
            return regions[0] if regions else None
        fac = faction_region_for_server(server or "") if server else None
        if fac:
            hit = next((r for r in regions if (r.get("Name") or "") == fac), None)
            if hit:
                return hit
        # 默认韩服阵营
        for name in ("天族（韩服）", "魔族（韩服）", "韩服"):
            hit = next((r for r in regions if (r.get("Name") or "") == name), None)
            if hit:
                return hit
        return regions[0] if regions else None

    def _pick_server(
        self,
        servers: list[dict[str, Any]],
        hang_server: str,
    ) -> dict[str, Any] | None:
        key = normalize_server_key(hang_server)
        if not key:
            return None
        for s in servers:
            name = str(s.get("Name") or "")
            if normalize_server_key(name) == key:
                return s
        # 宽松：挂单키包含在服名韩文键中
        for s in servers:
            name = str(s.get("Name") or "")
            sk = normalize_server_key(name)
            if sk and (key in sk or sk in key):
                return s
        return None

    async def game_other_ids_for_servers(
        self,
        *,
        label: str,
        game_id: str,
        servers: list[str] | None,
    ) -> list[tuple[str, str]]:
        """Return [(GameOtherId, display_server_name), ...]."""
        regions = await self.list_regions(game_id)
        out: list[tuple[str, str]] = []
        seen: set[str] = set()

        def add(other_id: str, display: str) -> None:
            if other_id and other_id not in seen:
                seen.add(other_id)
                out.append((other_id, display))

        hang = list(servers or [])
        if not hang:
            # 无挂单服：拉全部韩服区下全部服
            if label == "sol":
                for reg in regions:
                    kids = await self.list_servers(str(reg["Id"]))
                    for s in kids:
                        add(f"{reg['Id']}_{s['Id']}", str(s.get("Name") or ""))
            elif label == "天堂经典":
                reg = self._pick_region(regions, label=label, region_name="韩服")
                if reg:
                    for s in await self.list_servers(str(reg["Id"])):
                        add(f"{reg['Id']}_{s['Id']}", str(s.get("Name") or ""))
            else:
                for rname in ("天族（韩服）", "魔族（韩服）"):
                    reg = self._pick_region(regions, label=label, region_name=rname)
                    if not reg:
                        continue
                    for s in await self.list_servers(str(reg["Id"])):
                        add(f"{reg['Id']}_{s['Id']}", str(s.get("Name") or ""))
            return out

        # 按阵营分组
        groups: dict[str, list[str]] = {}
        for s in hang:
            if label == "天堂经典":
                fac = "韩服"
            elif label == "sol":
                fac = "sol"
            else:
                fac = faction_region_for_server(s) or "_any"
            groups.setdefault(fac, []).append(s)

        for fac, servs in groups.items():
            world_only = all(is_world_exchange_server(x) for x in servs)
            concrete = [x for x in servs if not is_world_exchange_server(x)]

            if label == "sol":
                for s in concrete or servs:
                    reg = self._pick_region(regions, label=label, server=s)
                    if not reg:
                        continue
                    kids = await self.list_servers(str(reg["Id"]))
                    hit = self._pick_server(kids, s)
                    if hit:
                        add(
                            f"{reg['Id']}_{hit['Id']}",
                            str(hit.get("Name") or s),
                        )
                    elif kids:
                        # 服组下全部频道
                        for k in kids:
                            add(
                                f"{reg['Id']}_{k['Id']}",
                                str(k.get("Name") or ""),
                            )
                continue

            region_names: list[str]
            if fac in ("天族（韩服）", "魔族（韩服）", "韩服"):
                region_names = [fac]
            elif fac == "_any":
                region_names = (
                    ["韩服"]
                    if label == "天堂经典"
                    else ["天族（韩服）", "魔族（韩服）"]
                )
            else:
                region_names = [fac]

            for rname in region_names:
                reg = self._pick_region(regions, label=label, region_name=rname)
                if not reg:
                    continue
                kids = await self.list_servers(str(reg["Id"]))
                # 世界交易所：该阵营全部服
                if world_only or (not concrete and any(is_world_exchange_server(x) for x in servs)):
                    for k in kids:
                        add(f"{reg['Id']}_{k['Id']}", str(k.get("Name") or ""))
                    continue
                for s in concrete:
                    hit = self._pick_server(kids, s)
                    if hit:
                        add(
                            f"{reg['Id']}_{hit['Id']}",
                            str(hit.get("Name") or s),
                        )
                # 同阵营另有世界单：再并入全服
                if any(is_world_exchange_server(x) for x in servs) and concrete:
                    for k in kids:
                        add(f"{reg['Id']}_{k['Id']}", str(k.get("Name") or ""))
        return out

    async def fetch_shop_list(
        self,
        *,
        game_id: str,
        game_other_id: str,
        shop_type_id: str,
    ) -> list[dict[str, Any]]:
        qs = urllib.parse.urlencode(
            {
                "gameid": game_id,
                "GameOtherId": game_other_id,
                "GameShopTypeId": shop_type_id,
            }
        )
        url = f"{GOODS_API}?{qs}"
        data = _ok_data(await http_get_json(url))
        if data is None:
            return []
        return list(data or [])


def shop_row_to_listing_fields(
    row: dict[str, Any],
    *,
    server: str,
    label: str,
) -> dict[str, Any]:
    """Map ApiGetShopList row → fields for Listing."""
    try:
        amount = float(row.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0.0
    try:
        single = float(row.get("singleprice") or 0)
    except (TypeError, ValueError):
        single = 0.0
    try:
        price = float(row.get("price") or 0)
    except (TypeError, ValueError):
        price = 0.0
    try:
        number = int(float(row.get("number") or 1))
    except (TypeError, ValueError):
        number = 1

    unit_name = str(row.get("unit") or "")
    # 万基纳 / 万金 → amount 为「万」；钻石等 → amount 为件数
    if "万" in unit_name:
        qty_text = f"{_fmt_num(amount)}万"
        title = f"{_fmt_num(amount)}{unit_name}={_fmt_num(price)}元"
        qty_abs = int(round(amount * 10_000))
    else:
        qty_text = f"{_fmt_num(amount)}{unit_name or '个'}"
        title = f"{_fmt_num(amount)}{unit_name}={_fmt_num(price)}元"
        qty_abs = int(round(amount))

    unit_per_wan = single
    unit_price = int(round(single * 10_000)) if single > 0 else 0
    shopno = str(row.get("shopno") or "")
    return {
        "title": title,
        "seller": "-",
        "rating": "-",
        "quantity": qty_text,
        "total_price": int(round(price)),
        "unit_price": unit_price,
        "time": "-",
        "order_id": shopno,
        "server": server,
        "item_type": SHOP_TYPE_NAME.get(label, "游戏币"),
        "raw": {
            "shopno": shopno,
            "trade": row.get("trade"),
            "number": number,
            "unit": unit_name,
            "amount": amount,
            "singleprice": single,
            "price": price,
            "unit_per_wan": unit_per_wan,
            "qty_abs": qty_abs,
            "game_label": label,
            "source": "ApiGetShopList",
            "full_text": title,
        },
    }


def _fmt_num(n: float | int) -> str:
    try:
        x = float(n)
    except (TypeError, ValueError):
        return "0"
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.4f}".rstrip("0").rstrip(".")
