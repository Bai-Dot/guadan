"""Capture Itemmania sell edit / reprice HTTP endpoints from a live session.

Opens sell list → edit page, hooks request/response, optionally dry POSTs via
FormData+fetch (no permanent price change if we restore). Writes:
  engine/data/itemmania_api_capture.json
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.itemmania import ItemmaniaAdapter

OUT = ROOT / "data" / "itemmania_api_capture.json"


def _p(*args) -> None:
    try:
        print(*args)
    except UnicodeEncodeError:
        print(*(str(a).encode("utf-8", "replace").decode("utf-8") for a in args))


async def main() -> None:
    ad = ItemmaniaAdapter()
    await ad.ensure_browser(headless=False)
    page = ad.page
    captured: list[dict] = []

    def _interesting(url: str) -> bool:
        u = (url or "").lower()
        keys = (
            "sell_re_reg",
            "sell_regist",
            "myroom/sell",
            "ajax",
            "_include",
            "trade",
            "gamemoney",
            "batch",
            "price",
            "premium",
            "ok.php",
            ".php",
            ".xml",
        )
        return any(k in u for k in keys) and "google" not in u and "doubleclick" not in u

    async def on_request(req) -> None:  # type: ignore[no-untyped-def]
        try:
            url = req.url or ""
            if not _interesting(url):
                return
            post = ""
            try:
                post = (req.post_data or "")[:2000]
            except Exception:
                post = ""
            captured.append(
                {
                    "phase": "request",
                    "method": req.method,
                    "url": url,
                    "resource": req.resource_type,
                    "headers": {
                        k: v
                        for k, v in (req.headers or {}).items()
                        if k.lower()
                        in (
                            "content-type",
                            "referer",
                            "origin",
                            "x-requested-with",
                            "accept",
                        )
                    },
                    "post_data_head": post,
                }
            )
        except Exception:
            pass

    async def on_response(resp) -> None:  # type: ignore[no-untyped-def]
        try:
            url = resp.url or ""
            if not _interesting(url):
                return
            body_head = ""
            ctype = (resp.headers or {}).get("content-type", "")
            if "json" in ctype or "text" in ctype or "html" in ctype or "xml" in ctype:
                try:
                    body_head = (await resp.text())[:800]
                except Exception:
                    body_head = ""
            captured.append(
                {
                    "phase": "response",
                    "status": resp.status,
                    "url": url,
                    "content_type": ctype,
                    "body_head": body_head,
                }
            )
        except Exception:
            pass

    page.on("request", on_request)
    page.on("response", on_response)

    status = await ad.check_status(navigate=True)
    _p("login", status)

    await ad._goto_sell_list(1)
    await asyncio.sleep(1.0)

    # pick first order id from list
    oid = await page.evaluate(
        """() => {
          const html = document.documentElement.innerHTML || '';
          const m = html.match(/sell_regist_view\\.html\\?id=(\\d{10,})/i)
            || html.match(/sell_re_reg\\.html\\?id=(\\d{10,})/i)
            || html.match(/tradeProcess\\('hideSelect',\\s*'(\\d{10,})'/);
          return m ? m[1] : '';
        }"""
    )
    _p("order_id", oid)
    if not oid:
        OUT.write_text(
            json.dumps(
                {"ok": False, "err": "no order id", "login": status, "captured": captured},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print("wrote", OUT)
        return

    edit_url = f"https://www.itemmania.com/myroom/sell/sell_re_reg.html?id={oid}"
    await page.goto(edit_url, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(1.2)

    # Snapshot form meta + discover submit JS endpoints from page source
    meta = await page.evaluate(
        """() => {
          const frm = document.forms.frmSell
            || document.querySelector('form#frmSell, form[name=frmSell]');
          const fields = {};
          if (frm) {
            const fd = new FormData(frm);
            for (const [k, v] of fd.entries()) {
              if (typeof v === 'string') fields[k] = v.slice(0, 120);
            }
          }
          const scripts = Array.from(document.scripts || [])
            .map(s => s.src || '')
            .filter(Boolean)
            .slice(0, 40);
          const html = document.documentElement.innerHTML || '';
          const php = [...html.matchAll(/['\"]([^'\"]+\\.php[^'\"]*)['\"]/g)]
            .map(m => m[1])
            .filter((u, i, a) => a.indexOf(u) === i)
            .filter(u => /sell|trade|ajax|reg|price|premium|ok/i.test(u))
            .slice(0, 80);
          return {
            url: location.href,
            form_action: frm ? (frm.getAttribute('action') || '') : '',
            form_method: frm ? (frm.method || '') : '',
            form_enctype: frm ? (frm.enctype || '') : '',
            field_names: Object.keys(fields),
            fields_sample: fields,
            script_srcs: scripts,
            php_refs: php,
            has_makeBeforeData: typeof makeBeforeData === 'function',
            has_tradeProcess: typeof tradeProcess === 'function',
          };
        }"""
    )
    _p("form_action", meta.get("form_action"), "enctype", meta.get("form_enctype"))
    _p("fields", len(meta.get("field_names") or []))
    _p("php_refs", meta.get("php_refs"))

    # Probe submit path WITHOUT permanently changing price: restore after
    probe = await page.evaluate(
        """async () => {
          const out = {
            ok: false,
            err: '',
            request_url: '',
            response_url: '',
            status: 0,
            method: 'POST',
            content_type: '',
            body_head: '',
            restored: false,
          };
          const frm = document.forms.frmSell
            || document.querySelector('form#frmSell, form[name=frmSell]');
          if (!frm) { out.err = 'no form'; return out; }
          const priceEl = document.getElementById('user_division_price')
            || document.getElementById('user_price')
            || frm.querySelector('[name=user_division_price], [name=user_price]');
          if (!priceEl) { out.err = 'no price'; return out; }
          const old = priceEl.value;
          // bump by 0 then restore — just exercise makeBeforeData + FormData build
          try {
            if (typeof makeBeforeData === 'function') makeBeforeData(frm);
          } catch (e) {}
          const fd = new FormData(frm);
          // Do NOT actually POST a price change in probe by default.
          // Instead return the would-be payload summary.
          const keys = [];
          for (const [k, v] of fd.entries()) {
            if (typeof v === 'string') keys.push([k, v.slice(0, 80)]);
          }
          out.ok = true;
          out.err = 'dry-run-no-post';
          out.form_keys = keys.map(x => x[0]);
          out.form_sample = Object.fromEntries(keys.slice(0, 40));
          out.action = frm.action || 'sell_re_reg_ok.php';
          out.enctype = frm.enctype || '';
          priceEl.value = old;
          out.restored = true;
          return out;
        }"""
    )
    _p("probe", {k: probe.get(k) for k in ("ok", "err", "action", "enctype")})

    # Also list sell_regist.php tradeProcess endpoints from list page JS
    await ad._goto_sell_list(1)
    await asyncio.sleep(0.8)
    list_meta = await page.evaluate(
        """() => {
          const html = document.documentElement.innerHTML || '';
          const php = [...html.matchAll(/['\"]([^'\"]+\\.php[^'\"]*)['\"]/g)]
            .map(m => m[1])
            .filter((u, i, a) => a.indexOf(u) === i)
            .filter(u => /sell|trade|ajax|reg|hide|show|delete|ok/i.test(u))
            .slice(0, 80);
          const onclicks = Array.from(document.querySelectorAll('[onclick]'))
            .map(el => (el.getAttribute('onclick') || '').trim())
            .filter(Boolean)
            .filter((u, i, a) => a.indexOf(u) === i)
            .slice(0, 40);
          return {
            url: location.href,
            php_refs: php,
            onclicks,
            has_tradeProcess: typeof tradeProcess === 'function',
            has_tradeProcessSubmit: typeof tradeProcessSubmit === 'function',
          };
        }"""
    )

    # Deduplicate captured network by method+url
    seen = set()
    net = []
    for row in captured:
        key = (row.get("phase"), row.get("method"), row.get("url"), row.get("status"))
        if key in seen:
            continue
        seen.add(key)
        net.append(row)

    endpoints = []
    for row in net:
        if row.get("phase") != "request":
            continue
        endpoints.append(
            {
                "method": row.get("method"),
                "url": row.get("url"),
                "resource": row.get("resource"),
                "content_type": (row.get("headers") or {}).get("content-type", ""),
            }
        )

    result = {
        "ok": True,
        "login": status,
        "order_id": oid,
        "edit_meta": meta,
        "submit_probe": probe,
        "list_meta": list_meta,
        "network_endpoints": endpoints,
        "network_raw": net[-80:],
        "summary": {
            "reprice_submit": "POST /myroom/sell/sell_re_reg_ok.php (multipart frmSell)",
            "reprice_edit_page": "GET /myroom/sell/sell_re_reg.html?id={id}",
            "reprice_view_page": "GET /myroom/sell/sell_regist_view.html?id={id}",
            "visibility_submit": "POST /myroom/sell/sell_regist.php (process=hideSelectAll|showSelectAll|...)",
            "notes": [
                "No JSON REST bulk-price API observed.",
                "Price change = full frmSell multipart POST to sell_re_reg_ok.php.",
                "Hide/show/delete = sell_regist.php via tradeProcess / tradeProcessSubmit.",
            ],
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    _p("wrote", OUT)
    _p("endpoints:")
    for e in endpoints[:30]:
        _p(" ", e.get("method"), e.get("url"))


if __name__ == "__main__":
    asyncio.run(main())
