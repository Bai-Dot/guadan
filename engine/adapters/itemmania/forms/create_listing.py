"""Itemmania forms: create listing mixin."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from core.pricing import mania_round_price

class CreateListingMixin:
    _LIST_GAME: dict[str, dict[str, Any]] = {
        "塔2": {"game": "5799", "keyword": "아이온2"},
    }
    # Exact label only — broad r"상품등록" matches hidden myroom links like「상품등록 알리미」.
    _SELL_REGISTER_LABEL = re.compile(r"^상품등록$")

    def _raise_if_listing_aborted(self) -> None:
        if getattr(self, "_listing_abort", False):
            raise asyncio.CancelledError()

    async def _sleep_unless_aborted(self, seconds: float) -> None:
        """可被暂停打断的 sleep（分段检查 abort）."""
        left = float(seconds or 0)
        while left > 0:
            self._raise_if_listing_aborted()
            step = 0.2 if left > 0.2 else left
            await asyncio.sleep(step)
            left -= step
        self._raise_if_listing_aborted()

    @staticmethod
    def _frm_sell_action_from_html(html: str, base: str = "") -> str:
        m = re.search(
            r'<form[^>]*(?:id|name)=["\']frmSell["\'][^>]*\baction=["\']([^"\']+)["\']',
            html or "",
            re.I,
        )
        if not m:
            m = re.search(
                r'<form[^>]*\baction=["\']([^"\']+)["\'][^>]*(?:id|name)=["\']frmSell["\']',
                html or "",
                re.I,
            )
        action = (m.group(1) if m else "index_ok.php").strip()
        if action.startswith("http"):
            return action
        base = base or "https://www.itemmania.com/sell/"
        if not base.endswith("/"):
            base = base.rsplit("/", 1)[0] + "/"
        return base + action.lstrip("./")

    @staticmethod
    def _find_server_code_in_html(html: str, server: str) -> str:
        """Best-effort: match server label near data-server / value= codes."""
        if not html or not server:
            return ""
        srv = re.escape(server.strip())
        patterns = [
            rf'data-server=["\'](\d+)["\'][^>]*>[^<]*{srv}',
            rf'{srv}[^<]{{0,80}}data-server=["\'](\d+)["\']',
            rf'value=["\'](\d+)["\'][^>]*>\s*{srv}',
            rf'data-code=["\'](\d+)["\'][^>]*>[^<]*{srv}',
            rf'server_code["\']?\s*[:=]\s*["\']?(\d+)[^>]{{0,120}}{srv}',
        ]
        for pat in patterns:
            m = re.search(pat, html, re.I | re.S)
            if m:
                return str(m.group(1))
        # loose: any nearby digits after server text in option-like blobs
        m = re.search(
            rf'{srv}[^0-9]{{0,40}}(\d{{4,8}})',
            html,
            re.I,
        )
        return str(m.group(1)) if m else ""

    async def _qty_abs_pair(
        self, qty_min: str, qty_max: str
    ) -> tuple[int, int, str, int, int] | None:
        """Return (min_abs, max_abs, unit, min_per, max_per)."""
        parsed_min = await self._parse_qty_token(qty_min)
        parsed_max = await self._parse_qty_token(qty_max)
        if not parsed_min or not parsed_max:
            return None
        min_abs = int(parsed_min[2])
        max_abs = int(parsed_max[2])
        if max_abs < min_abs:
            max_abs = min_abs
        if min_abs % 10_000 == 0 and max_abs % 10_000 == 0:
            unit, factor = "만", 10_000
        elif min_abs % 100_000_000 == 0 and max_abs % 100_000_000 == 0:
            unit, factor = "억", 100_000_000
        else:
            unit, factor = "1", 1
        min_per = max(1, min_abs // factor)
        max_per = max(min_per, max_abs // factor)
        return min_abs, max_abs, unit, min_per, max_per

    async def create_listing(
        self,
        *,
        label: str = "塔2",
        server: str = "",
        quantity: str = "1억~10억",
        unit_price: int = 0,
        trade_unit: int = 1000,
        title: str = "",
        character: str = "",
        description: str = "",
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """首页「상품등록」→ 분할(数量区间) → 판매등록 → 确认.

        价格口径：unit_price = 원/1000만；按 trade_unit(100|1000) 写入분할당位.
        quantity 支持 ``1억~10억``；无区间时按一般销售.
        dry_run=True 时填完表单不点最终确认.
        """
        from core.pricing import (
            fill_title_qty_interval,
            mania_write_unit_price,
            split_quantity_range,
            total_from_unit_qty,
        )

        await self.ensure_browser(headless=False)
        self._raise_if_listing_aborted()

        meta = self._LIST_GAME.get(label) or self._LIST_GAME["塔2"]
        game_code = str(meta["game"])
        game_kw = str(meta["keyword"])
        server = (server or "").strip()
        quantity = (quantity or "1억~10억").strip()
        qty_min, qty_max = split_quantity_range(quantity)
        if not qty_min:
            qty_min = "1억"
        if not qty_max:
            qty_max = qty_min
        # 有上下限（含相等?一律走 분할 区间销售
        use_split = True
        quantity = f"{qty_min}~{qty_max}"
        unit = mania_round_price(max(1, int(unit_price or 0)))
        trade_unit = 100 if int(trade_unit or 1000) == 100 else 1000
        trade_abs = 1_000_000 if trade_unit == 100 else 10_000_000
        write_unit = mania_round_price(
            mania_write_unit_price(unit, page_trade_abs=trade_abs)
        )
        total = mania_round_price(
            total_from_unit_qty(
                unit, qty_max or quantity, label=label, platform="itemmania"
            )
        )
        title = (title or "").strip() or (
            f"{qty_min} ~ {qty_max} 게임머니 팝니다."
            if use_split
            else f"{qty_min} 게임머니 팝니다."
        )
        title = fill_title_qty_interval(title, qty_min, qty_max)
        description = (description or "").strip()
        if not description:
            description = (
                f"{qty_min} ~ {qty_max} 게임머니 팝니다.\n즉시거래 가능"
                if use_split
                else f"{qty_min} 게임머니 팝니다.\n즉시거래 가능"
            )

        result: dict[str, Any] = {
            "ok": False,
            "dry_run": dry_run,
            "label": label,
            "server": server,
            "quantity": quantity,
            "qty_min": qty_min,
            "qty_max": qty_max,
            "mode": "split" if use_split else "general",
            "unit_price": unit,
            "write_price": write_unit,
            "trade_unit": trade_unit,
            "total_price": total,
            "title": title,
            "description": description,
            "steps": [],
            "error": "",
            "how": "ui",
        }

        def step(msg: str) -> None:
            result["steps"].append(msg)

        async def _accept(dialog):  # type: ignore[no-untyped-def]
            try:
                await dialog.accept()
            except Exception:
                pass

        self.page.on("dialog", _accept)

        try:
            # 1) 打开上架页（批量上架时只打开一次，避免每区服闪窗）
            sell_url = f"https://www.itemmania.com/sell/?game={game_code}"
            batch = bool(getattr(self, "_auto_list_batch", False))
            sell_open = bool(getattr(self, "_auto_list_sell_open", False))

            async def _open_sell() -> str:
                await self.page.goto(
                    sell_url, wait_until="domcontentloaded", timeout=60000
                )
                await self._sleep_unless_aborted(1.2)
                return self.page.url or ""

            cur = self.page.url or ""
            # 仅在真正的填表页复用；成功页 index_view 必须重新打开/点「추가 등록」
            on_form = bool(
                await self.page.evaluate(
                    """() => {
                      const url = location.href || '';
                      if (/index_view\\.html/i.test(url)) return false;
                      return !!(
                        document.getElementById('frmSell')
                        || document.getElementById('searchRegGameServer')
                        || document.getElementById('user_division_price')
                        || document.getElementById('ok_btn')
                      );
                    }"""
                )
            ) if (batch and sell_open and "/sell/" in cur) else False
            if batch and sell_open and on_form:
                step("复用上架页（同批次）")
            else:
                cur = await _open_sell()
                step(f"打开 {sell_url}")
                if batch:
                    self._auto_list_sell_open = True  # type: ignore[attr-defined]

            # 填写分割单位失败（
            if "login" in cur or "p_login" in cur:
                step("上架页要求登录，尝试自动登录…")
                if batch:
                    result["error"] = "未登录 Itemmania，请先点「登录 Itemmania」"
                    step(result["error"])
                    return result
                from db.credentials import get_cred

                cred = get_cred("itemmania") or {}
                await self.login(
                    username=str(cred.get("username") or ""),
                    password=str(cred.get("password") or ""),
                )
                cur = await _open_sell()
                step("登录后重新打开上架页")
                if "login" in cur or "p_login" in cur:
                    # 上架页要求登录，尝试自动登录…?
                    has_form = False
                    try:
                        has_form = bool(
                            await self.page.locator(
                                "#frmSell, #searchRegGameServer, #process_area"
                            ).count()
                        )
                    except Exception:
                        has_form = False
                    if not has_form:
                        result["error"] = "未登录 Itemmania，请先在浏览器完成登录"
                        step(result["error"])
                        return result
                    step("仍在登录 URL，但检测到上架表单，继续")

            # 1) 确保在上架页（直接跳转，避免误点侧边栏「상품등록 알리미」等隐藏链接）
            if "/sell/?" not in cur and not cur.rstrip("/").endswith("/sell"):
                if "/sell/list" in cur or "/portal" in cur or "itemmania.com" in cur:
                    cur = await _open_sell()
                    step("跳转到上架页")
                    if "login" in cur or "p_login" in cur:
                        result["error"] = "登录后重新打开上架页"
                        step(result["error"])
                        return result
                    if "/sell/?" not in cur and not cur.rstrip("/").endswith("/sell"):
                        btn = self.page.locator(
                            'a[href="/sell/"], a[href*="/sell/?"], a.trade-btn-blue'
                        ).filter(has_text=self._SELL_REGISTER_LABEL)
                        if await btn.count() > 0:
                            try:
                                async with self.page.expect_navigation(
                                    timeout=15000, wait_until="domcontentloaded"
                                ):
                                    await btn.first.click(timeout=10000)
                            except Exception:
                                await btn.first.click(timeout=10000)
                                await self._sleep_unless_aborted(1.5)
                            step("点击 상품등록")
                            cur = self.page.url or ""
                            if "login" in cur or "p_login" in cur:
                                result["error"] = "登录后重新打开上架页"
                                step(result["error"])
                                return result

            await self._dismiss_blocking_popups()

            # 2) 选择 게임머니
            clicked_money = False
            try:
                money = self.page.locator("#goods_money").first
                if await money.count() > 0:
                    await money.click(timeout=3000)
                    clicked_money = True
            except Exception:
                pass
            if not clicked_money:
                clicked_money = bool(
                    await self.page.evaluate(
                        """() => {
                          const btn = document.getElementById('goods_money');
                          if (btn) { btn.click(); return true; }
                          return false;
                        }"""
                    )
                )
            if clicked_money:
                await self._sleep_unless_aborted(0.6)
                step("点击 상품등록")

            # 3) 选择区服
            if server:
                ok_srv = await self._select_sell_game_server(
                    game_keyword=game_kw, server=server
                )
                if not ok_srv:
                    result["error"] = f"未能选择区服: {game_kw} / {server}"
                    step(result["error"])
                    return result
                step(f"已选区服 {server}")
                await self._sleep_unless_aborted(0.8)
                if "/sell/list" in (self.page.url or ""):
                    await self.page.goto(
                        sell_url, wait_until="domcontentloaded", timeout=60000
                    )
                    await self._sleep_unless_aborted(1.0)
                    await self.page.evaluate(
                        """() => { document.getElementById('goods_money')?.click(); }"""
                    )
                    await self._sleep_unless_aborted(0.4)
                    ok_srv = await self._select_sell_game_server(
                        game_keyword=game_kw, server=server
                    )
                    if not ok_srv:
                        result["error"] = f"选服后跳转列表，重试仍失败: {server}"
                        step(result["error"])
                        return result
                    step("从列表拉回新建页并重选区服")
            else:
                result["error"] = "缺少 server"
                return result

            await self._dismiss_blocking_popups()

            # 4) ? 打开 / 만당
            trade_type = "division" if use_split else "general"
            clicked_type = await self._click_sell_trade_type(trade_type)
            await self._sleep_unless_aborted(1.0)
            step(
                ("选择 분할销售" if use_split else "选择 일반销售")
                + ("" if clicked_type else "从列表拉回新建页并重选区服")
            )

            # 5) 리니지클래식?
            ready = await self._wait_sell_qty_fields(split=use_split, timeout_ms=10000)
            if not ready and use_split:
                # 已选区服 从列表拉回新建页并重选区服?
                await self._click_sell_trade_type("division")
                await self._sleep_unless_aborted(1.0)
                ready = await self._wait_sell_qty_fields(split=True, timeout_ms=8000)
            if not ready and use_split:
                # 登录后重新打开上架页만당
                if await self._wait_sell_qty_fields(split=False, timeout_ms=4000):
                    await self._click_sell_trade_type("division")
                    await self._sleep_unless_aborted(1.0)
                    ready = await self._wait_sell_qty_fields(split=True, timeout_ms=8000)
            if not ready:
                snap = await self._sell_form_snapshot()
                result["error"] = (
                    f"上架表单数量栏未出现（url={snap.get('url','')[:80]} "
                    f"goods={snap.get('goods')} min={snap.get('qmin')} "
                    f"qty={snap.get('q')}?"
                )
                step(result["error"])
                return result

            # 6) 만당?
            if use_split:
                qty_ok = await self._fill_split_quantity(qty_min, qty_max)
                if not qty_ok:
                    result["error"] = f"填写数量区间失败: {qty_min}~{qty_max}"
                    step(result["error"])
                    return result
                step(f"数量区间 {qty_min} ~ {qty_max}")
                # 100 / 1000만당；写完再按快照恢复数量（切 만 会冲掉 min/max）
                qty_snap = await self._snapshot_edit_qty()
                div_ok = await self._ensure_split_division_unit(
                    trade_abs, qty_snap, restore=True
                )
                if not div_ok:
                    div_ok = await self._ensure_split_division_unit(
                        trade_abs, qty_snap, restore=True
                    )
                if not div_ok:
                    # 页面已显示目标数字则放行（校验过严时仍可继续写价）
                    try:
                        shown = int(
                            await self.page.evaluate(
                                """() => {
                                  const dig = (v) => parseInt(String(v||'').replace(/[^0-9]/g,''),10)||0;
                                  return dig(document.getElementById('user_division_unit')?.value)
                                    || dig(document.getElementById('user_division_unit_tmp')?.value);
                                }"""
                            )
                            or 0
                        )
                        div_ok = shown == int(trade_unit)
                    except Exception:
                        div_ok = False
                if not div_ok:
                    result["error"] = f"填写分割单位失败（{trade_unit}만당）"
                    step(result["error"])
                    return result
                step(f"分割单位 {trade_unit}만당")
                await self._uncheck_bulk_discount()
            else:
                qty_ok = await self._fill_general_quantity(qty_min)
                if not qty_ok:
                    result["error"] = f"填写数量失败: {qty_min}"
                    step(result["error"])
                    return result
                step(f"数量 {qty_min}")

            # 7) 만당?
            if use_split:
                filled = await self._fill_price_field(
                    "#user_division_price", str(write_unit)
                )
                if not filled:
                    # 登录后重新打开上架页
                    filled = await self._fill_price_field(
                        "input[name='user_division_price']", str(write_unit)
                    )
                if not filled:
                    result["error"] = f"填写单价失败: {write_unit}"
                    step(result["error"])
                    return result
                step(
                    f"单价 {write_unit}원/{trade_unit}만당"
                    f"（千万口径 {unit}，参考总价≈{total}）"
                )
                await self._clear_market_price_block_if_needed(
                    sel="#user_division_price"
                )
                await self._uncheck_bulk_discount()
            else:
                filled = await self._fill_price_field("#user_price", str(total))
                if not filled:
                    filled = await self._fill_price_field(
                        "#user_division_price", str(unit)
                    )
                if not filled:
                    result["error"] = f"填写价格失败: total={total}"
                    step(result["error"])
                    return result
                step(f"总价 {total}원（单价 {unit}）")
                await self._clear_market_price_block_if_needed(sel="#user_price")

            # 8) 만당
            try:
                await self.page.evaluate(
                    """(title) => {
                      const el = document.getElementById('user_title')
                        || document.querySelector('[name="user_title"]');
                      if (!el) return false;
                      el.value = title;
                      el.dispatchEvent(new Event('input', { bubbles: true }));
                      el.dispatchEvent(new Event('change', { bubbles: true }));
                      return true;
                    }""",
                    title,
                )
                step(f"标题 {title}")
            except Exception:
                pass

            # 8b) 已选区服 ? #user_text + 리니지클래식
            try:
                desc_ok = await self.page.evaluate(
                    """(text) => {
                      const esc = (s) => String(s || '')
                        .replace(/&/g, '&amp;')
                        .replace(/</g, '&lt;')
                        .replace(/>/g, '&gt;');
                      const lines = String(text || '').split(/\\r?\\n/);
                      const html = lines.map(l => '<p>' + (esc(l) || '<br>') + '</p>').join('');
                      const ta = document.getElementById('user_text')
                        || document.querySelector('[name="user_text"]');
                      if (ta) {
                        ta.value = html;
                        ta.dispatchEvent(new Event('input', { bubbles: true }));
                        ta.dispatchEvent(new Event('change', { bubbles: true }));
                      }
                      const ed = window.editor;
                      if (ed) {
                        try {
                          if (typeof ed.setHTML === 'function') ed.setHTML(html);
                          else if (typeof ed.setHtml === 'function') ed.setHtml(html);
                          else if (typeof ed.setData === 'function') ed.setData(html);
                          else if (typeof ed.setMarkdown === 'function') ed.setMarkdown(text);
                          else if (ed.core && typeof ed.core.setHTML === 'function') {
                            ed.core.setHTML(html);
                          }
                        } catch (e) {}
                      }
                      const root = document.querySelector(
                        '#editor [contenteditable="true"], #editor .ProseMirror, '
                        + '#editor .toastui-editor-contents, #editor .ql-editor, #editor'
                      );
                      if (root) {
                        const target = root.getAttribute
                          && root.getAttribute('contenteditable') === 'true'
                          ? root
                          : (root.querySelector('[contenteditable="true"]') || root);
                        if (target) {
                          target.innerHTML = html;
                          target.dispatchEvent(new Event('input', { bubbles: true }));
                        }
                      }
                      return !!(ta || ed || root);
                    }""",
                    description,
                )
                if desc_ok:
                    step("리니지클래식")
                else:
                    step("登录后重新打开上架页")
            except Exception as exc:
                step(f"填写数量区间失败: {exc}")

            # 填表
            if character:
                try:
                    await self.page.evaluate(
                        """(name) => {
                          const el = document.getElementById('user_character')
                            || document.querySelector('[name="user_character"]');
                          if (!el) return false;
                          el.value = name;
                          el.dispatchEvent(new Event('input', { bubbles: true }));
                          return true;
                        }""",
                        character,
                    )
                    step(f"角色名 {character}")
                except Exception:
                    pass

            await self._skip_premium_upsell()
            await self._dismiss_blocking_popups()
            await self._uncheck_bulk_discount()

            if dry_run:
                result["ok"] = True
                result["error"] = ""
                step("Dry-run：已填表，未点销售注册")
                return result

            # 9) 点击 판매 등록?已选区服 #ok_btn / button.sell_reg 만당?
            clicked = await self._click_sell_register_submit()
            if not clicked:
                result["error"] = "未找到或未能点击 판매 등록"
                step(result["error"])
                return result
            step("点击 판매 등록")
            await self._sleep_unless_aborted(1.0)

            # 10) 确认弹层 확인
            await self._dismiss_blocking_popups()
            confirmed = await self.page.evaluate(
                """() => {
                  const nodes = Array.from(document.querySelectorAll(
                    'button, a, input[type=button], input[type=submit]'
                  ));
                  const hit = nodes.find(n => {
                    const t = (n.innerText || n.value || '').replace(/\\s+/g, ' ').trim();
                    const vis = !!(n.offsetParent || n.getClientRects().length);
                    return vis && (t === '확인' || t === '등록' || t === '판매 등록');
                  });
                  if (hit) { hit.click(); return true; }
                  return false;
                }"""
            )
            if confirmed:
                step("确认弹层 확인")
            await self._skip_premium_upsell()
            await self._dismiss_blocking_popups()

            # 成功页：/sell/index_view.html「상품이 정상적으로 등록되었습니다」
            # 勿用 confirmed 冒充成功；也勿把 index_view 当成仍停在填表页
            left_form = False
            page_err = ""

            async def _listing_success_state() -> tuple[bool, str]:
                try:
                    st = await self.page.evaluate(
                        """() => {
                          const url = location.href || '';
                          const body = (document.body && document.body.innerText) || '';
                          if (/index_view\\.html/i.test(url)) return [true, 'index_view'];
                          if (/정상적으로\\s*등록/.test(body)) return [true, 'body'];
                          if (/sell_regist|myroom/i.test(url)) return [true, 'myroom'];
                          if (/\\/sell\\/(?:list|regist)/i.test(url)
                              && !/index_view/i.test(url)
                              && !/sell\\/\\?/.test(url)
                              && !/\\/sell\\/?$/.test(url.split('#')[0]))
                            return [true, 'sell_list'];
                          const warn =
                            document.getElementById('warn_txt')
                            || document.getElementById('warn_price_txt')
                            || document.getElementById('warn_quantity_txt')
                            || document.querySelector('.warn, .error, .alert');
                          const t = ((warn && warn.innerText) || '').trim();
                          if (t && t.length < 200) return [false, t];
                          const m = body.match(
                            /(?:등록\\s*실패|중복\\s*등록|이미\\s*등록|오류|실패)[^\\n]{0,80}/
                          );
                          return [false, m ? m[0].trim() : ''];
                        }"""
                    )
                    if isinstance(st, (list, tuple)) and len(st) >= 2:
                        return bool(st[0]), str(st[1] or "")
                    return False, ""
                except Exception:
                    return False, ""

            for _ in range(24):
                await self._sleep_unless_aborted(0.5)
                ok_flag, tip = await _listing_success_state()
                if ok_flag:
                    left_form = True
                    break
                if tip:
                    page_err = tip
                    break
                await self._dismiss_blocking_popups()
                await self._skip_premium_upsell()

            if left_form:
                result["ok"] = True
                result["error"] = ""
                step("판매등록 完成（成功页 index_view / 已离开上架页）")
                # 批量上架：从成功页回到填表页，供下一区服复用
                if batch:
                    try:
                        more = self.page.locator("a, button").filter(
                            has_text=re.compile(r"추가\s*등록")
                        )
                        if await more.count() > 0:
                            try:
                                async with self.page.expect_navigation(
                                    timeout=12000, wait_until="domcontentloaded"
                                ):
                                    await more.first.click()
                            except Exception:
                                await more.first.click()
                                await self._sleep_unless_aborted(1.0)
                            step("点击 추가 등록하기")
                        else:
                            await self.page.goto(
                                sell_url,
                                wait_until="domcontentloaded",
                                timeout=45000,
                            )
                            await self._sleep_unless_aborted(0.8)
                            step("返回上架填表页")
                        self._auto_list_sell_open = True  # type: ignore[attr-defined]
                    except Exception as exc:
                        step(f"返回上架页失败: {exc}")
                        try:
                            self._auto_list_sell_open = False  # type: ignore[attr-defined]
                        except Exception:
                            pass
            else:
                result["ok"] = False
                result["error"] = page_err or "点击注册后仍停留在上架页（可能未真正挂上）"
                step(result["error"])
            return result
        except Exception as exc:
            result["error"] = str(exc)
            step(f"异常: {exc}")
            return result

    async def _click_sell_register_submit(self) -> bool:
        """点击上架页蓝色「판매 등록」."""
        await self._skip_premium_upsell()
        await self._dismiss_blocking_popups()
        # 1) 打开 #ok_btn / .sell_reg登录后重新打开上架页?
        for sel in ("#ok_btn", "button.sell_reg", "button.btn_blue", "#sell_ok"):
            try:
                btn = self.page.locator(sel).first
                if await btn.count() == 0:
                    continue
                try:
                    await btn.scroll_into_view_if_needed()
                except Exception:
                    pass
                try:
                    await btn.click(timeout=4000)
                    return True
                except Exception:
                    try:
                        await btn.click(timeout=3000, force=True)
                        return True
                    except Exception:
                        pass
            except Exception:
                continue
        # 2) 填写分割单位失败（
        try:
            btn = self.page.get_by_role(
                "button", name=re.compile(r"판매\s*등록")
            ).first
            if await btn.count() > 0:
                try:
                    await btn.click(timeout=4000)
                    return True
                except Exception:
                    await btn.click(timeout=3000, force=True)
                    return True
        except Exception:
            pass
        try:
            btn = self.page.locator("button, a, input[type=submit]").filter(
                has_text=re.compile(r"판매\s*등록")
            )
            n = await btn.count()
            for i in range(min(n, 6)):
                item = btn.nth(i)
                try:
                    if not await item.is_visible():
                        continue
                    await item.scroll_into_view_if_needed()
                    await item.click(timeout=3000)
                    return True
                except Exception:
                    try:
                        await item.click(timeout=2000, force=True)
                        return True
                    except Exception:
                        continue
        except Exception:
            pass
        # 3) JS 만당
        try:
            return bool(
                await self.page.evaluate(
                    """() => {
                      const prefer = document.querySelector(
                        '#ok_btn, button.sell_reg, button.btn_blue'
                      );
                      if (prefer) { prefer.click(); return true; }
                      const nodes = Array.from(document.querySelectorAll(
                        'button, a, input[type=button], input[type=submit]'
                      ));
                      const hit = nodes.find(n => {
                        const t = (n.innerText || n.value || '').replace(/\\s+/g, '');
                        const vis = !!(n.offsetParent || n.getClientRects().length);
                        return vis && t.includes('만당') && t.includes('만당')
                          && !t.includes('만당') && !t.includes('만당');
                      });
                      if (hit) { hit.click(); return true; }
                      return false;
                    }"""
                )
            )
        except Exception:
            return False

    async def _dismiss_gs_list_overlay(self) -> None:
        """关闭区服搜索下拉，避免 ul 挡住后续点击.

        不用 Escape：站点里 Escape 会清掉已选游戏。
        """
        try:
            await self.page.evaluate(
                """() => {
                  document.querySelectorAll(
                    '.g_search_wrapper .gs_list, .g_search_wrapper ul.gs_list, ul.gs_list'
                  ).forEach((el) => {
                    el.style.display = 'none';
                    el.style.visibility = 'hidden';
                    el.style.pointerEvents = 'none';
                  });
                }"""
            )
        except Exception:
            pass
        await self._sleep_unless_aborted(0.2)

    async def _click_sell_trade_type(self, want: str) -> bool:
        """Click 일반/분할 on sell form（先清下拉遮罩，再 Playwright 点?."""
        await self._dismiss_gs_list_overlay()
        typ = "division" if want == "division" else "general"
        try:
            btn = self.page.locator(f".select_sell[data-type='{typ}']").first
            if await btn.count() > 0:
                try:
                    await btn.click(timeout=4000)
                except Exception:
                    # 리니지클래식만당
                    await btn.click(timeout=4000, force=True)
                await self._sleep_unless_aborted(0.8)
                return True
        except Exception:
            pass
        try:
            return bool(
                await self.page.evaluate(
                    """(want) => {
                      const typ = want === 'division' ? 'division' : 'general';
                      const n = document.querySelector(`.select_sell[data-type="${typ}"]`);
                      if (!n) return false;
                      n.removeAttribute('disabled');
                      n.disabled = false;
                      n.click();
                      return true;
                    }""",
                    want,
                )
            )
        except Exception:
            return False

    async def _wait_sell_qty_fields(
        self, *, split: bool, timeout_ms: int = 8000
    ) -> bool:
        sel = (
            "#user_quantity_min_tmp, #user_quantity_min"
            if split
            else "#user_quantity_tmp, #user_quantity"
        )
        try:
            await self.page.wait_for_selector(sel, timeout=timeout_ms, state="attached")
            return True
        except Exception:
            return False

    async def _sell_form_snapshot(self) -> dict[str, Any]:
        try:
            return await self.page.evaluate(
                """() => {
                  const g = (id) => document.getElementById(id)?.value || null;
                  return {
                    url: location.href,
                    goods: g('user_goods_type'),
                    q: g('user_quantity_tmp') || g('user_quantity'),
                    qmin: g('user_quantity_min_tmp') || g('user_quantity_min'),
                    qmax: g('user_quantity_max_tmp') || g('user_quantity_max'),
                  };
                }"""
            )
        except Exception as exc:
            return {"error": str(exc), "url": self.page.url or ""}

    async def _parse_qty_token(
        self, quantity: str
    ) -> tuple[str, str, int] | None:
        """Return (per_display, unit, abs_value) for 1억 / 5000만."""
        t = (quantity or "").replace(",", "").replace(" ", "")
        m = re.search(r"([\d.]+)\s*억", t)
        if m:
            qty_abs = int(float(m.group(1)) * 100_000_000)
            per = float(m.group(1))
            per_s = str(int(per)) if abs(per - int(per)) < 1e-9 else str(per)
            return per_s, "억", qty_abs
        m = re.search(r"([\d.]+)\s*만", t)
        if m:
            qty_abs = int(float(m.group(1)) * 10_000)
            per = float(m.group(1))
            per_s = str(int(per)) if abs(per - int(per)) < 1e-9 else str(per)
            return per_s, "만", qty_abs
        digits = re.sub(r"[^\d]", "", t)
        if not digits:
            return None
        qty_abs = int(digits)
        return str(max(1, qty_abs // 10_000)), "만", qty_abs

    async def _page_has_split_division_fields(self) -> bool:
        """编辑/上架页是否存在 분할단위 / 单价字段."""
        try:
            return bool(
                await self.page.evaluate(
                    """() => !!(
                      document.getElementById('user_division_unit')
                      || document.getElementById('user_division_unit_tmp')
                      || document.getElementById('user_division_price')
                    )"""
                )
            )
        except Exception:
            return False

    @staticmethod
    def _split_qty_unit(
        min_abs: int, max_abs: int, *, prefer_man: bool
    ) -> tuple[str, int]:
        """选择数量填写单位.

        整亿区间优先「억」（尤其 1억~10억）：用「만」会写成 100000，站点常截断/清空。
        분할单价单在随后单独写 100/1000만당（必要时再切 만）。
        无分割单位时整亿仍用「억」直接填 1/5，避免 50000만 被站点改坏。
        """
        if min_abs % 100_000_000 == 0 and max_abs % 100_000_000 == 0:
            # ≥5억 上限用 억，避免 50000+ 万位数字
            if max_abs >= 500_000_000 or not prefer_man:
                return "억", 100_000_000
        if prefer_man and min_abs % 10_000 == 0 and max_abs % 10_000 == 0:
            return "만", 10_000
        if min_abs % 100_000_000 == 0 and max_abs % 100_000_000 == 0:
            return "억", 100_000_000
        if min_abs % 10_000 == 0 and max_abs % 10_000 == 0:
            return "만", 10_000
        return "1", 1

    async def _fill_split_quantity(self, qty_min: str, qty_max: str) -> bool:
        """写入 분할 min~max，并尽量保留原有「N개당」分割单位."""
        parsed_min = await self._parse_qty_token(qty_min)
        parsed_max = await self._parse_qty_token(qty_max)
        if not parsed_min or not parsed_max:
            return False
        min_abs = int(parsed_min[2])
        max_abs = int(parsed_max[2])
        if max_abs < min_abs:
            max_abs = min_abs

        prefer_man = await self._page_has_split_division_fields()
        unit, factor = self._split_qty_unit(
            min_abs, max_abs, prefer_man=prefer_man
        )
        min_per = max(1, min_abs // factor)
        max_per = max(min_per, max_abs // factor)

        try:
            ok = await self.page.evaluate(
                """({ unit, minPer, maxPer, minAbs, maxAbs, factor }) => {
                  const unitMap = {
                    '1': 1, '만': 10000, '억': 100000000, '조': 1000000000000
                  };
                  const readAbs = (tmpId, hidId, fallbackUnit) => {
                    const tmp = document.getElementById(tmpId);
                    const ds = Number(tmp && tmp.dataset && tmp.dataset.value) || 0;
                    if (ds > 0) return ds;
                    const hid = document.getElementById(hidId);
                    const n = parseInt(
                      String((hid && hid.value) || '').replace(/[^0-9]/g, ''),
                      10
                    ) || 0;
                    const uel = document.getElementById('gamemoney_unit1')
                      || document.getElementById('gamemoney_unit');
                    const u = (uel && uel.value) || fallbackUnit;
                    return n > 0 ? n * (unitMap[u] || factor) : 0;
                  };
                  const savedDivAbs = readAbs(
                    'user_division_unit_tmp', 'user_division_unit', unit
                  );
                  const setU = (u) => {
                    for (const id of [
                      'gamemoney_unit', 'gamemoney_unit1', 'gamemoney_unit2'
                    ]) {
                      const el = document.getElementById(id);
                      if (el) el.value = u;
                    }
                    try {
                      if (typeof setUnit === 'function') setUnit(u, 'division');
                    } catch (e) {}
                  };
                  const stream = (type, v) => {
                    if (typeof qtyStreamSetValue !== 'function') return;
                    try { qtyStreamSetValue(String(v), type); } catch (e) {}
                  };
                  const forceAbs = (type, per, abs, u) => {
                    const tmpId = type === 'min'
                      ? 'user_quantity_min_tmp' : 'user_quantity_max_tmp';
                    const hidId = type === 'min'
                      ? 'user_quantity_min' : 'user_quantity_max';
                    const tmp = document.getElementById(tmpId);
                    const hid = document.getElementById(hidId);
                    const shown = u === '1' ? String(per) : (String(per) + u);
                    if (tmp) {
                      tmp.value = shown;
                      if (tmp.dataset) tmp.dataset.value = String(abs);
                    }
                    if (hid) {
                      hid.value = String(per);
                      if (hid.dataset) hid.dataset.value = String(abs);
                    }
                  };
                  const writeMinMax = (u, minP, maxP) => {
                    setU(u);
                    stream('min', '');
                    stream('max', '');
                    stream('min', minP);
                    stream('max', maxP);
                  };

                  writeMinMax(unit, minPer, maxPer);
                  let a = readAbs('user_quantity_min_tmp', 'user_quantity_min', unit);
                  let b = readAbs('user_quantity_max_tmp', 'user_quantity_max', unit);
                  if (a !== minAbs || b !== maxAbs) {
                    writeMinMax(unit, minPer, maxPer);
                    forceAbs('min', minPer, minAbs, unit);
                    forceAbs('max', maxPer, maxAbs, unit);
                    a = readAbs('user_quantity_min_tmp', 'user_quantity_min', unit);
                    b = readAbs('user_quantity_max_tmp', 'user_quantity_max', unit);
                  }

                  // 写回分割单位；当前单位无法表达时切回 만
                  if (savedDivAbs > 0) {
                    let uNow = unit;
                    let fNow = factor;
                    if (savedDivAbs < fNow || (savedDivAbs % fNow) !== 0) {
                      uNow = '만';
                      fNow = 10000;
                      const minP = Math.max(1, Math.round(minAbs / fNow));
                      const maxP = Math.max(minP, Math.round(maxAbs / fNow));
                      writeMinMax(uNow, minP, maxP);
                      forceAbs('min', minP, minAbs, uNow);
                      forceAbs('max', maxP, maxAbs, uNow);
                    }
                    const divPer = Math.max(1, Math.round(savedDivAbs / fNow));
                    stream('div_unit', divPer);
                    const dHid = document.getElementById('user_division_unit');
                    const dTmp = document.getElementById('user_division_unit_tmp');
                    if (dHid) dHid.value = String(divPer);
                    if (dTmp) {
                      dTmp.value = String(divPer);
                      if (dTmp.dataset) dTmp.dataset.value = String(savedDivAbs);
                    }
                    a = readAbs('user_quantity_min_tmp', 'user_quantity_min', uNow);
                    b = readAbs('user_quantity_max_tmp', 'user_quantity_max', uNow);
                  }
                  try {
                    if (typeof updateResult === 'function') updateResult({});
                  } catch (e) {}
                  return a === minAbs && b === maxAbs;
                }""",
                {
                    "unit": unit,
                    "minPer": min_per,
                    "maxPer": max_per,
                    "minAbs": min_abs,
                    "maxAbs": max_abs,
                    "factor": factor,
                },
            )
            await self._sleep_unless_aborted(0.25)
            if ok:
                return True
            # ?만（千万口径 10 登录后重新打开上架页? 50000?
            check = await self.page.evaluate(
                """({ minAbs, maxAbs }) => {
                  const absOf = (tmpId, hidId, unit) => {
                    const tmp = document.getElementById(tmpId);
                    const ds = Number(tmp && tmp.dataset && tmp.dataset.value) || 0;
                    if (ds > 0) return ds;
                    const hid = document.getElementById(hidId);
                    const n = parseInt(
                      String((hid && hid.value) || '').replace(/[^0-9]/g, ''),
                      10
                    ) || 0;
                    const f = ({ '만': 10000, '억': 100000000, '조': 1000000000000, '1': 1 })[unit]
                      || 1;
                    return n * f;
                  };
                  const u = document.getElementById('gamemoney_unit1')?.value
                    || document.getElementById('gamemoney_unit')?.value
                    || '억';
                  const a = absOf('user_quantity_min_tmp', 'user_quantity_min', u);
                  const b = absOf('user_quantity_max_tmp', 'user_quantity_max', u);
                  return { ok: a === minAbs && b === maxAbs, a, b, u };
                }""",
                {"minAbs": min_abs, "maxAbs": max_abs},
            )
            if isinstance(check, dict) and check.get("ok"):
                return True
            # 만（千万口径 qtyStream + dataset角色名 type 만당?
            await self.page.evaluate(
                """({ unit, minPer, maxPer, minAbs, maxAbs }) => {
                  for (const id of ['gamemoney_unit1', 'gamemoney_unit2', 'gamemoney_unit']) {
                    const el = document.getElementById(id);
                    if (el) el.value = unit;
                  }
                  try { if (typeof setUnit === 'function') setUnit(unit, 'division'); } catch (e) {}
                  if (typeof qtyStreamSetValue === 'function') {
                    qtyStreamSetValue(String(minPer), 'min');
                    qtyStreamSetValue(String(maxPer), 'max');
                  }
                  for (const [tmpId, hidId, per, abs] of [
                    ['user_quantity_min_tmp', 'user_quantity_min', minPer, minAbs],
                    ['user_quantity_max_tmp', 'user_quantity_max', maxPer, maxAbs],
                  ]) {
                    const tmp = document.getElementById(tmpId);
                    const hid = document.getElementById(hidId);
                    const shown = unit === '1' ? String(per) : (String(per) + unit);
                    if (tmp) {
                      tmp.value = shown;
                      if (tmp.dataset) tmp.dataset.value = String(abs);
                    }
                    if (hid) hid.value = String(per);
                  }
                }""",
                {
                    "unit": unit,
                    "minPer": min_per,
                    "maxPer": max_per,
                    "minAbs": min_abs,
                    "maxAbs": max_abs,
                },
            )
            await self._sleep_unless_aborted(0.2)
            check2 = await self.page.evaluate(
                """({ minAbs, maxAbs }) => {
                  const a = Number(
                    document.getElementById('user_quantity_min_tmp')?.dataset?.value
                  ) || 0;
                  const b = Number(
                    document.getElementById('user_quantity_max_tmp')?.dataset?.value
                  ) || 0;
                  return a === minAbs && b === maxAbs;
                }""",
                {"minAbs": min_abs, "maxAbs": max_abs},
            )
            return bool(check2)
        except Exception:
            return False

    async def _select_sell_game_server(
        self, *, game_keyword: str, server: str
    ) -> bool:
        """上架表单选区服：游戏已由 ?game= 预填时，只点服务器行（勿清游戏?."""
        wrap = self.page.locator(
            "#process_area .g_search_wrapper, .g_search_wrapper.warning_has, "
            ".g_search_wrapper"
        ).first
        inp = self.page.locator("#searchRegGameServer").first
        try:
            if await inp.count() == 0:
                return False
        except Exception:
            return False

        base = (
            (server or "")
            .replace("（", "(")
            .replace("）", ")")
            .split("(")[0]
            .split("[")[0]
            .strip()
        ) or (server or "").strip()

        async def _picked_ok() -> bool:
            try:
                return bool(
                    await self.page.evaluate(
                        """({ gameKw, server, base }) => {
                          const gt = document.querySelector('[name=search_game_text]')?.value || '';
                          const gid = document.querySelector('[name=search_game]')?.value || '';
                          const st = document.querySelector('[name=search_server_text]')?.value || '';
                          const sid = document.querySelector('[name=search_server]')?.value || '';
                          const inp = document.querySelector('#searchRegGameServer')?.value || '';
                          const wrap = document.querySelector('.g_search_wrapper')?.innerText || '';
                          // 红字「게임 및 서버를 선택해주세요」= 仅搜索框有字、未真正选中
                          const warn = (wrap + (document.body?.innerText || '')).slice(0, 800);
                          if (/게임\\s*및\\s*서버를\\s*선택/.test(warn)
                              && !(sid && sid !== '0' && sid !== 'all'))
                            return false;
                          const blob = (gt + inp + wrap).replace(/\\s+/g, '');
                          const kw = (gameKw || '').replace(/\\s+/g, '');
                          const gameOk = (kw && blob.includes(kw)) || !!(gid && gid !== '0');
                          if (!gameOk) return false;
                          // 必须有 server id，不能只靠输入框明文（否则会误判已选服）
                          if (!(sid && sid !== '0' && sid !== 'all')) return false;
                          const want = (server || '').replace(/\\s+/g, '');
                          const wantBase = (base || '').replace(/\\s+/g, '');
                          const sblob = (st + inp + wrap).replace(/\\s+/g, '');
                          if (want && sblob.includes(want)) return true;
                          if (wantBase && sblob.includes(wantBase)) return true;
                          if (st && wantBase && st.replace(/\\s+/g, '').includes(wantBase))
                            return true;
                          return true; // sid 已有效
                        }""",
                        {
                            "gameKw": game_keyword,
                            "server": server,
                            "base": base,
                        },
                    )
                )
            except Exception:
                return False

        async def _click_server_li() -> bool:
            # 리니지클래식li 上架页要求登录，尝试自动登录…
            scope = self.page.locator(
                "#process_area .gs_list li, "
                ".g_search_wrapper .gs_list li, "
                ".g_search_frame .gs_list li, "
                ".server.server_t li"
            )
            for needle in (server, base):
                if not needle:
                    continue
                cand = scope.filter(has_text=needle)
                # ?만（千万口径 > 登录后重新打开上架页만당
                prefer = cand.filter(has_text=game_keyword)
                target = prefer if await prefer.count() > 0 else cand
                n = await target.count()
                if n == 0:
                    continue
                # 만당?/登录后重新打开上架页만당
                for i in range(min(n, 8)):
                    item = target.nth(i)
                    try:
                        if not await item.is_visible():
                            continue
                        txt = ((await item.inner_text()) or "").strip()
                        if not txt or len(txt) > 80:
                            continue
                        # 登录后重新打开上架页만당
                        if txt.replace(" ", "") == (game_keyword or "").replace(" ", ""):
                            continue
                        await item.scroll_into_view_if_needed()
                        await item.click(timeout=3000)
                        await self._sleep_unless_aborted(0.8)
                        if await _picked_ok():
                            await self._dismiss_gs_list_overlay()
                            return True
                    except Exception:
                        try:
                            await item.click(timeout=2000, force=True)
                            await self._sleep_unless_aborted(0.8)
                            if await _picked_ok():
                                await self._dismiss_gs_list_overlay()
                                return True
                        except Exception:
                            continue
            return False

        # 1) 上架页要求登录，尝试自动登录…? fill 만당?
        try:
            await inp.click(timeout=3000)
            await self._sleep_unless_aborted(1.0)
            if await _click_server_li():
                return True
        except Exception:
            pass

        # 2) 填写分割单位失败（
        try:
            fav = wrap.get_by_text("즐겨찾기", exact=False).first
            if await fav.count() > 0:
                await fav.click(timeout=3000)
                await self._sleep_unless_aborted(1.0)
                if await _click_server_li():
                    return True
        except Exception:
            pass

        # 3) 上架页要求登录，尝试自动登录…?已选区服 fill 만당?
        try:
            await inp.click(timeout=2000)
            cur = ""
            try:
                cur = (await inp.input_value()) or ""
            except Exception:
                cur = ""
            if ">" in cur and base and base in cur.replace(" ", ""):
                # 만당?
                await self._dismiss_gs_list_overlay()
                return await _picked_ok()
            if game_keyword and game_keyword in cur.replace(" ", "") and ">" not in cur:
                await self.page.keyboard.type(f" {base}", delay=30)
            else:
                await self.page.keyboard.press("Control+A")
                await self.page.keyboard.type(f"{game_keyword} {base}", delay=30)
            await self._sleep_unless_aborted(1.2)
            if await _click_server_li():
                return True
        except Exception:
            pass

        # 禁止仅凭搜索框明文判定已选服（会出现红字「게임 및 서버를 선택해주세요」）
        return False

    async def _fill_general_quantity(self, quantity: str) -> bool:
        """写入一般销售数量，如 1억 / 5000만."""
        qty_abs = 0
        t = (quantity or "").replace(",", "").replace(" ", "")
        m = re.search(r"([\d.]+)\s*억", t)
        if m:
            qty_abs = int(float(m.group(1)) * 100_000_000)
            unit = "억"
            per = float(m.group(1))
            if abs(per - int(per)) < 1e-9:
                per_s = str(int(per))
            else:
                per_s = str(per)
        else:
            m = re.search(r"([\d.]+)\s*만", t)
            if m:
                qty_abs = int(float(m.group(1)) * 10_000)
                unit = "만"
                per = float(m.group(1))
                per_s = str(int(per)) if abs(per - int(per)) < 1e-9 else str(per)
            else:
                digits = re.sub(r"[^\d]", "", t)
                qty_abs = int(digits) if digits else 0
                unit = "만"
                per_s = str(max(1, qty_abs // 10_000)) if qty_abs else "0"
        if qty_abs <= 0:
            return False

        try:
            ok = await self.page.evaluate(
                """({ per, unit, abs }) => {
                  const unitMap = { '만': 10000, '억': 100000000, '조': 1000000000000 };
                  for (const id of ['gamemoney_unit', 'gamemoney_unit1', 'gamemoney_unit2']) {
                    const el = document.getElementById(id);
                    if (el) el.value = unit;
                  }
                  try {
                    if (typeof setUnit === 'function') setUnit(unit, 'general');
                  } catch (e) {}
                  if (typeof qtyStreamSetValue === 'function') {
                    qtyStreamSetValue(String(per), 'general');
                  } else {
                    const tmp = document.getElementById('user_quantity_tmp');
                    const hid = document.getElementById('user_quantity');
                    if (tmp) {
                      tmp.value = String(per);
                      if (tmp.dataset) tmp.dataset.value = String(abs);
                      tmp.dispatchEvent(new Event('input', { bubbles: true }));
                    }
                    if (hid) {
                      hid.value = String(per);
                      if (hid.dataset) hid.dataset.value = String(abs);
                    }
                  }
                  // 校验
                  const hid2 = document.getElementById('user_quantity');
                  const tmp2 = document.getElementById('user_quantity_tmp');
                  const v = (hid2 && hid2.value) || (tmp2 && tmp2.value) || '';
                  return !!String(v).replace(/[^0-9]/g, '');
                }""",
                {"per": per_s, "unit": unit, "abs": qty_abs},
            )
            await self._sleep_unless_aborted(0.35)
            return bool(ok)
        except Exception:
            return False

