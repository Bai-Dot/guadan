"""Itemmania forms: relist mixin."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from adapters.base import MyOrder

class RelistMixin:
    async def relist(
        self,
        *,
        order: MyOrder | dict[str, Any],
        unit_price: int,
    ) -> bool:
        """改价：浏览器打开编辑页改价并点击提交."""
        await self.ensure_browser(headless=False)
        data = order if isinstance(order, dict) else order.to_dict()
        order_id = str(
            data.get("order_id")
            or (data.get("raw") or {}).get("order_id")
            or ""
        ).strip()
        if not order_id:
            return False

        if isinstance(order, dict):
            order.setdefault("raw", {})
            if isinstance(order.get("raw"), dict):
                order["raw"]["relist_how"] = "ui"
        elif hasattr(order, "raw") and isinstance(order.raw, dict):
            order.raw["relist_how"] = "ui"

        return await self._relist_via_ui(
            order=order,
            unit_price=unit_price,
            order_id=order_id,
            data=data,
        )

    async def _relist_via_ui(
        self,
        *,
        order: MyOrder | dict[str, Any],
        unit_price: int,
        order_id: str,
        data: dict[str, Any],
    ) -> bool:
        """挂单列表点商品 → 수정하기 → 改价格 → 提交."""
        view_url = (
            f"https://www.itemmania.com/myroom/sell/sell_regist_view.html?id={order_id}"
        )
        edit_url = (
            f"https://www.itemmania.com/myroom/sell/sell_re_reg.html?id={order_id}"
        )

        def _set_fail(reason: str) -> None:
            try:
                if isinstance(order, dict):
                    order.setdefault("raw", {})
                    if isinstance(order.get("raw"), dict):
                        order["raw"]["relist_fail"] = reason
                elif hasattr(order, "raw") and isinstance(order.raw, dict):
                    order.raw["relist_fail"] = reason
            except Exception:
                pass

        async def _accept(dialog):  # type: ignore[no-untyped-def]
            # 改价过程中：删除类确认一律拒绝，避免误删整页挂单
            try:
                msg = str(getattr(dialog, "message", "") or "")
                if re.search(r"삭제|delete|삭제하", msg, re.I):
                    await dialog.dismiss()
                    return
                await dialog.accept()
            except Exception:
                pass

        self.page.on("dialog", _accept)
        opened = False
        try:
            await self.page.goto(
                edit_url, wait_until="domcontentloaded", timeout=45000
            )
            await asyncio.sleep(1.0)
            if "sell_re_reg" in (self.page.url or "") or "re_reg" in (
                self.page.url or ""
            ):
                opened = True
        except Exception:
            opened = False

        if not opened:
            try:
                await self.page.goto(
                    view_url, wait_until="domcontentloaded", timeout=45000
                )
                await asyncio.sleep(0.8)
                btn = self.page.locator("a, button").filter(
                    has_text=re.compile(r"^수정하기$")
                )
                if await btn.count() > 0:
                    try:
                        async with self.page.expect_navigation(
                            timeout=12000, wait_until="domcontentloaded"
                        ):
                            await btn.first.click()
                    except Exception:
                        await btn.first.click()
                        await asyncio.sleep(1.5)
                    opened = True
            except Exception:
                opened = False

        if not opened:
            # Last resort: list page may only show page-1 cards
            try:
                await self._goto_sell_list(1)
                clicked = await self.page.evaluate(
                    """(oid) => {
                      const links = Array.from(document.querySelectorAll('a[href]'));
                      const a = links.find(x => (x.href || '').includes('id=' + oid)
                        || (x.href || '').includes(oid));
                      if (a) { a.click(); return true; }
                      const nodes = Array.from(document.querySelectorAll('a, li, article, div'));
                      for (const n of nodes) {
                        const t = (n.innerText || '');
                        const h = n.href || (n.querySelector && n.querySelector('a')?.href) || '';
                        if ((h && h.includes(oid)) || t.includes(oid)) {
                          (n.closest('a') || n.querySelector('a') || n).click();
                          return true;
                        }
                      }
                      return false;
                    }""",
                    order_id,
                )
                if clicked:
                    await asyncio.sleep(1.2)
                if "sell_regist_view" in (self.page.url or "") or clicked:
                    btn = self.page.locator("a, button").filter(
                        has_text=re.compile(r"^수정하기$")
                    )
                    if await btn.count() > 0:
                        try:
                            async with self.page.expect_navigation(
                                timeout=12000, wait_until="domcontentloaded"
                            ):
                                await btn.first.click()
                        except Exception:
                            await btn.first.click()
                            await asyncio.sleep(1.5)
                        opened = True
            except Exception:
                opened = False

        if not opened or (
            "sell_re_reg" not in (self.page.url or "")
            and "re_reg" not in (self.page.url or "")
        ):
            _set_fail(f"无法打开编辑页 url={(self.page.url or '')[:120]}")
            return False

        await self._dismiss_blocking_popups()

        from core.market_align import label_from_order
        from core.pricing import (
            extract_title_qty_interval,
            is_fixed_qty_order,
            is_unit_price_order,
            mania_round_price,
            mania_trade_unit_abs,
            mania_write_unit_price,
            qty_has_range,
            total_from_unit_qty,
        )

        # 等分割数量加载完再改价；否则提交时站点会因 분할단위>최소수량 把最小数量清空
        await self._wait_edit_qty_ready()
        qty_snap = await self._snapshot_edit_qty()

        label = label_from_order(data) or ""
        qty_text, qty_snap = await self._prepare_edit_qty(data, qty_snap)

        # 有区间 → 写单价；无区间 → 写总价
        # 列表侧判定优先；页面误检不得把「明确总价单」改成单价
        use_unit = is_unit_price_order(data)
        if is_fixed_qty_order(data):
            use_unit = False
        elif qty_has_range(qty_text):
            use_unit = True
        raw_mode = str(
            (data.get("raw") or {}).get("price_mode")
            if isinstance(data.get("raw"), dict)
            else data.get("price_mode")
            or ""
        ).lower()
        order_is_total = (not use_unit) or raw_mode in ("total", "일반", "fixed")
        if raw_mode in ("unit", "split", "분할", "per_100man"):
            order_is_total = False
            use_unit = True
        try:
            page_mode = await self.page.evaluate(
                """() => {
                  const body = (document.body?.innerText || '').replace(/\\s+/g, ' ');
                  // 100만당 / 1000만당 / 천만당 → 单价单
                  if (/100\\s*만\\s*당|1,?000\\s*만\\s*당|천만\\s*당/.test(body)) return 'unit';
                  const qtyBox = Array.from(document.querySelectorAll('div,li,section,dl'))
                    .find(el => {
                      const t = el.innerText || '';
                      return /판매\\s*수량|수량을\\s*입력/.test(t) && t.length < 400;
                    });
                  if (qtyBox) {
                    const nInp = qtyBox.querySelectorAll(
                      'input[type=text], input[type=number], input:not([type])'
                    ).length;
                    if (nInp >= 2) return 'unit';
                    if (/~|～/.test(qtyBox.innerText || '')) return 'unit';
                  }
                  const trade = Array.from(document.querySelectorAll('div,li,section'))
                    .find(el => {
                      const t = el.innerText || '';
                      return /거래\\s*유형/.test(t) && t.length < 300;
                    });
                  if (trade) {
                    const sel = trade.querySelector(
                      '.on, .active, .selected, [aria-pressed=true], input:checked'
                    );
                    const st = ((sel && (sel.innerText || sel.value || '')) || '')
                      + (sel?.closest('label')?.innerText || '');
                    if (/분할|나눠/.test(st)) return 'unit';
                    if (/일반|한번에/.test(st)) return 'total';
                  }
                  return '';
                }"""
            )
            if page_mode == "unit" and not order_is_total:
                use_unit = True
            elif page_mode == "total":
                use_unit = False
            # 列表已明确是总价单：忽略页面 unit 误判
            if order_is_total and raw_mode in ("total", "일반", "fixed"):
                use_unit = False
            if order_is_total and not qty_has_range(qty_text):
                use_unit = False
        except Exception:
            pass

        # 标题 ~1억~5억~ → 一律写单价字段（#user_division_price）
        if extract_title_qty_interval(str(data.get("title") or "")):
            use_unit = True

        unit = max(1, int(unit_price))  # 调度层传入：원/1000만 口径
        # 页面实际당位：优先读分割单位字段，再看文案（避免「평균 시세 / 100만」误判）
        page_abs = 10_000_000
        try:
            page_abs = int(
                await self.page.evaluate(
                    """() => {
                      const g = document.getElementById('gamemoney_unit1')
                        || document.getElementById('gamemoney_unit');
                      const u = (g && g.value) || '만';
                      const div = document.getElementById('user_division_unit_tmp')
                        || document.getElementById('user_division_unit');
                      const n = parseInt(String((div && div.value) || '').replace(/[^0-9]/g,''), 10) || 0;
                      const f = ({ '만': 10000, '억': 100000000, '조': 1000000000000, '1': 1 })[u] || 10000;
                      const fromField = (n > 0) ? (n * f) : 0;
                      // dataset 绝对值更准（qtyStream）
                      let fromDs = 0;
                      try {
                        const ds = div && div.dataset && div.dataset.value;
                        if (ds) fromDs = parseInt(String(ds).replace(/[^0-9]/g,''), 10) || 0;
                      } catch (e) {}
                      const abs = fromDs || fromField;
                      if (abs >= 10000000) return 10000000;
                      if (abs >= 1000000 && abs < 10000000) return 1000000;
                      const body = (document.body?.innerText || '');
                      // 仅匹配挂单당位，避开「전일기준 / 100만 당」市价提示
                      if (/1,?000\\s*만\\s*당|천만\\s*당/.test(body)) return 10000000;
                      // 有明确分割单位字段时不再用 100만 文案兜底
                      if (abs > 0) return abs >= 5000000 ? 10000000 : abs;
                      if (/100\\s*만\\s*당/.test(body)) return 1000000;
                      return 10000000;
                    }"""
                )
                or 10_000_000
            )
        except Exception:
            raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
            blob = " ".join(
                str(x)
                for x in (data.get("quantity"), data.get("title"), raw.get("card_text"))
                if x
            )
            page_abs = mania_trade_unit_abs(blob)

        # 纠正당位：调度层 unit 已是 원/1000만。四位数目标一律按 1000만당 写，
        # 避免编辑页「평균 시세 / 100만」或列表误标把 3320 写成 340。
        try:
            from core.pricing import mania_unit_price_digits_abs

            raw0 = data.get("raw") if isinstance(data.get("raw"), dict) else {}
            blob0 = " ".join(
                str(x)
                for x in (
                    data.get("quantity"),
                    data.get("title"),
                    raw0.get("card_text"),
                    raw0.get("unit_scale"),
                )
                if x
            )
            listed_abs = mania_trade_unit_abs(blob0)
            if int(unit) >= 1000:
                page_abs = 10_000_000
            elif listed_abs == 1_000_000 or mania_unit_price_digits_abs(unit) == 1_000_000:
                page_abs = 1_000_000
            else:
                page_abs = 10_000_000
        except Exception:
            if int(unit) >= 1000:
                page_abs = 10_000_000

        if use_unit:
            # 手动填价：页面数字原样写入（已在调度层 round）
            manual_wp = None
            try:
                raw_m = (
                    data.get("raw")
                    if isinstance(data.get("raw"), dict)
                    else (
                        order.get("raw")
                        if isinstance(order, dict) and isinstance(order.get("raw"), dict)
                        else None
                    )
                )
                if isinstance(raw_m, dict) and raw_m.get("manual_write_price"):
                    manual_wp = int(raw_m["manual_write_price"])
            except (TypeError, ValueError):
                manual_wp = None
            # 先对齐 분할단위，再按最终당位算写入数字
            try:
                await self._ensure_split_division_unit(page_abs, qty_snap)
            except Exception:
                pass
            if manual_wp and manual_wp > 0:
                write_price = manual_wp
            else:
                # 千万口径 → 页面당位数字（1000만당 写 5510；若仍是 100만당 则写 551）
                write_price = mania_write_unit_price(unit, page_trade_abs=page_abs)
        else:
            write_price = total_from_unit_qty(
                unit, qty_text, label=label, platform="itemmania"
            )  # 非区间：写总价
        # Itemmania：个位为零、十位进一（最低 100；否则表单校验失败不保存）
        # 手动价已 round 过；再 round 一次保持一致
        write_price = mania_round_price(write_price)

        # Persist mode for caller logs
        raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
        if isinstance(order, dict):
            order.setdefault("raw", raw if isinstance(raw, dict) else {})
            if isinstance(order.get("raw"), dict):
                order["raw"]["price_mode"] = "unit" if use_unit else "total"
                order["raw"]["write_price"] = write_price
                order["raw"]["page_trade_abs"] = int(page_abs)
        elif hasattr(order, "raw") and isinstance(order.raw, dict):
            order.raw["price_mode"] = "unit" if use_unit else "total"
            order.raw["write_price"] = write_price
            order.raw["page_trade_abs"] = int(page_abs)

        price_plain = str(write_price)

        # 精确字段：분할 → #user_division_price；일반 → #user_price
        filled = False
        sel = (
            "#user_division_price"
            if use_unit
            else "#user_price"
        )
        try:
            loc = self.page.locator(sel)
            if await loc.count() == 0:
                # 页面模式与列表不一致时互换尝试
                alt = "#user_price" if use_unit else "#user_division_price"
                if await self.page.locator(alt).count() > 0:
                    sel = alt
                    use_unit = sel == "#user_division_price"
                    if use_unit:
                        raw_m2 = (
                            data.get("raw")
                            if isinstance(data.get("raw"), dict)
                            else None
                        )
                        manual_wp2 = None
                        try:
                            if isinstance(raw_m2, dict) and raw_m2.get(
                                "manual_write_price"
                            ):
                                manual_wp2 = int(raw_m2["manual_write_price"])
                        except (TypeError, ValueError):
                            manual_wp2 = None
                        if manual_wp2 and manual_wp2 > 0:
                            write_price = mania_round_price(manual_wp2)
                        else:
                            write_price = mania_round_price(
                                mania_write_unit_price(
                                    unit, page_trade_abs=page_abs
                                )
                            )
                    else:
                        write_price = mania_round_price(
                            total_from_unit_qty(
                                unit,
                                qty_text,
                                label=label,
                                platform="itemmania",
                            )
                        )
                    price_plain = str(write_price)
                    if isinstance(order, dict) and isinstance(order.get("raw"), dict):
                        order["raw"]["price_mode"] = (
                            "unit" if use_unit else "total"
                        )
                        order["raw"]["write_price"] = write_price
                    elif hasattr(order, "raw") and isinstance(order.raw, dict):
                        order.raw["price_mode"] = "unit" if use_unit else "total"
                        order.raw["write_price"] = write_price
                    loc = self.page.locator(sel)
            if await loc.count() > 0:
                # 只改价：勿 blur/focusout（会跑站点校验，可能清空最小数量）
                filled = await self._fill_price_field(sel, price_plain)
        except Exception:
            filled = False

        if not filled:
            _set_fail(f"未写入价格字段 sel={sel} mode={'unit' if use_unit else 'total'}")
            return False

        # 写价后可能再次清空「개 당」/数量；补分割单位并强制恢复 min/max
        # （1억~10억 切 만 时站点常清空；restore=True 才能提交）
        if use_unit:
            try:
                await self._ensure_split_division_unit(
                    page_abs, qty_snap, restore=True
                )
            except Exception:
                pass
        if not await self._ensure_edit_qty(qty_snap):
            _set_fail("提交前数量字段为空/无效，已中止（防挂单丢失）")
            return False
        await asyncio.sleep(0.2)

        # 按数量上下限改写标题区间槽（固定数量单不改标题）
        try:
            from core.pricing import is_fixed_qty_order

            if not is_fixed_qty_order(data):
                await self._rewrite_edit_title(data, qty_text, qty_snap)
        except Exception:
            pass

        # 不跟「평균 시세」抬价；仅清 100배阻断（价已由 ta2_target_unit 算好）
        await self._clear_market_price_block_if_needed(sel=sel)
        # 市价校验也可能动数量
        if not await self._ensure_edit_qty(qty_snap):
            _set_fail("市价校验后数量无效，已中止（防挂单丢失）")
            return False

        await self._dismiss_blocking_popups()
        # 提交前跳过프리미엄弹层（mileage>100 时站点会拦截并开 #dvPremium）
        # 并给 editor.sendImages 加超时，避免永久卡在蒙层
        await self._skip_premium_upsell()
        # 提交：#ok_btn「재등록」
        try:
            for attempt in range(2):
                if attempt:
                    await self._restore_edit_qty(qty_snap)
                    await self._skip_premium_upsell()
                    await asyncio.sleep(0.25)
                if not await self._ensure_edit_qty(qty_snap):
                    _set_fail("提交前数量无效，已中止（防挂单丢失）")
                    return False
                btn = self.page.locator("#ok_btn, button.sell_reg")
                if await btn.count() == 0:
                    btn = self.page.locator("button[type=submit]").filter(
                        has_text=re.compile(r"^재등록$")
                    )
                if await btn.count() == 0:
                    _set_fail("编辑页无提交按钮(#ok_btn/재등록)")
                    return False
                # 点提交后站点走 AJAX→premium→editor.sendImages→form.submit，
                # 不一定立刻 navigation；用短超时 + 主动处理弹层/蒙层
                try:
                    async with self.page.expect_navigation(
                        timeout=8000, wait_until="domcontentloaded"
                    ):
                        await btn.first.click()
                except Exception:
                    try:
                        await btn.first.click()
                    except Exception:
                        pass

                forced = False
                for tick in range(24):  # ~12s
                    await asyncio.sleep(0.5)
                    url = self.page.url or ""
                    if "sell_re_reg" not in url:
                        break
                    # 处理增值层 / receipt / 残留 mask
                    if await self._dismiss_blocking_popups():
                        continue
                    # 仍停在编辑页且蒙层已清：约 3s 后再强制提交一次
                    if tick >= 6 and not forced:
                        await self._skip_premium_upsell()
                        if await self._force_submit_edit_form(qty_snap):
                            forced = True
                            await asyncio.sleep(1.0)
                            continue

                url = self.page.url or ""
                if "sell_re_reg" not in url:
                    if await self._verify_order_still_exists(order_id):
                        return True
                    _set_fail("提交后挂单已不存在（疑似数量被清空导致재등록失败）")
                    return False

                # 最后再清一次蒙层并强制提交（数量无效则跳过）
                await self._dismiss_blocking_popups()
                await self._skip_premium_upsell()
                if await self._force_submit_edit_form(qty_snap):
                    await asyncio.sleep(2.0)
                    url = self.page.url or ""
                    if "sell_re_reg" not in url:
                        if await self._verify_order_still_exists(order_id):
                            return True
                        _set_fail("强制提交后挂单已不存在（疑似数量被清空）")
                        return False

                warn = ""
                try:
                    warn = await self.page.evaluate(
                        """() => {
                          const ids = [
                            '#warn_quantity_txt',
                            '#warn_price_txt',
                            '.warning_txt',
                          ];
                          for (const s of ids) {
                            const w = document.querySelector(s);
                            const t = (w && (w.innerText || '').trim()) || '';
                            if (t) return t;
                          }
                          // 蒙层仍在也记下来，方便日志
                          if (document.body.classList.contains('mask_on'))
                            return 'mask_on_stuck';
                          return '';
                        }"""
                    )
                except Exception:
                    pass
                # 站点校验清空了最小数量 → 恢复后再试一次
                qty_cleared = "분할단위" in (warn or "") or "최소" in (warn or "")
                if attempt == 0 and (qty_cleared or warn == "mask_on_stuck"):
                    await self._dismiss_blocking_popups()
                    continue
                detail = warn or "still_on_edit"
                if isinstance(order, dict) and isinstance(order.get("raw"), dict):
                    order["raw"]["submit_warn"] = detail
                elif hasattr(order, "raw") and isinstance(order.raw, dict):
                    order.raw["submit_warn"] = detail
                _set_fail(f"提交后仍停在编辑页: {detail}")
                return False
            _set_fail("提交重试耗尽仍失败")
            return False
        except Exception as exc:
            _set_fail(f"提交异常: {exc}")
            return False

