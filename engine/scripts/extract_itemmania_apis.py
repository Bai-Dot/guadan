"""Offline extract of Itemmania sell/reprice endpoints from cache + JS."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "profiles" / "itemmania" / "Default" / "Cache" / "Cache_Data"
OUT = ROOT / "data" / "itemmania_api_capture.json"


def main() -> None:
    out: dict = {
        "source": "offline cache + sell_re_reg.js + adapters",
        "endpoints": [],
        "frmSell_fields": [],
        "tradeProcess_actions": [],
    }
    seen: set[tuple[str, str]] = set()

    def add_ep(method: str, path: str, purpose: str, note: str = "") -> None:
        key = (method, path)
        if key in seen:
            return
        seen.add(key)
        out["endpoints"].append(
            {"method": method, "path": path, "purpose": purpose, "note": note}
        )

    add_ep(
        "GET",
        "/myroom/sell/sell_regist.html?strRelationType=regist",
        "挂单列表（판매등록물품）",
    )
    add_ep("GET", "/myroom/sell/sell_regist_view.html?id={trade_id}", "挂单详情")
    add_ep("GET", "/myroom/sell/sell_re_reg.html?id={trade_id}", "改价/재등록 编辑页")
    add_ep(
        "POST",
        "/myroom/sell/sell_re_reg_ok.php",
        "提交改价（frmSell multipart）",
        "改价主接口；需登录 Cookie",
    )
    add_ep(
        "POST",
        "/myroom/sell/sell_regist.php",
        "隐藏/显示/删除",
        "process=hideSelect|hideSelectAll|showSelect|showSelectAll|deleteSelect|deleteSelectAll; trade_id 可选",
    )
    add_ep("POST", "/myroom/sell/sell_re_reg_auto_ok.php", "리스트 재등록(reInsert)提交")
    add_ep(
        "GET",
        "/myroom/batch_goods/index.html",
        "물품 일괄등록（批量上架，不是改价）",
    )

    js_path = ROOT / "data" / "sell_re_reg.js"
    if js_path.exists():
        js = js_path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"url:\s*['\"]([^'\"]+)['\"]", js):
            u = m.group(1)
            method = "POST" if re.search(r"ajax|AJAX", u) else "GET"
            add_ep(method, u, "编辑页辅助请求（sell_re_reg.js）")
        for m in re.finditer(r"\.action\s*=\s*['\"]([^'\"]+)['\"]", js):
            add_ep("POST", m.group(1), "表单 action（sell_re_reg.js）")

    data3 = CACHE / "data_3"
    if data3.exists():
        t = data3.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"flag === ['\"]([^'\"]+)['\"]", t):
            out["tradeProcess_actions"].append(m.group(1))
        for m in re.finditer(r"flag === \"([^\"]+)\"", t):
            out["tradeProcess_actions"].append(m.group(1))
        # also catch 'hideSelectAll' style strings in confirm branches
        for m in re.finditer(
            r"(hideSelectAll|showSelectAll|hideSelect|showSelect|deleteSelectAll|deleteSelect)",
            t,
        ):
            out["tradeProcess_actions"].append(m.group(1))

    # frmSell fields from a cached edit page
    for f in sorted(CACHE.glob("f_*")):
        try:
            c = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if 'name="frmSell"' not in c:
            continue
        names = re.findall(
            r"<(?:input|textarea|select)[^>]*\sname=\"([^\"]+)\"", c, flags=re.I
        )
        seen_n: list[str] = []
        for n in names:
            if n and n not in seen_n:
                seen_n.append(n)
        out["frmSell_fields"] = seen_n
        m = re.search(r"<form[^>]*name=\"frmSell\"[^>]*>", c, flags=re.I)
        out["frmSell_tag"] = m.group(0) if m else ""
        # sample critical values
        sample = {}
        for key in (
            "id",
            "user_goods",
            "user_goods_type",
            "game_code",
            "server_code",
            "user_price",
            "user_division_price",
            "user_quantity",
            "user_quantity_min",
            "user_quantity_max",
            "user_division_unit",
            "gamemoney_unit",
        ):
            mm = re.search(
                rf'<input[^>]*name="{key}"[^>]*value="([^"]*)"', c, flags=re.I
            )
            if not mm:
                mm = re.search(
                    rf'<input[^>]*value="([^"]*)"[^>]*name="{key}"', c, flags=re.I
                )
            if mm:
                sample[key] = mm.group(1)
        out["frmSell_sample_values"] = sample
        break

    # more php refs around myroom/sell
    for f in list(CACHE.glob("f_*"))[:300]:
        try:
            c = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "myroom" not in c and "tradeProcess" not in c:
            continue
        for m in re.finditer(
            r"['\"](/?(?:myroom|_include|_xml|power|lineagem)/[^'\"]+\.php[^'\"]*)['\"]",
            c,
        ):
            path = m.group(1).split("?")[0]
            add_ep("POST", path, "页面引用 php")

    out["tradeProcess_actions"] = sorted(set(out["tradeProcess_actions"]))
    out["summary"] = {
        "host": "https://www.itemmania.com",
        "auth": "浏览器登录 Cookie（与 Playwright profile 相同）",
        "reprice": {
            "step1_GET": "https://www.itemmania.com/myroom/sell/sell_re_reg.html?id={id}",
            "step2_POST": "https://www.itemmania.com/myroom/sell/sell_re_reg_ok.php",
            "content_type": "multipart/form-data",
            "form_name": "frmSell",
            "price_fields": {
                "division(분할)": "user_division_price",
                "general(일반)": "user_price",
            },
            "before_submit_js": "makeBeforeData(frm) 规范化数量字段",
            "no_json_rest": True,
            "no_bulk_price_api": True,
        },
        "visibility": {
            "POST": "https://www.itemmania.com/myroom/sell/sell_regist.php",
            "fields": {
                "process": "hideSelectAll / showSelectAll / hideSelect / showSelect / deleteSelectAll / deleteSelect",
                "trade_id": "单条操作时填写",
            },
            "js": "tradeProcess(flag, tid) → confirm → tradeProcessSubmit → frmList.submit()",
        },
    }

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("endpoints", len(out["endpoints"]))
    print("frmSell_fields", len(out["frmSell_fields"]))
    print("tradeProcess", out["tradeProcess_actions"])
    print("wrote", OUT)
    for e in out["endpoints"][:20]:
        print(f"{e['method']:4} {e['path']}  # {e['purpose']}")


if __name__ == "__main__":
    main()
