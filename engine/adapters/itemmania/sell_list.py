"""Itemmania sell-list / orders / visibility mixin."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from playwright.async_api import Page

from adapters.base import Listing, MyOrder
from adapters.parse_util import parse_int as _parse_int
from core.orders import is_row_hidden
from core.pricing import mania_round_price


class ItemmaniaSellListMixin:
    SELL_LIST_URL = (
        "https://www.itemmania.com/myroom/sell/sell_regist.html?strRelationType=regist"
    )

    def _sell_list_url(self, page_num: int = 1) -> str:
        """판매등록물품 list URL. Site uses ?page=N (see page_nums links)."""
        pn = max(1, int(page_num or 1))
        return (
            "https://www.itemmania.com/myroom/sell/sell_regist.html"
            f"?page={pn}&strRelationType=regist"
        )

    def _is_login_url(self, url: str = "") -> bool:
        u = (url or (self._page.url if self._page else "") or "").lower()
        return any(
            x in u
            for x in (
                "p_login_form",
                "glogin_form",
                "/portal/user/",
                "login_form",
            )
        )

    async def _wait_sell_list_ready(self) -> None:
        """Wait for list chrome / cards / empty-state after navigation."""
        try:
            await self.page.wait_for_function(
                """() => {
                  const t = document.body?.innerText || '';
                  return /전체\\s*숨김|숨김\\s*해제|판매등록물품|등록된\\s*물품이\\s*없습니다|물품이\\s*없습니다/.test(t)
                    || /sell_regist_view\\.html\\?id=\\d+/.test(document.documentElement.innerHTML)
                    || document.querySelector('.page_nums, a[href*=\"page=\"]');
                }""",
                timeout=12000,
            )
        except Exception:
            pass
        await asyncio.sleep(0.5)

    async def _current_sell_list_page(self) -> int:
        try:
            return max(
                1,
                int(
                    await self.page.evaluate(
                        """() => {
                          try {
                            return parseInt(
                              new URL(location.href).searchParams.get('page') || '1',
                              10
                            );
                          } catch (e) { return 1; }
                        }"""
                    )
                    or 1
                ),
            )
        except Exception:
            return 1

    def _is_on_sell_list(self, url: str = "") -> bool:
        u = (
            url
            or (self.page.url if getattr(self, "page", None) else "")
            or ""
        ).lower()
        return "sell_regist.html" in u and not self._is_login_url(u)

    async def _ensure_sell_list_tab(self) -> None:
        try:
            tab = self.page.locator("a, button, li, span").filter(
                has_text=re.compile(r"판매등록물품")
            )
            if await tab.count() > 0:
                await tab.first.click(timeout=3000)
                await asyncio.sleep(0.5)
        except Exception:
            pass

    async def _ensure_on_sell_list(self, page_num: int = 1) -> None:
        """Open sell list only when not already on the requested page."""
        pn = max(1, int(page_num or 1))
        if self._is_on_sell_list() and await self._current_sell_list_page() == pn:
            await self._wait_sell_list_ready()
            if pn == 1:
                await self._ensure_sell_list_tab()
            if self._is_login_url(self.page.url):
                raise RuntimeError(
                    "Itemmania 未登录（已跳转登录页）。请先在 UI 点击 Mania「登录」，"
                    "在弹出的 Chromium 中完成验证码后再刷新挂单。"
                )
            return
        await self._goto_sell_list(pn)

    async def _goto_sell_list(self, page_num: int = 1) -> None:
        await self.page.goto(
            self._sell_list_url(page_num),
            wait_until="domcontentloaded",
            timeout=45000,
        )
        await asyncio.sleep(1.0 if int(page_num or 1) == 1 else 0.8)
        if self._is_login_url(self.page.url):
            raise RuntimeError(
                "Itemmania 未登录（已跳转登录页）。请先在 UI 点击 Mania「登录」，"
                "在弹出的 Chromium 中完成验证码后再刷新挂单。"
            )
        # Ensure 판매등록물품 tab (mainly page 1)
        if int(page_num or 1) == 1:
            await self._ensure_sell_list_tab()
        await self._wait_sell_list_ready()
        if self._is_login_url(self.page.url):
            raise RuntimeError(
                "Itemmania 未登录（已跳转登录页）。请先在 UI 点击 Mania「登录」。"
            )

    async def _scrape_sell_list_rows(
        self, html: str | None = None
    ) -> list[dict[str, Any]]:
        """Parse 판매등록물품 cards.

        ``html=None`` → current page DOM. Otherwise parse via hidden iframe
        (so innerText works) without navigating.
        """
        rows = await self.page.evaluate(
            """(htmlArg) => {
              let document = window.document;
              let cleanup = null;
              if (typeof htmlArg === 'string') {
                // DOMParser: no navigation; textContent works on detached nodes
                const doc = new DOMParser().parseFromString(htmlArg || '', 'text/html');
                document = doc;
                // Patch: prefer textContent where innerText is empty
                const _text = (el) => {
                  if (!el) return '';
                  const t = (el.innerText || el.textContent || '');
                  return String(t).replace(/\\s+/g, ' ').trim();
                };
                window.__im_textOf = _text;
              } else {
                window.__im_textOf = (el) => {
                  if (!el) return '';
                  return String(el.innerText || el.textContent || '')
                    .replace(/\\s+/g, ' ').trim();
                };
              }
              try {
              const textOf = window.__im_textOf;
              const out = [];
              const seen = new Set();
              const parseCard = (root, text, href, oid) => {
                const t = (text || '').replace(/\\s+/g, ' ').trim();
                // ul.subject：제1=游戏, 제2=服务器, 제3=종류
                let game = '', server = '';
                const subj = root && root.querySelector
                  ? root.querySelector('ul.subject')
                  : null;
                if (subj) {
                  const lis = Array.from(subj.querySelectorAll(':scope > li'))
                    .map(li => textOf(li))
                    .filter(Boolean);
                  if (lis[0]) game = lis[0];
                  if (lis[1] && !/^(게임머니|아이템|계정|기타)$/.test(lis[1])) {
                    server = lis[1];
                  }
                }
                if (!server) {
                  // 아이온2 다음에 오는 区服名(마족/천족)
                  const afterGame = t.match(
                    /(?:아이온2|아이온|리니지클래식|리니지)\\s+([가-힣A-Za-z0-9]+[(\\[](?:천족|마족)[)\\]])/
                  );
                  if (afterGame) server = afterGame[1];
                }
                if (!server) {
                  const serverM = t.match(
                    /([가-힣A-Za-z0-9]+)[(\\[](?:천족|마족)[)\\]]/
                  );
                  if (serverM) server = serverM[0];
                }
                if (!game) {
                  const gameM = t.match(/(아이온2|아이온|리니지클래식|리니지)/);
                  if (gameM) game = gameM[1];
                }
                // [5,000만 ~ 3억] 区间  or  [수량 : 5억] 一般总价数量
                const bracket = t.match(/\\[([^\\]]+)\\]/);
                let qtyRaw = bracket ? bracket[1].replace(/\\s+/g, '') : '';
                // 「수량 : 5억」→ 只要 5억（供 parse_quantity）
                const qtyFromLabel = qtyRaw.match(
                  /수량[:：]?([\\d,.]+[만억천조]?(?:[~～][\\d,.]+[만억천조]?)?)/i
                );
                if (qtyFromLabel) qtyRaw = qtyFromLabel[1];
                else {
                  const bare = qtyRaw.match(
                    /^([\\d,.]+[만억천조]?(?:[~～][\\d,.]+[만억천조]?)?)$/
                  );
                  if (bare) qtyRaw = bare[1];
                }
                const unitPer = t.match(/1,?000\\s*만\\s*당\\s*([\\d,]+)\\s*원/)
                  || t.match(/천만\\s*당\\s*([\\d,]+)\\s*원/)
                  || t.match(/100\\s*만\\s*당\\s*([\\d,]+)\\s*원/)
                  || t.match(/([\\d,]+)\\s*원\\s*\\(\\s*천만/)
                  || t.match(/([\\d,]+)\\s*원\\s*\\(\\s*100만/);
                // 仅看数量段是否区间；勿用整卡文字（邻近单的 ~ / 만당 会污染）
                const qtyIsRange = /~|～/.test(qtyRaw);
                const isFixedQty = /수량/.test(bracket ? bracket[1] : '');
                // 「수량 : N」固定数量 → 一律总价（忽略邻近卡误入的 만당）
                const isUnit = isFixedQty ? false : (!!unitPer || qtyIsRange);
                const priceM = t.match(/([\\d,]+)\\s*원/);
                let unit = 0, total = 0, priceMode = 'total';
                if (isUnit) {
                  priceMode = 'unit';
                  unit = unitPer
                    ? parseInt(unitPer[1].replace(/,/g, ''), 10)
                    : (priceM ? parseInt(priceM[1].replace(/,/g, ''), 10) : 0);
                  total = unit;
                } else {
                  // 一般总价：取卡内「N원」中合理售价（排除日期等）
                  let best = 0;
                  const reWon = /([\\d,]+)\\s*원/g;
                  let wm;
                  while ((wm = reWon.exec(t)) !== null) {
                    const n = parseInt(wm[1].replace(/,/g, ''), 10) || 0;
                    if (n >= 100 && n < 100000000) best = n;
                  }
                  total = best || (priceM ? parseInt(priceM[1].replace(/,/g, ''), 10) : 0);
                  unit = total;
                  priceMode = 'total';
                }
                const titleM = t.match(/\\[[^\\]]+\\]\\s*(.+?)\\s*(?:1,?000\\s*만\\s*당|100\\s*만\\s*당|천만\\s*당|[\\d,]+\\s*원)/)
                  || t.match(/((?:[\\d,.]+[만억천]?\\s*)?게임머니\\s*팝니다\\.?)/);
                const hidden = /숨김\\s*상태|숨김상태/.test(t);
                return {
                  order_id: oid || '',
                  game: game || '',
                  server: server || '',
                  title: (titleM ? titleM[1] : t).trim().slice(0, 120),
                  quantity: qtyRaw || '',
                  total_price: total,
                  unit_price: unit,
                  status: hidden ? '숨김상태' : '판매등록',
                  href: href || '',
                  stage: '판매등록',
                  price_mode: priceMode,
                  hidden: hidden,
                  card_text: t.slice(0, 350)
                };
              };
              const push = (row) => {
                const oid = String(row.order_id || '');
                const key = oid || (row.title + '|' + row.total_price + '|' + row.price_mode);
                if (!key || seen.has(key)) return;
                seen.add(key);
                out.push(row);
              };

              // 1) Links to detail / edit
              for (const a of document.querySelectorAll('a[href]')) {
                const href = a.href || '';
                const m = href.match(/[?&]id=(\\d{10,})/i)
                  || href.match(/sell_regist_view[^\\d]*(\\d{10,})/i)
                  || href.match(/sell_re_reg[^\\d]*(\\d{10,})/i);
                if (!m) continue;
                let root = a.closest('li, article, tr, section') || a.closest('div') || a;
                // Prefer ancestor that has ul.subject (game / server / type)
                let p = a.parentElement;
                for (let i = 0; i < 8 && p; i++) {
                  if (p.querySelector && p.querySelector('ul.subject')) {
                    root = p;
                    break;
                  }
                  p = p.parentElement;
                }
                let text = textOf(root);
                if (text.length > 400) {
                  text = (textOf(a) + ' ' + textOf(a.parentElement))
                    .slice(0, 350);
                }
                push(parseCard(root, text, href, m[1]));
              }

              // 2) onclick / data-* ids
              if (!out.length) {
                for (const el of document.querySelectorAll(
                  '[onclick], [data-id], [data-goods], [data-seq]'
                )) {
                  const blob = [
                    el.getAttribute('onclick') || '',
                    el.getAttribute('data-id') || '',
                    el.getAttribute('data-goods') || '',
                    el.getAttribute('data-seq') || '',
                    el.getAttribute('href') || '',
                  ].join(' ');
                  const m = blob.match(/(\\d{13,})/);
                  if (!m) continue;
                  let root = el.closest('li, article, tr, section') || el;
                  let p = el.parentElement;
                  for (let i = 0; i < 8 && p; i++) {
                    if (p.querySelector && p.querySelector('ul.subject')) {
                      root = p;
                      break;
                    }
                    p = p.parentElement;
                  }
                  const text = textOf(root).slice(0, 350);
                  if (!/원/.test(text) && !/게임머니|아이템|계정/.test(text)) continue;
                  push(parseCard(
                    root,
                    text,
                    'https://www.itemmania.com/myroom/sell/sell_regist_view.html?id=' + m[1],
                    m[1]
                  ));
                }
              }

              // 3) Card-first — prefer nodes that own ul.subject
              if (!out.length) {
                const cards = Array.from(document.querySelectorAll('ul.subject'))
                  .map(ul => ul.closest('li, article, tr, section, div') || ul.parentElement)
                  .filter(Boolean);
                const pool = cards.length
                  ? cards
                  : Array.from(document.querySelectorAll('li, article, tr, section, div'));
                for (const el of pool) {
                  const text = textOf(el);
                  if (!text || text.length < 12 || text.length > 400) continue;
                  if (!/원/.test(text)) continue;
                  if (!/(아이온|리니지|게임머니|팝니다|마족|천족)/.test(text)) continue;
                  if (/전체\\s*숨김|현재\\s*페이지\\s*물품\\s*삭제|판매\\s*진행\\s*안내/.test(text)
                      && text.length > 180) continue;
                  let href = '';
                  let oid = '';
                  const link = el.querySelector(
                    'a[href*="sell_regist_view"], a[href*="sell_re_reg"], a[href*="id="]'
                  );
                  if (link) {
                    href = link.href || '';
                    const im = href.match(/[?&]id=(\\d{10,})/i);
                    if (im) oid = im[1];
                  }
                  if (!oid) {
                    const blob = el.innerHTML || '';
                    const im = blob.match(/[?&]id=(\\d{10,})/i)
                      || blob.match(/sell_regist_view[^\\d]*(\\d{10,})/i)
                      || blob.match(/['\"](\\d{13,})['\"]/);
                    if (im) {
                      oid = im[1];
                      href = 'https://www.itemmania.com/myroom/sell/sell_regist_view.html?id=' + oid;
                    }
                  }
                  if (!oid && !/원/.test(text)) continue;
                  push(parseCard(el, text, href, oid));
                }
              }

              // 4) HTML-wide id harvest (last resort)
              if (!out.length) {
                const html = document.documentElement.innerHTML || '';
                const re = /sell_regist_view\\.html\\?id=(\\d{10,})/gi;
                let mm;
                while ((mm = re.exec(html)) !== null) {
                  push({
                    order_id: mm[1],
                    game: '',
                    server: '',
                    title: '',
                    quantity: '',
                    total_price: 0,
                    unit_price: 0,
                    status: '판매등록',
                    href: 'https://www.itemmania.com/myroom/sell/sell_regist_view.html?id=' + mm[1],
                    stage: '판매등록',
                    price_mode: 'total',
                    card_text: ''
                  });
                }
              }
              return out;
              } finally {
                if (cleanup) cleanup();
              }
            }""",
            html,
        )
        return list(rows or [])

    @staticmethod
    def _page_nums_from_html(html: str) -> list[int]:
        nums = sorted(
            {
                int(x)
                for x in re.findall(r"[?&]page=(\d+)", html or "", flags=re.I)
                if str(x).isdigit()
            }
        )
        return nums

    def _count_hidden_visible_in_rows(
        self, rows: list[dict[str, Any]], *, hide: bool
    ) -> int:
        """Count cards that still need hide (visible) or show (hidden)."""
        n = 0
        for r in rows or []:
            hidden = is_row_hidden(r)
            if hide and not hidden:
                n += 1
            elif (not hide) and hidden:
                n += 1
        return n

    def _rows_to_my_orders(self, rows: list[dict[str, Any]]) -> list[MyOrder]:
        result: list[MyOrder] = []
        from core.market_align import enrich_order_game_server
        from core.pricing import qty_has_range, resolve_qty_from_title

        for r in rows or []:
            server = str(r.get("server") or "")
            game = str(r.get("game") or "")
            qty = str(r.get("quantity") or "")
            title = str(r.get("title") or "")
            card_text = str(r.get("card_text") or r.get("text") or "")

            # 「수량 : 5억」→ 5억（固定数量）
            qm = re.search(
                r"수량\s*[:：]?\s*([\d,.]+\s*[만억천조]?(?:\s*[~～]\s*[\d,.]+\s*[만억천조]?)?)",
                qty,
                re.I,
            )
            if qm:
                qty = qm.group(1).replace(" ", "")
            else:
                qm2 = re.search(
                    r"수량\s*[:：]?\s*([\d,.]+\s*[만억천조]?)",
                    f"{qty} {card_text}",
                    re.I,
                )
                if qm2:
                    qty = qm2.group(1).replace(" ", "")

            is_fixed = bool(
                re.search(r"수량\s*[:：]", f"{qty} {card_text}", re.I)
            )
            # 缺/不足区间 → 用标题 ``~1억~5억~`` 槽回填；固定数量单不改
            qty = resolve_qty_from_title(
                qty,
                title,
                card_text=card_text,
                use_title_range=not is_fixed,
            )

            price_mode = str(r.get("price_mode") or "total").lower()
            if price_mode not in ("unit", "total"):
                price_mode = (
                    "unit"
                    if price_mode in ("split", "분할", "per_100man")
                    else "total"
                )
            blob = f"{qty} {title} {card_text}"
            if is_fixed:
                price_mode = "total"
            elif price_mode != "unit" and (
                re.search(r"100\s*만\s*당|1,?000\s*만\s*당|천만\s*당", blob)
                or (
                    qty_has_range(qty)
                    and re.search(
                        r"[\d,.]+\s*[만억]\s*[~\-–—～]\s*[\d,.]+\s*[만억]",
                        qty or "",
                    )
                )
            ):
                price_mode = "unit"
            hidden = is_row_hidden(r)
            enriched = enrich_order_game_server(
                {
                    "order_id": str(r.get("order_id") or ""),
                    "game": game,
                    "title": title or card_text[:80],
                    "quantity": qty,
                    "total_price": int(r.get("total_price") or 0),
                    "unit_price": int(r.get("unit_price") or 0),
                    "status": str(
                        r.get("status") or ("숨김상태" if hidden else "판매등록")
                    ),
                    "server": server,
                    "price_mode": price_mode,
                    "raw": {
                        **r,
                        "server": server,
                        "stage": "판매등록",
                        "quantity": qty,
                        "price_mode": price_mode,
                        "hidden": hidden,
                        "card_text": card_text
                        or f"{game} / {server} {title} {r.get('total_price') or ''}원",
                    },
                }
            )
            result.append(
                MyOrder(
                    order_id=str(enriched.get("order_id") or ""),
                    game=str(enriched.get("game") or ""),
                    title=str(enriched.get("title") or ""),
                    quantity=str(enriched.get("quantity") or qty),
                    total_price=int(enriched.get("total_price") or 0),
                    unit_price=int(enriched.get("unit_price") or 0),
                    status=str(enriched.get("status") or "판매등록"),
                    server=str(enriched.get("server") or ""),
                    raw=dict(enriched.get("raw") or {}),
                )
            )
        return result

    async def fetch_my_orders(self) -> list[MyOrder]:
        """Parse 판매등록물품 cards on sell_regist — all pagination pages (UI)."""
        await self.ensure_browser(headless=False)
        await self._goto_sell_list(1)

        all_rows: list[dict[str, Any]] = []
        seen: set[str] = set()

        def _merge(rows: list[dict[str, Any]]) -> int:
            added = 0
            for r in rows or []:
                oid = str(r.get("order_id") or "").strip()
                key = oid or (
                    f"{r.get('title')}|{r.get('total_price')}|{r.get('price_mode')}"
                    f"|{r.get('server')}|{r.get('quantity')}"
                )
                if not key or key in seen:
                    continue
                seen.add(key)
                all_rows.append(r)
                added += 1
            return added

        page_nums = await self._sell_list_page_numbers()
        max_page = max(page_nums) if page_nums else 1
        pn = 1
        empty_streak = 0
        while pn <= max(max_page, 1) + 2 and pn <= 80:
            if pn > 1:
                try:
                    await self._goto_sell_list(pn)
                except Exception:
                    break
            rows = await self._scrape_sell_list_rows()
            added = _merge(rows)
            more = await self._sell_list_page_numbers()
            if more:
                max_page = max(max_page, max(more))
            if not rows:
                empty_streak += 1
                if pn > max_page or empty_streak >= 2:
                    break
            else:
                empty_streak = 0
                if added == 0 and pn > max_page:
                    break
            pn += 1

        return self._rows_to_my_orders(all_rows)

    async def _sell_list_page_numbers(self) -> list[int]:
        """Visible pagination page numbers on 판매등록물품 (e.g. 1..5).

        Site markup uses ``li.page_nums`` with ``a[href="?page=N"]`` (and current
        page often in ``<strong>``), not ``.paging`` / ``.pagination``.
        """
        try:
            nums = await self.page.evaluate(
                """() => {
                  const out = new Set();
                  const add = (n) => {
                    const x = parseInt(n, 10);
                    if (x >= 1 && x <= 80) out.add(x);
                  };
                  // 1) href ?page=N (most reliable)
                  for (const a of document.querySelectorAll('a[href*="page="]')) {
                    const href = a.getAttribute('href') || a.href || '';
                    const m = href.match(/[?&]page=(\\d+)/i);
                    if (m) add(m[1]);
                  }
                  // 2) .page_nums / paging containers
                  const boxes = document.querySelectorAll(
                    '.page_nums, .paging, .pagination, .paginate, .page_nav, .paginate_complex'
                  );
                  for (const box of boxes) {
                    const text = (box.innerText || '');
                    for (const x of text.match(/\\b\\d{1,3}\\b/g) || []) add(x);
                    for (const el of box.querySelectorAll('a, strong, em, span, b')) {
                      const t = (el.innerText || '').trim();
                      if (/^\\d{1,3}$/.test(t)) add(t);
                    }
                  }
                  // 3) URL current page
                  try {
                    const cur = new URL(location.href).searchParams.get('page');
                    if (cur) add(cur);
                  } catch (e) {}
                  // 4) fallback: strip near 전체숨김 / 현재페이지
                  if (!out.size) {
                    const body = (document.body?.innerText || '');
                    const m = body.match(
                      /(?:현재\\s*페이지|전체\\s*숨김)[^\\d]{0,80}([\\d\\s«»‹›<>]{1,60})/
                    );
                    if (m) {
                      for (const x of m[1].match(/\\d+/g) || []) add(x);
                    }
                  }
                  return [...out].sort((a, b) => a - b);
                }"""
            )
            return [int(x) for x in (nums or []) if int(x) >= 1]
        except Exception:
            return []

    async def _click_sell_list_page(self, page_num: int) -> bool:
        """Go to sell-list page_num; prefer in-page pagination over full goto."""
        pn = int(page_num)
        if self._is_on_sell_list():
            cur = await self._current_sell_list_page()
            if cur == pn:
                await self._wait_sell_list_ready()
                return True
            try:
                hit = await self.page.evaluate(
                    """(pageNum) => {
                      const want = String(pageNum);
                      for (const a of document.querySelectorAll(
                        '.page_nums a[href], a[href*="page="]'
                      )) {
                        const href = a.getAttribute('href') || a.href || '';
                        const m = href.match(/[?&]page=(\\d+)/i);
                        const t = (a.innerText || '').trim();
                        if ((m && m[1] === want) || t === want) {
                          a.click();
                          return true;
                        }
                      }
                      if (typeof goPage === 'function') {
                        try { goPage(pageNum); return true; } catch (e) {}
                      }
                      return false;
                    }""",
                    pn,
                )
                if hit:
                    try:
                        await self.page.wait_for_load_state(
                            "domcontentloaded", timeout=20000
                        )
                    except Exception:
                        pass
                    await asyncio.sleep(0.6)
                    await self._wait_sell_list_ready()
                    if await self._current_sell_list_page() == pn:
                        return True
            except Exception:
                pass
        try:
            await self._goto_sell_list(pn)
            return True
        except Exception:
            return False

    async def _toolbar_btn_state(self, *, hide: bool) -> dict[str, Any]:
        """工具栏：hideSelectAll=전체 숨김 / showSelectAll=숨김 해제。

        有 class ``disabled`` → 本页已完成；否则可点。
        """
        try:
            return dict(
                await self.page.evaluate(
                    """(hide) => {
                      const want = hide ? 'hideSelectAll' : 'showSelectAll';
                      const el = Array.from(document.querySelectorAll('a.btn_base_w'))
                        .find((a) => (a.getAttribute('onclick') || '').includes(want));
                      if (!el) return { found: false, disabled: true };
                      return {
                        found: true,
                        disabled: el.classList.contains('disabled')
                          || !!el.disabled
                          || el.getAttribute('aria-disabled') === 'true',
                      };
                    }""",
                    bool(hide),
                )
                or {"found": False, "disabled": True}
            )
        except Exception:
            return {"found": False, "disabled": True}

    async def _click_toolbar_visibility(self, *, hide: bool) -> dict[str, Any]:
        """点击工具栏按钮（form 提交失败时的兜底）。"""
        from adapters.browser_util import silence_native_dialogs

        process = "hideSelectAll" if hide else "showSelectAll"
        await silence_native_dialogs(self.page)
        loc = self.page.locator(
            f'a.btn_base_w:not(.disabled)[onclick*="{process}"]'
        )
        if await loc.count() == 0:
            return {"ok": False, "how": "", "err": f"no-btn:{process}"}
        try:
            await loc.first.scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass
        try:
            async with self.page.expect_navigation(
                timeout=25000, wait_until="domcontentloaded"
            ):
                await loc.first.click(timeout=8000)
        except Exception as exc:
            if "timeout" in str(exc).lower():
                try:
                    await silence_native_dialogs(self.page)
                    hit = await self.page.evaluate(
                        """(process) => {
                          const el = Array.from(document.querySelectorAll('a.btn_base_w'))
                            .find((a) => !a.classList.contains('disabled')
                              && (a.getAttribute('onclick') || '').includes(process));
                          if (!el) return false;
                          const frm = document.getElementById('frmList');
                          if (!frm) { el.click(); return 'clicked'; }
                          const p = frm.querySelector('[name="process"]');
                          if (p) p.value = process;
                          const t = frm.querySelector('[name="trade_id"]');
                          if (t) t.value = '';
                          frm.setAttribute(
                            'action',
                            'https://www.itemmania.com/myroom/sell/sell_regist.php'
                          );
                          frm.method = 'POST';
                          frm.submit();
                          return 'submitted';
                        }""",
                        process,
                    )
                    if not hit:
                        return {
                            "ok": False,
                            "how": "",
                            "err": f"click-timeout:{exc}"[:120],
                        }
                    await self.page.wait_for_load_state(
                        "domcontentloaded", timeout=20000
                    )
                except Exception as exc2:
                    return {
                        "ok": False,
                        "how": "",
                        "err": f"click-timeout:{exc2}"[:120],
                    }
            # else: context destroyed ≈ navigated
        await asyncio.sleep(0.4)
        try:
            await self._wait_sell_list_ready()
        except Exception:
            pass
        await self._dismiss_blocking_popups()
        return {"ok": True, "how": f"click:{process}", "err": ""}

    async def _submit_sell_list_process(
        self,
        process: str,
        trade_id: str | None = None,
    ) -> dict[str, Any]:
        """提交 ``#frmList``（等同 tradeProcess，但跳过 confirm 弹窗）。"""
        from adapters.browser_util import silence_native_dialogs

        payload = {"process": process, "tradeId": str(trade_id or "").strip()}
        await silence_native_dialogs(self.page)

        invoked = await self.page.evaluate(
            """({ process, tradeId }) => {
              if (typeof tradeProcess !== 'function')
                return { ok: false, err: 'no tradeProcess' };
              try {
                if (tradeId) tradeProcess(process, tradeId);
                else tradeProcess(process);
                return { ok: true, how: 'tradeProcess' };
              } catch (e) {
                return { ok: false, err: String(e) };
              }
            }""",
            payload,
        )
        if invoked and invoked.get("ok"):
            try:
                await self.page.wait_for_load_state(
                    "domcontentloaded", timeout=20000
                )
            except Exception as exc:
                if "timeout" in str(exc).lower():
                    return {
                        "ok": False,
                        "how": "",
                        "err": f"nav-timeout:{exc}"[:80],
                    }
            await asyncio.sleep(0.35)
            try:
                await self._wait_sell_list_ready()
            except Exception:
                pass
            await self._dismiss_blocking_popups()
            return {
                "ok": True,
                "how": str(invoked.get("how") or "tradeProcess"),
                "err": "",
            }

        ready = await self.page.evaluate(
            """({ process, tradeId }) => {
              const frm = document.getElementById('frmList');
              if (!frm) return { ok: false, err: 'frmList missing' };
              const p = frm.querySelector('[name="process"]');
              if (!p) return { ok: false, err: 'process missing' };
              p.value = process;
              const t = frm.querySelector('[name="trade_id"]');
              if (t) t.value = tradeId || '';
              if (tradeId) {
                for (const inp of frm.querySelectorAll('input[name="check[]"]')) {
                  inp.disabled = String(inp.value || '') !== tradeId;
                }
              }
              frm.setAttribute(
                'action',
                'https://www.itemmania.com/myroom/sell/sell_regist.php'
              );
              frm.method = 'POST';
              return { ok: true };
            }""",
            payload,
        )
        if not ready or not ready.get("ok"):
            return {
                "ok": False,
                "how": "",
                "err": str((ready or {}).get("err") or "frmList not ready"),
            }
        try:
            async with self.page.expect_navigation(
                timeout=20000, wait_until="domcontentloaded"
            ):
                await self.page.evaluate(
                    """() => {
                      const frm = document.getElementById('frmList');
                      if (frm) frm.submit();
                    }"""
                )
        except Exception as exc:
            if "timeout" in str(exc).lower():
                return {"ok": False, "how": "", "err": f"nav-timeout:{exc}"[:80]}
        await asyncio.sleep(0.4)
        try:
            await self._wait_sell_list_ready()
        except Exception:
            pass
        await self._dismiss_blocking_popups()
        return {"ok": True, "how": f"frmList:{process}", "err": ""}

    async def _run_page_visibility(self, *, hide: bool) -> dict[str, Any]:
        """对本页执行一次隐藏/显示（frmList 优先，失败再点按钮）。"""
        action = "hideSelectAll" if hide else "showSelectAll"
        res = await self._submit_sell_list_process(action)
        if not res.get("ok"):
            res = await self._click_toolbar_visibility(hide=hide)
        return res

    async def set_orders_visibility(
        self,
        *,
        hide: bool,
        order_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """逐页隐藏/显示（只认工具栏按钮 disabled）。

        - 隐藏：``a.btn_base_w[onclick*=hideSelectAll]``（전체 숨김）
        - 显示：``a.btn_base_w[onclick*=showSelectAll]``（숨김 해제）
        - 有 disabled → 本页完成，翻下一页；否则点按钮
        """
        from adapters.browser_util import hide_browser_window, silence_native_dialogs

        await self.ensure_browser(headless=False)
        try:
            await hide_browser_window(self.page)
        except Exception:
            pass
        await silence_native_dialogs(self.page)
        await self._ensure_on_sell_list(1)
        await silence_native_dialogs(self.page)

        label = "전체 숨김" if hide else "숨김 해제"
        action = "hideSelectAll" if hide else "showSelectAll"
        ids = [str(x).strip() for x in (order_ids or []) if str(x).strip()]

        async def _finish(payload: dict[str, Any]) -> dict[str, Any]:
            try:
                await hide_browser_window(self.page)
            except Exception:
                pass
            return payload

        if ids:
            process = "hideSelect" if hide else "showSelect"
            clicked: list[str] = []
            errors: list[str] = []
            how = process
            for oid in ids:
                try:
                    await self._ensure_on_sell_list(1)
                    await silence_native_dialogs(self.page)
                except Exception as exc:
                    errors.append(str(exc)[:80])
                    break
                res = await self._submit_sell_list_process(process, oid)
                if res.get("ok"):
                    clicked.append(oid)
                    how = str(res.get("how") or process)
                else:
                    errors.append(f"{oid}:{res.get('err') or 'fail'}"[:80])
            return await _finish(
                {
                    "ok": bool(clicked),
                    "hide": hide,
                    "clicked": clicked,
                    "skipped": errors,
                    "scanned": len(clicked),
                    "action": label,
                    "how": how,
                    "order_ids": ids,
                }
            )

        # 批量：第1页起，看 disabled → 翻页或点按钮
        clicked = []
        errors = []
        how = action
        stagnant = 0
        page_nums = await self._sell_list_page_numbers()
        max_page = max(page_nums) if page_nums else 1
        max_page_seen = max_page
        pn = 1
        first = True

        while pn <= max(max_page, 1) and pn <= 80:
            try:
                if first:
                    first = False
                else:
                    if not await self._click_sell_list_page(pn):
                        errors.append(f"page{pn}:nav-fail")
                        stagnant += 1
                        if stagnant >= 3:
                            break
                        pn += 1
                        continue
                await silence_native_dialogs(self.page)
            except Exception as exc:
                errors.append(f"page{pn}:{exc}"[:80])
                break

            more = await self._sell_list_page_numbers()
            if more:
                max_page = max(max_page, max(more))
                max_page_seen = max(max_page_seen, max_page)

            btn = await self._toolbar_btn_state(hide=hide)
            if not btn.get("found"):
                errors.append(f"page{pn}:no-btn")
                stagnant += 1
                if stagnant >= 3:
                    break
                pn += 1
                continue

            if btn.get("disabled"):
                pn += 1
                stagnant = 0
                continue

            res = await self._run_page_visibility(hide=hide)
            if not res.get("ok"):
                errors.append(f"page{pn}:{res.get('err') or 'fail'}"[:80])
                stagnant += 1
                if stagnant >= 3:
                    break
                pn += 1
                continue

            how = str(res.get("how") or action)
            clicked.append(f"p{pn}")
            stagnant = 0
            more2 = await self._sell_list_page_numbers()
            if more2:
                max_page = max(max_page, max(more2))
                max_page_seen = max(max_page_seen, max_page)
            pn += 1

        # 只走一遍：扫完 1..N 即结束，不再回头整站复核
        already_done = (not clicked) and (not errors)
        ok = bool(clicked) or already_done

        return await _finish(
            {
                "ok": ok,
                "hide": hide,
                "clicked": clicked,
                "skipped": errors,
                "scanned": max(max_page_seen, len(clicked)),
                "pages": list(range(1, max_page_seen + 1)),
                "action": label,
                "how": "already-done" if already_done else how,
                "order_ids": ids,
                "remaining": 0 if ok else -1,
            }
        )

    async def _count_sell_list_deletable(self) -> int:
        """How many list items on the current page that deleteSelectAll would remove."""
        try:
            return int(
                await self.page.evaluate(
                    """() => {
                      const frm = document.getElementById('frmList');
                      if (!frm) return 0;
                      const checks = Array.from(
                        frm.querySelectorAll('input[name="check[]"]')
                      ).filter((inp) => !inp.disabled);
                      if (checks.length) return checks.length;
                      // fallback: per-item deleteSelect (not deleteSelectAll)
                      return Array.from(document.querySelectorAll(
                        '[onclick*="deleteSelect"]'
                      )).filter((el) => {
                        const oc = el.getAttribute('onclick') || '';
                        return /deleteSelect/.test(oc) && !/deleteSelectAll/.test(oc);
                      }).length;
                    }"""
                )
                or 0
            )
        except Exception:
            return 0

    async def _delete_toolbar_enabled(self) -> bool:
        try:
            return bool(
                await self.page.evaluate(
                    """() => {
                      const nodes = Array.from(document.querySelectorAll(
                        'a.btn_base_w, a, button'
                      ));
                      for (const el of nodes) {
                        const oc = el.getAttribute('onclick') || '';
                        const tx = (el.innerText || '').replace(/\\s+/g, ' ').trim();
                        if (!/deleteSelectAll/.test(oc)
                            && !/현재\\s*페이지\\s*물품\\s*삭제/.test(tx)
                            && !(/삭제/.test(tx) && /페이지/.test(tx))) {
                          continue;
                        }
                        if (el.classList.contains('disabled') || el.disabled)
                          return false;
                        return true;
                      }
                      return false;
                    }"""
                )
            )
        except Exception:
            return False

    async def delete_orders(
        self,
        *,
        order_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Delete listings via frmList ``deleteSelect`` / ``deleteSelectAll``.

        Site toolbar::
            <a onclick="tradeProcess('deleteSelectAll');" class="btn_base_w">
              현재 페이지 물품 삭제
            </a>
        Uses form submit (no confirm popup); loops pages until empty.
        """
        from adapters.browser_util import hide_browser_window, silence_native_dialogs

        await self.ensure_browser(headless=False)
        try:
            await hide_browser_window(self.page)
        except Exception:
            pass
        await silence_native_dialogs(self.page)
        await self._goto_sell_list(1)
        await silence_native_dialogs(self.page)

        label = "현재 페이지 물품 삭제"
        ids = [str(x).strip() for x in (order_ids or []) if str(x).strip()]

        if ids:
            clicked: list[str] = []
            errors: list[str] = []
            how = "deleteSelect"
            for oid in ids:
                try:
                    await self._goto_sell_list(1)
                    await silence_native_dialogs(self.page)
                except Exception as exc:
                    errors.append(str(exc)[:80])
                    break
                res = await self._submit_sell_list_process("deleteSelect", oid)
                if res.get("ok"):
                    clicked.append(oid)
                    how = str(res.get("how") or how)
                else:
                    errors.append(f"{oid}:{res.get('err') or 'fail'}"[:80])
            try:
                await hide_browser_window(self.page)
            except Exception:
                pass
            return {
                "ok": bool(clicked),
                "clicked": clicked,
                "skipped": errors,
                "scanned": len(clicked),
                "action": label,
                "how": how,
                "order_ids": ids,
                "remaining": 0 if clicked and not errors else -1,
            }

        # 批量：每页 deleteSelectAll，删完后从第 1 页再扫（页码会前移）
        clicked: list[str] = []
        errors: list[str] = []
        how = "deleteSelectAll"
        max_page_seen = 1
        stagnant = 0

        for round_i in range(40):
            try:
                await self._goto_sell_list(1)
                await silence_native_dialogs(self.page)
            except Exception as exc:
                errors.append(f"page1:{exc}"[:80])
                break

            page_nums = await self._sell_list_page_numbers()
            max_page = max(page_nums) if page_nums else 1
            max_page_seen = max(max_page_seen, max_page)

            target_pn = 0
            before = 0
            for pn in range(1, max(max_page, 1) + 1):
                if pn > 1:
                    if not await self._click_sell_list_page(pn):
                        try:
                            await self._goto_sell_list(pn)
                        except Exception:
                            errors.append(f"page{pn}:nav-fail")
                            continue
                    await silence_native_dialogs(self.page)
                more = await self._sell_list_page_numbers()
                if more:
                    max_page = max(max_page, max(more))
                    max_page_seen = max(max_page_seen, max_page)

                n = await self._count_sell_list_deletable()
                if n <= 0:
                    if await self._delete_toolbar_enabled():
                        n = 1
                    else:
                        continue
                target_pn = pn
                before = n
                break

            if not target_pn:
                break

            res = await self._submit_sell_list_process("deleteSelectAll")
            if not res.get("ok"):
                # 兜底：点工具栏（confirm 已静默）
                try:
                    await silence_native_dialogs(self.page)
                    hit = await self.page.evaluate(
                        """() => {
                          const nodes = Array.from(document.querySelectorAll(
                            'a.btn_base_w, a, button'
                          ));
                          const el = nodes.find((a) => {
                            if (a.classList.contains('disabled')) return false;
                            const oc = a.getAttribute('onclick') || '';
                            return oc.includes('deleteSelectAll');
                          });
                          if (!el) return false;
                          const frm = document.getElementById('frmList');
                          if (!frm) { el.click(); return 'clicked'; }
                          const p = frm.querySelector('[name="process"]');
                          if (p) p.value = 'deleteSelectAll';
                          const t = frm.querySelector('[name="trade_id"]');
                          if (t) t.value = '';
                          frm.setAttribute(
                            'action',
                            'https://www.itemmania.com/myroom/sell/sell_regist.php'
                          );
                          frm.method = 'POST';
                          frm.submit();
                          return 'submitted';
                        }"""
                    )
                    if hit:
                        await asyncio.sleep(0.8)
                        try:
                            await self._wait_sell_list_ready()
                        except Exception:
                            pass
                        res = {"ok": True, "how": f"click:{hit}", "err": ""}
                except Exception as exc:
                    res = {"ok": False, "how": "", "err": str(exc)[:80]}

            if not res.get("ok"):
                errors.append(
                    f"page{target_pn}:{res.get('err') or 'fail'}"[:80]
                )
                stagnant += 1
                if stagnant >= 3:
                    break
                continue

            how = str(res.get("how") or how)
            try:
                await self._goto_sell_list(1)
                await silence_native_dialogs(self.page)
            except Exception:
                pass

            after = await self._count_sell_list_deletable()
            changed = after < before or after == 0
            if changed:
                clicked.append(f"r{round_i + 1}p{target_pn}")
                stagnant = 0
            else:
                errors.append(f"page{target_pn}:no-change")
                stagnant += 1
                if stagnant >= 3:
                    break

        remain = 0
        try:
            await self._goto_sell_list(1)
            page_nums = await self._sell_list_page_numbers()
            max_page = max(page_nums) if page_nums else 1
            max_page_seen = max(max_page_seen, max_page)
            for pn in range(1, max(max_page, 1) + 1):
                if pn > 1:
                    if not await self._click_sell_list_page(pn):
                        try:
                            await self._goto_sell_list(pn)
                        except Exception:
                            continue
                n = await self._count_sell_list_deletable()
                if n > 0 or await self._delete_toolbar_enabled():
                    remain += max(n, 1)
        except Exception:
            remain = -1

        already_done = (not clicked) and (not errors) and remain == 0
        if remain < 0:
            ok = bool(clicked)
        elif remain == 0:
            ok = bool(clicked) or already_done
        else:
            ok = False
            errors.append(f"remaining:{remain}")

        try:
            await hide_browser_window(self.page)
        except Exception:
            pass

        return {
            "ok": ok,
            "clicked": clicked,
            "skipped": errors,
            "scanned": max(max_page_seen, len(clicked)),
            "pages": list(range(1, max_page_seen + 1)),
            "action": label,
            "how": "already-done" if already_done else how,
            "order_ids": ids,
            "remaining": 0 if already_done else remain,
        }

    # ---- 自动上架（新建 일반 판매）----
