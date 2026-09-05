"""Itemmania market scrape mixin."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from playwright.async_api import Page

from adapters.base import Listing, MyOrder
from adapters.parse_util import parse_int as _parse_int
from core.orders import is_row_hidden
from core.pricing import mania_round_price


class ItemmaniaMarketMixin:
    async def _apply_market_filters(self) -> None:
        """Click 게임머니 tab + 낮은가격순 (list page filters)."""
        page = self.page
        # 1) 게임머니 — button.tab_bx[data-value=money]
        try:
            clicked = await page.evaluate(
                """() => {
                  const btn = document.querySelector('button.tab_bx[data-value="money"]');
                  if (!btn) return false;
                  if (btn.classList.contains('selected') || btn.classList.contains('active')) {
                    return 'already';
                  }
                  btn.click();
                  return true;
                }"""
            )
            if clicked and clicked != "already":
                await asyncio.sleep(0.7)
        except Exception:
            pass
        # fallback: radio search_goods=money in header
        try:
            await page.evaluate(
                """() => {
                  const inp = document.querySelector(
                    'input[name="search_goods"][value="money"]'
                  );
                  if (!inp || inp.checked) return false;
                  const label = inp.closest('label') || inp;
                  label.click();
                  return true;
                }"""
            )
        except Exception:
            pass
        # 2) 낮은가격순 — button[data-type=1]
        try:
            clicked = await page.evaluate(
                """() => {
                  const btn = document.querySelector(
                    '#opt_list button[data-type="1"], button[data-type="1"]'
                  );
                  if (!btn) return false;
                  if (btn.classList.contains('active')) return 'already';
                  btn.click();
                  return true;
                }"""
            )
            if clicked and clicked != "already":
                await asyncio.sleep(0.6)
        except Exception:
            pass

    async def _select_servers(self, servers: list[str]) -> dict[str, Any]:
        """Exact-select server chips in #search_server_list.

        Prefer full labels like '월드거래소(마족)' / '루드라(마족)'.
        Clear 서버전체 and other chips first so market is not mixed.
        """
        result: dict[str, Any] = {
            "ok": False,
            "opened": True,
            "selected": [],
            "applied": True,
            "error": "",
            "keys": [],
            "checked_after": [],
        }
        # Keep FULL display names (with 마족/천족); do not strip to bare name
        keys: list[str] = []
        for s in servers or []:
            full = (s or "").strip()
            if not full:
                continue
            if full not in keys:
                keys.append(full)
        result["keys"] = keys
        if not keys:
            result["error"] = "empty servers"
            return result

        # Expand server list if collapsed ("전체 서버 보기")
        try:
            for sel in (
                "button.server-toggles",
                "a:has-text('전체 서버')",
                "button:has-text('전체 서버')",
            ):
                toggle = self.page.locator(sel)
                if await toggle.count() > 0:
                    txt = ""
                    try:
                        txt = await toggle.first.inner_text(timeout=500)
                    except Exception:
                        pass
                    # If it says 닫기, list is already open
                    if "닫기" in (txt or ""):
                        break
                    await toggle.first.click(timeout=2000)
                    await asyncio.sleep(0.5)
                    break
        except Exception:
            pass

        selected: list[str] = []
        try:
            hit = await self.page.evaluate(
                """(wantList) => {
                  const norm = (t) => (t || '').replace(/\\s+/g, ' ').trim();
                  const root = document.querySelector('#search_server_list')
                    || document.querySelector('.search_server_row');
                  if (!root) return { ok: false, error: 'no #search_server_list', out: [], checked: [] };

                  const factionOf = (s) => {
                    if (/마족/.test(s)) return '마족';
                    if (/천족/.test(s)) return '천족';
                    return '';
                  };
                  const baseOf = (s) => norm(s).replace(/\\s*[(\\[][^)\\]]*[)\\]]\\s*$/, '').trim();

                  const clickLab = (lab) => {
                    const forId = lab.getAttribute('for') || '';
                    const inp = forId ? document.getElementById(forId) : lab.querySelector('input');
                    if (inp) {
                      // force off/on via click only when state differs
                      return inp;
                    }
                    lab.click();
                    return null;
                  };

                  // 1) Uncheck EVERYTHING including 서버전체
                  const inputs = Array.from(root.querySelectorAll('input[type=checkbox], input[type=radio]'));
                  for (const inp of inputs) {
                    if (inp.checked) {
                      const lab = root.querySelector('label[for=\"' + inp.id + '\"]') || inp.closest('label') || inp;
                      lab.click();
                    }
                  }

                  const labels = Array.from(root.querySelectorAll('label'));
                  const out = [];
                  const used = new Set();

                  for (const want of wantList) {
                    const w = norm(want);
                    if (!w) continue;
                    const wBase = baseOf(w);
                    const wFac = factionOf(w);

                    // Pass1: exact full label
                    let best = null;
                    let bestScore = 99;
                    for (const lab of labels) {
                      const t = norm(lab.innerText || lab.textContent || '');
                      if (!t || t === '서버전체' || t === '천족' || t === '마족' || t.length > 40) continue;
                      const forId = lab.getAttribute('for') || '';
                      if (forId === 'row_server') continue;
                      if (used.has(forId || t)) continue;
                      let score = 99;
                      if (t === w) score = 0;
                      else if (wFac && t === wBase + '(' + wFac + ')') score = 0;
                      else if (baseOf(t) === wBase && factionOf(t) === wFac && wFac) score = 1;
                      else if (!wFac && baseOf(t) === wBase) score = 3; // bare name, last resort
                      else continue;
                      if (score < bestScore) {
                        bestScore = score;
                        best = lab;
                      }
                    }
                    if (!best) continue;
                    const forId = best.getAttribute('for') || '';
                    const mark = forId || norm(best.innerText);
                    if (used.has(mark)) continue;
                    used.add(mark);
                    const inp = forId ? document.getElementById(forId) : null;
                    if (inp && !inp.checked) {
                      best.click();
                    } else if (!inp) {
                      best.click();
                    } else if (inp && inp.checked) {
                      // already on
                    }
                    out.push(norm(best.innerText));
                  }

                  // 2) Ensure 서버전체 is OFF
                  const all = root.querySelector('#row_server');
                  if (all && all.checked) {
                    const lab = root.querySelector('label[for=\"row_server\"]') || all;
                    lab.click();
                  }

                  // 3) Snapshot checked chips (exclude 서버전체)
                  const checked = [];
                  for (const inp of root.querySelectorAll('input[type=checkbox], input[type=radio]')) {
                    if (!inp.checked) continue;
                    if (inp.id === 'row_server') continue;
                    const lab = root.querySelector('label[for=\"' + inp.id + '\"]');
                    const t = norm(lab ? lab.innerText : inp.value);
                    if (t && t !== '서버전체') checked.push(t);
                  }
                  return {
                    ok: out.length > 0,
                    out,
                    checked,
                    allOn: !!(all && all.checked),
                    error: out.length ? '' : 'no exact server chip',
                  };
                }""",
                keys,
            )
            if isinstance(hit, dict):
                selected = [str(x) for x in (hit.get("out") or []) if x]
                result["checked_after"] = list(hit.get("checked") or [])
                result["error"] = str(hit.get("error") or "")
                if hit.get("allOn"):
                    result["error"] = (result["error"] + "; 서버전체 still on").strip("; ")
                await asyncio.sleep(1.2)
            elif hit:
                selected = [str(x) for x in hit if x]
                await asyncio.sleep(1.2)
        except Exception as exc:
            result["error"] = str(exc)[:160]

        result["selected"] = selected
        result["ok"] = bool(selected)
        if not selected and not result["error"]:
            result["error"] = "no server chip clicked"
        return result

    async def _scrape_market_listings(
        self, html: str | None = None
    ) -> list[dict[str, Any]]:
        """Scrape market list cards from live DOM or HTML string."""
        listings = await self.page.evaluate(
            """(htmlArg) => {
              let document = window.document;
              if (typeof htmlArg === 'string') {
                document = new DOMParser().parseFromString(htmlArg || '', 'text/html');
              }
              const textOf = (el) => {
                if (!el) return '';
                return String(el.innerText || el.textContent || '')
                  .replace(/\\s+/g, ' ').trim();
              };
              try {
              const rows = [];
              const push = (obj) => {
                if (rows.length >= 80) return;
                rows.push(obj);
              };
              const cards = Array.from(document.querySelectorAll(
                '.search_list .list_item:not(.skeleton-item), ul.search_list > li.list_item, .list_item'
              )).filter(el => !el.classList.contains('skeleton-item'));
              let idx = 0;
              for (const el of cards) {
                const text = textOf(el);
                if (!text || text.length < 8 || /skeleton|로딩/.test(text)) continue;
                const link = el.querySelector('a[href]');
                let server = '';
                const subj = el.querySelector('ul.server, ul.subject');
                if (subj) {
                  const lis = Array.from(subj.querySelectorAll(':scope > li'))
                    .map(li => textOf(li));
                  if (lis[1] && /[(\\[](?:천족|마족)[)\\]]|월드거래소/.test(lis[1])) {
                    server = lis[1];
                  }
                }
                const metaEl = el.querySelector(
                  '.game, .server, .category, [class*="game"], [class*="server"], [class*="meta"]'
                );
                const meta = textOf(metaEl);
                if (!server) {
                  const sm = (meta || text).match(
                    /([가-힣A-Za-z0-9]+)[(\\[](?:천족|마족)[)\\]]|월드거래소(?:[(\\[](?:천족|마족)[)\\]])?/
                  );
                  if (sm) server = sm[0];
                }
                const titleEl = el.querySelector(
                  'span.kind_title, .kind_title, .text_ellipsis.kind_title, .title, .goods_title'
                );
                const title = textOf(titleEl)
                  || textOf(el.querySelector('a.subject .text_ellipsis'))
                  || textOf(link)
                  || text.slice(0, 80);
                const seller = textOf(el.querySelector(
                  '.seller, .nick, [class*="seller"], [class*="nick"]'
                ));
                const rating = textOf(el.querySelector(
                  '.rating, [class*="credit"], [class*="grade"]'
                ));
                const unitM = text.match(/([\\d,]+)\\s*원\\s*\\(\\s*100만/);
                const unitAlt = text.match(/([\\d,]+)\\s*원\\s*\\(\\s*천만/)
                  || text.match(/1,?000\\s*만\\s*당\\s*([\\d,]+)\\s*원/)
                  || text.match(/천만\\s*당\\s*([\\d,]+)\\s*원/);
                const minM = text.match(/최소\\s*([\\d,]+)\\s*원/);
                const qtyM = text.match(/([\\d,.]+\\s*[만억천]?)\\s*개/);
                const timeM = text.match(/(\\d{1,2}:\\d{2}|\\d+분\\s*전|\\d+시간\\s*전|방금)/);
                const idMatch = (link && link.href || '').match(
                  /(?:goods|item|view|detail|sell|id)[=/](\\w+)/i
                );
                idx += 1;
                push({
                  index: idx,
                  item_type: /아이템/.test(text) && !/게임머니/.test(text) ? '아이템' : '게임머니',
                  title,
                  server,
                  seller,
                  rating,
                  quantity: qtyM ? qtyM[1].trim() : '',
                  unit_100man: unitM ? unitM[1] : '',
                  unit_cheonman: unitAlt ? unitAlt[1] : '',
                  total_price_text: minM ? minM[1] : '',
                  time: timeM ? timeM[1] : '',
                  order_id: idMatch ? idMatch[1] : '',
                  href: link ? link.href : '',
                  meta
                });
              }
              return rows;
              } catch (e) {
                return [];
              }
            }""",
            html,
        )
        return list(listings or [])

    def _normalize_market_url(
        self, url: str, servers: list[str] | None = None
    ) -> str:
        go = url or ""
        if "search_goods=" in go:
            go = re.sub(r"search_goods=[^&]*", "search_goods=money", go)
        elif "?" in go:
            go = go + "&search_goods=money"
        else:
            go = go + "?search_goods=money"
        # Prefer URL sort if site supports data-type=1 style params
        if "search_order=" not in go and "order=" not in go:
            sep = "&" if "?" in go else "?"
            go = f"{go}{sep}search_order=1"
        _ = servers
        return go

    @staticmethod
    def _filter_market_rows_by_servers(
        rows: list[dict[str, Any]], servers: list[str] | None
    ) -> list[dict[str, Any]]:
        if not servers:
            return list(rows or [])
        want = [str(s).strip() for s in servers if str(s).strip()]
        if not want:
            return list(rows or [])

        def _norm(s: str) -> str:
            return re.sub(r"\s+", "", str(s or ""))

        want_n = [_norm(w) for w in want]
        filtered: list[dict[str, Any]] = []
        for r in rows or []:
            srv = _norm(r.get("server") or "")
            if not srv:
                continue
            if any(w in srv or srv in w for w in want_n):
                filtered.append(r)
        return filtered

    def _server_codes_from_market_html(
        self, html: str, servers: list[str]
    ) -> list[str]:
        """Parse #search_server_list chip values matching server names."""
        if not html or not servers:
            return []
        codes: list[str] = []
        # data-server / value near server label
        for srv in servers:
            s = str(srv or "").strip()
            if not s:
                continue
            esc = re.escape(s)
            for pat in (
                rf'data-(?:server|code|value)=["\'](\d+)["\'][^>]{{0,200}}{esc}',
                rf'{esc}[^<]{{0,120}}data-(?:server|code|value)=["\'](\d+)["\']',
                rf'value=["\'](\d+)["\'][^>]*>\s*{esc}',
                rf'name=["\']search_server[^"\']*["\'][^>]*value=["\'](\d+)["\'][^>]*>[^<]*{esc}',
            ):
                m = re.search(pat, html, re.I | re.S)
                if m:
                    codes.append(m.group(1))
                    break
        return codes

    def _market_rows_to_listings(
        self, listings: list[dict[str, Any]], *, how: str = ""
    ) -> list[Listing]:
        result: list[Listing] = []
        from core.pricing import mania_unit_price_digits_abs

        for i, row in enumerate(listings or [], start=1):
            u100 = _parse_int(str(row.get("unit_100man") or ""))
            u1000 = _parse_int(str(row.get("unit_cheonman") or ""))
            if u1000 > 0:
                dig = mania_unit_price_digits_abs(u1000)
                if dig == 1_000_000:
                    unit = u1000 * 10
                    scale = "三位数→천만"
                else:
                    unit = u1000
                    scale = "천만"
            elif u100 > 0:
                dig = mania_unit_price_digits_abs(u100)
                if dig == 10_000_000:
                    unit = u100
                    scale = "四位数→천만"
                else:
                    unit = u100 * 10
                    scale = "100만→천만"
            else:
                unit = 0
                scale = "천만"
            total = _parse_int(str(row.get("total_price_text") or ""))
            if unit == 0 and total:
                unit = total
            result.append(
                Listing(
                    index=i,
                    item_type=row.get("item_type") or "게임머니",
                    title=row.get("title") or "",
                    seller=row.get("seller") or "",
                    rating=str(row.get("rating") or ""),
                    quantity=str(row.get("quantity") or ""),
                    total_price=total,
                    unit_price=unit,
                    time=row.get("time") or "",
                    order_id=str(row.get("order_id") or ""),
                    server=str(row.get("server") or ""),
                    raw={**row, "unit_scale": scale, "how": how},
                )
            )
        return result

    async def fetch_market(
        self, url: str, servers: list[str] | None = None
    ) -> list[Listing]:
        """Open sell list → 게임머니 + 服务器 → 낮은가격순 → scrape."""
        await self.ensure_browser(headless=False)
        go = self._normalize_market_url(url, servers)
        last: BaseException | None = None
        for attempt in range(3):
            try:
                await self.page.goto(
                    go,
                    wait_until="domcontentloaded",
                    timeout=75000 if attempt else 60000,
                )
                last = None
                break
            except Exception as exc:
                last = exc
                is_to = getattr(self, "_is_nav_timeout", None)
                if attempt + 1 >= 3 or not (
                    is_to(exc) if callable(is_to) else "timeout" in str(exc).lower()
                ):
                    raise
                await asyncio.sleep(1.5 * (attempt + 1))
        if last is not None:
            raise last
        await asyncio.sleep(0.6 if servers else 1.2)
        await self._apply_market_filters()
        if servers:
            sel = await self._select_servers(servers)
            if not sel.get("ok"):
                await asyncio.sleep(0.3)
                sel = await self._select_servers(servers)
            self._last_server_select = sel  # type: ignore[attr-defined]
            await self._apply_market_filters()
        try:
            await self.page.wait_for_selector(
                ".search_list .list_item:not(.skeleton-item), .list_item, [class*='list'] li",
                timeout=8000,
            )
        except Exception:
            pass
        await asyncio.sleep(0.4)

        listings = await self._scrape_market_listings()
        return self._market_rows_to_listings(listings, how="ui")

