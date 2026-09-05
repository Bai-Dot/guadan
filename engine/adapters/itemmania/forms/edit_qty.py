"""Itemmania forms: edit/qty helpers mixin."""

from __future__ import annotations

import asyncio
import re
from typing import Any

class EditQtyMixin:
    async def _fill_price_field(self, sel: str, price_plain: str) -> bool:
        """Write price into #user_division_price / #user_price without blur."""
        try:
            ok = await self.page.evaluate(
                """({ sel, v }) => {
                  const el = document.querySelector(sel);
                  if (!el) return false;
                  el.focus();
                  const setter = Object.getOwnPropertyDescriptor(
                    window.HTMLInputElement.prototype, 'value'
                  )?.set;
                  if (setter) setter.call(el, v);
                  else el.value = v;
                  for (const ev of ['input', 'keyup', 'change']) {
                    el.dispatchEvent(new Event(ev, { bubbles: true }));
                  }
                  return true;
                }""",
                {"sel": sel, "v": str(price_plain)},
            )
            if not ok:
                return False
            await asyncio.sleep(0.15)
            loc = self.page.locator(sel)
            if await loc.count() == 0:
                return False
            got = (await loc.first.input_value()).replace(",", "").strip()
            plain = str(price_plain).replace(",", "").strip()
            return got == plain or got.replace(",", "") == plain
        except Exception:
            return False

    async def _read_market_price_info(self) -> dict[str, Any]:
        """Read 평균 시세 / 100배 warn from edit page after checkMarketPrice AJAX."""
        try:
            return dict(
                await self.page.evaluate(
                    """() => {
                      const warn = (
                        document.getElementById('warn_price_txt')?.innerText || ''
                      ).replace(/\\s+/g, ' ').trim();
                      const blocked = !!(
                        typeof _marketPriceBlocked !== 'undefined' && _marketPriceBlocked
                      );
                      const info = document.getElementById('market_price_info');
                      const infoText = ((info && info.innerText) || '')
                        .replace(/\\s+/g, ' ').trim();
                      let avg = 0;
                      const pv = info && info.querySelector('.price_val');
                      if (pv) {
                        avg = parseInt(
                          String(pv.innerText || '').replace(/[^0-9]/g, ''),
                          10
                        ) || 0;
                      }
                      if (!avg) {
                        const m = infoText.match(/평균\\s*시세\\s*([\\d,]+)\\s*원/);
                        if (m) avg = parseInt(m[1].replace(/,/g, ''), 10) || 0;
                      }
                      // (전일기준 / 100만 당) → multiple=100, unit=만
                      let multiple = 0;
                      let unit = '';
                      const um = infoText.match(
                        /전일기준\\s*\\/\\s*([\\d,]+)\\s*(만|억|조)?/
                      );
                      if (um) {
                        multiple = parseInt(um[1].replace(/,/g, ''), 10) || 0;
                        unit = um[2] || '';
                      }
                      return {
                        warn,
                        blocked,
                        avg_price: avg,
                        unit_multiple: multiple,
                        unit_trade: unit,
                        hundred_x: /100\\s*배/.test(warn),
                      };
                    }"""
                )
                or {}
            )
        except Exception:
            return {}

    async def _trigger_market_price_check(self, sel: str) -> None:
        """Run site checkMarketPrice(AJAX) for current price field."""
        try:
            await self.page.evaluate(
                """(sel) => {
                  const el = document.querySelector(sel);
                  const v = el ? String(el.value || '') : '';
                  if (typeof checkMarketPrice === 'function') {
                    checkMarketPrice(v);
                    return;
                  }
                  if (typeof checkPrice === 'function' && el) {
                    try { checkPrice.call(el); } catch (e) {}
                  }
                }""",
                sel,
            )
        except Exception:
            pass

    @staticmethod
    def _division_multiple_from_abs(page_trade_abs: int) -> int:
        """页面당位绝对值 → 분할单位倍数（100=100만당，1000=1000만당）."""
        return 1000 if int(page_trade_abs or 0) >= 10_000_000 else 100

    @staticmethod
    def _stamp_snap_division(
        snap: dict[str, Any] | None, multiple: int
    ) -> None:
        """把快照里的单位/분할单位改成 만 + N만당，避免后续 restore 再清空."""
        if not isinstance(snap, dict):
            return
        m = max(1, int(multiple or 0))
        snap["unit"] = "만"
        snap["div_abs"] = m * 10_000
        snap["div_unit"] = str(m)
        snap["div_tmp"] = str(m)

    async def _align_division_unit_to_market(
        self, multiple: int, unit_trade: str = "만"
    ) -> bool:
        """분할「N개당」：写入 multiple+unit（默认与千万/百万行情口径一致）.

        数量单位若被设成 억，perUnit=round(wantAbs/1억) 可能为 0，会漏填分割单位。
        这里先切回 만（qtyStream 会按 dataset 绝对值重渲 min/max），再写入 multiple。
        """
        if multiple <= 0:
            return False
        unit_trade = (unit_trade or "만").strip() or "만"
        try:
            ok = await self.page.evaluate(
                """({ multiple, unitTrade }) => {
                  const unitMap = { '만': 10000, '억': 100000000, '조': 1000000000000 };
                  const wantAbs = multiple * (unitMap[unitTrade] || 10000);
                  const factor = unitMap[unitTrade] || 10000;
                  const perUnit = Math.max(1, Math.round(wantAbs / factor));
                  for (const id of [
                    'gamemoney_unit', 'gamemoney_unit1', 'gamemoney_unit2'
                  ]) {
                    const el = document.getElementById(id);
                    if (el) el.value = unitTrade;
                  }
                  try {
                    if (typeof setUnit === 'function') setUnit(unitTrade, 'division');
                  } catch (e) {}
                  if (typeof qtyStreamSetValue === 'function') {
                    try { qtyStreamSetValue(String(perUnit), 'div_unit'); } catch (e) {}
                  }
                  const hid = document.getElementById('user_division_unit');
                  const tmp = document.getElementById('user_division_unit_tmp');
                  if (hid) {
                    hid.value = String(perUnit);
                    if (hid.dataset) hid.dataset.value = String(wantAbs);
                  }
                  if (tmp) {
                    // 页面常显示「1000만」；dataset 必须保留绝对值
                    tmp.value = String(perUnit) + (unitTrade === '1' ? '' : unitTrade);
                    if (tmp.dataset) tmp.dataset.value = String(wantAbs);
                  }
                  const dig = (v) =>
                    parseInt(String(v || '').replace(/[^0-9]/g, ''), 10) || 0;
                  const gotAbs = Number(tmp && tmp.dataset && tmp.dataset.value)
                    || (dig(hid && hid.value) * factor)
                    || (dig(tmp && tmp.value) * factor);
                  const gotPer = dig(hid && hid.value) || dig(tmp && tmp.value);
                  return gotAbs === wantAbs
                    || gotAbs === perUnit * factor
                    || gotPer === perUnit;
                }""",
                {"multiple": int(multiple), "unitTrade": unit_trade},
            )
            await asyncio.sleep(0.35)
            # setUnit / qtyStream 可能异步冲掉，再读一次；显示 1000 即视为成功
            check = await self.page.evaluate(
                """({ multiple, unitTrade }) => {
                  const unitMap = { '만': 10000, '억': 100000000, '조': 1000000000000 };
                  const wantAbs = multiple * (unitMap[unitTrade] || 10000);
                  const factor = unitMap[unitTrade] || 10000;
                  const perUnit = Math.max(1, Math.round(wantAbs / factor));
                  const dig = (v) =>
                    parseInt(String(v || '').replace(/[^0-9]/g, ''), 10) || 0;
                  const hid = document.getElementById('user_division_unit');
                  const tmp = document.getElementById('user_division_unit_tmp');
                  // 若被冲掉则强写一次
                  if ((dig(hid && hid.value) || dig(tmp && tmp.value)) !== perUnit) {
                    if (typeof qtyStreamSetValue === 'function') {
                      try { qtyStreamSetValue(String(perUnit), 'div_unit'); } catch (e) {}
                    }
                    if (hid) {
                      hid.value = String(perUnit);
                      if (hid.dataset) hid.dataset.value = String(wantAbs);
                    }
                    if (tmp) {
                      tmp.value = String(perUnit) + (unitTrade === '1' ? '' : unitTrade);
                      if (tmp.dataset) tmp.dataset.value = String(wantAbs);
                    }
                  }
                  const gotAbs = Number(tmp && tmp.dataset && tmp.dataset.value)
                    || (dig(hid && hid.value) * factor)
                    || (dig(tmp && tmp.value) * factor);
                  const gotPer = dig(hid && hid.value) || dig(tmp && tmp.value);
                  return gotAbs === wantAbs
                    || gotAbs === perUnit * factor
                    || gotPer === perUnit;
                }""",
                {"multiple": int(multiple), "unitTrade": unit_trade},
            )
            return bool(ok) or bool(check)
        except Exception:
            return False

    async def _ensure_split_division_unit(
        self,
        page_trade_abs: int,
        qty_snap: dict[str, Any] | None = None,
        *,
        restore: bool = True,
    ) -> bool:
        """单价单：按당位写回「N개당」，并同步快照（可选按快照恢复 min/max）."""
        multiple = self._division_multiple_from_abs(page_trade_abs)
        ok = await self._align_division_unit_to_market(multiple, "만")
        self._stamp_snap_division(qty_snap, multiple)
        if restore:
            await self._restore_edit_qty(qty_snap)
        return ok

    async def _uncheck_bulk_discount(self) -> None:
        """关掉空的 복수구매 할인，避免校验卡住."""
        try:
            await self.page.evaluate(
                """() => {
                  const box = document.querySelector(
                    '#discount_use, input[name="discount_use"]'
                  );
                  if (box && box.checked) {
                    box.checked = false;
                    box.dispatchEvent(new Event('change', { bubbles: true }));
                    try { if (typeof discountUse === 'function') discountUse(); } catch (e) {}
                  }
                  const root = document.getElementById('reven_discount');
                  if (root) {
                    root.querySelectorAll('input').forEach((el) => {
                      el.value = '';
                      el.disabled = true;
                    });
                  }
                  const w = document.getElementById('warn_discount_txt');
                  if (w) w.innerText = '';
                }"""
            )
        except Exception:
            pass

    async def _clear_market_price_block_if_needed(self, *, sel: str) -> None:
        """触发站点市价校验后，仅清除 100배 阻断；不按「평균 시세」改写价格.

        写入价由 ta2_target_unit 决定（Mania=DD373 反算），此处不覆盖。
        """
        await self._trigger_market_price_check(sel)
        try:
            await self.page.wait_for_function(
                """() => {
                  const info = document.getElementById('market_price_info');
                  const infoText = (info && info.innerText) || '';
                  const warn = (
                    document.getElementById('warn_price_txt')?.innerText || ''
                  );
                  if (/평균\\s*시세/.test(infoText)) return true;
                  if (/100\\s*배/.test(warn)) return true;
                  if (typeof _marketPriceBlocked !== 'undefined' && _marketPriceBlocked)
                    return true;
                  return false;
                }""",
                timeout=5000,
            )
        except Exception:
            await asyncio.sleep(1.2)

        info = await self._read_market_price_info()
        hundred_x = bool(info.get("hundred_x") or info.get("blocked"))
        if not hundred_x:
            return
        try:
            await self.page.evaluate(
                """() => {
                  try { _marketPriceBlocked = false; } catch (e) {}
                  const w = document.getElementById('warn_price_txt');
                  if (w && /100\\s*배/.test(w.innerText || '')) {
                    w.innerText = '';
                    w.classList.remove('on');
                  }
                }"""
            )
        except Exception:
            pass

    async def _edit_qty_ok(self) -> bool:
        """编辑页数量是否可提交（空数量强制提交会导致挂单丢失）."""
        if not self.page:
            return False
        try:
            return bool(
                await self.page.evaluate(
                    """() => {
                      const unitMap = {
                        '1': 1, '만': 10000, '억': 100000000, '조': 1000000000000
                      };
                      const absOf = (tmpId, hidId, unitLabel) => {
                        const tmp = document.getElementById(tmpId);
                        const hid = document.getElementById(hidId);
                        const ds = tmp
                          ? parseInt(
                              String(tmp.dataset?.value || '').replace(/[^0-9]/g, ''),
                              10
                            )
                          : 0;
                        if (ds > 0) return ds;
                        const raw = String((tmp && tmp.value) || (hid && hid.value) || '');
                        const compact = raw.replace(/,/g, '').replace(/\\s+/g, '');
                        let m = compact.match(/([\\d.]+)조/);
                        if (m) return Math.round(parseFloat(m[1]) * 1000000000000);
                        m = compact.match(/([\\d.]+)억/);
                        if (m) return Math.round(parseFloat(m[1]) * 100000000);
                        m = compact.match(/([\\d.]+)만/);
                        if (m) return Math.round(parseFloat(m[1]) * 10000);
                        const n = parseInt(compact.replace(/[^0-9]/g, ''), 10) || 0;
                        const f = unitMap[unitLabel] || 1;
                        return n > 0 ? n * f : 0;
                      };
                      const unitLabel =
                        document.getElementById('gamemoney_unit1')?.value ||
                        document.getElementById('gamemoney_unit')?.value ||
                        '억';
                      const isDiv = !!document.getElementById('user_division_price')
                        || !!document.getElementById('user_quantity_min');
                      if (isDiv) {
                        const min = absOf(
                          'user_quantity_min_tmp', 'user_quantity_min', unitLabel
                        );
                        const max = absOf(
                          'user_quantity_max_tmp', 'user_quantity_max', unitLabel
                        );
                        const unit = absOf(
                          'user_division_unit_tmp', 'user_division_unit', unitLabel
                        );
                        return min > 0 && max > 0 && unit > 0
                          && unit <= min && min <= max;
                      }
                      const q = absOf(
                        'user_quantity_tmp', 'user_quantity', unitLabel
                      );
                      return q > 0;
                    }"""
                )
            )
        except Exception:
            return False

    async def _ensure_edit_qty(
        self, snap: dict[str, Any] | None, *, tries: int = 2
    ) -> bool:
        """提交前确保数量完整；必要时按快照恢复."""
        for _ in range(max(1, tries)):
            if await self._edit_qty_ok():
                return True
            await self._restore_edit_qty(snap)
            await asyncio.sleep(0.25)
        if await self._edit_qty_ok():
            return True
        # 快照恢复仍失败（常见于 1억~10억：切 만 后站点清空）→ 按绝对值强制回填
        if await self._force_fill_qty_from_snap(snap):
            await asyncio.sleep(0.2)
            if await self._edit_qty_ok():
                return True
        return await self._edit_qty_ok()

    async def _force_fill_qty_from_snap(
        self, snap: dict[str, Any] | None
    ) -> bool:
        """用快照绝对值经 ``_fill_split_quantity`` 强写 min/max（防大区间被清空）."""
        if not isinstance(snap, dict):
            return False
        try:
            min_abs = int(snap.get("min_abs") or 0)
            max_abs = int(snap.get("max_abs") or 0)
        except (TypeError, ValueError):
            return False
        if min_abs <= 0 or max_abs <= 0:
            return False
        if max_abs < min_abs:
            max_abs = min_abs

        def _tok(abs_v: int) -> str:
            if abs_v % 100_000_000 == 0:
                return f"{abs_v // 100_000_000}억"
            if abs_v % 10_000 == 0:
                return f"{abs_v // 10_000}만"
            return str(abs_v)

        try:
            ok = await self._fill_split_quantity(_tok(min_abs), _tok(max_abs))
            if ok and isinstance(snap, dict):
                # 保留原 분할단위（100/1000만당），避免填数量时冲掉
                div_abs = int(snap.get("div_abs") or 0)
                if div_abs >= 10_000_000:
                    await self._ensure_split_division_unit(
                        10_000_000, snap, restore=True
                    )
                elif div_abs >= 1_000_000:
                    await self._ensure_split_division_unit(
                        1_000_000, snap, restore=True
                    )
            return bool(ok)
        except Exception:
            return False

    async def _verify_order_still_exists(self, order_id: str) -> bool:
        """改价离开编辑页后，确认挂单未被站点删掉."""
        oid = str(order_id or "").strip()
        if not oid or not self.page:
            return False
        view_url = (
            f"https://www.itemmania.com/myroom/sell/sell_regist_view.html?id={oid}"
        )
        try:
            await self.page.goto(
                view_url, wait_until="domcontentloaded", timeout=30000
            )
            await asyncio.sleep(0.6)
            ok = await self.page.evaluate(
                """(oid) => {
                  const url = location.href || '';
                  const body = (document.body && document.body.innerText) || '';
                  if (/등록된\\s*물품이\\s*없습니다|물품이\\s*없습니다|삭제된\\s*물품|존재하지\\s*않는/.test(body))
                    return false;
                  if (/sell_regist_view/.test(url) && url.includes(oid)) {
                    if (/수정하기|재등록|판매\\s*등록/.test(body)) return true;
                    // 详情页有交易号也算还在
                    if (body.includes(oid)) return true;
                  }
                  // 被重定向到列表且为空 → 已丢
                  if (/sell_regist\\.html/.test(url)
                      && /등록된\\s*물품이\\s*없습니다/.test(body))
                    return false;
                  return /수정하기|숨김|판매등록/.test(body);
                }""",
                oid,
            )
            return bool(ok)
        except Exception:
            return False

    async def _force_submit_edit_form(
        self, qty_snap: dict[str, Any] | None = None
    ) -> bool:
        """若站点卡在校验/弹层后未真正 submit，直接提交 frmSell.

        数量被清空时绝不强制提交（재등록 会先失效原单，空数量提交易导致挂单消失）.
        """
        if not self.page:
            return False
        if not await self._ensure_edit_qty(qty_snap):
            return False
        try:
            return bool(
                await self.page.evaluate(
                    """() => {
                      try {
                        if (typeof createLayerContentProceed === 'function') {
                          createLayerContentProceed();
                          return true;
                        }
                      } catch (e) {}
                      try {
                        const frm = document.forms.frmSell
                          || document.querySelector('form[name=\"frmSell\"]');
                        if (!frm) return false;
                        frm.onsubmit = null;
                        frm.action = 'sell_re_reg_ok.php';
                        frm.submit();
                        return true;
                      } catch (e2) {
                        return false;
                      }
                    }"""
                )
            )
        except Exception:
            return False

    async def _wait_edit_qty_ready(self, timeout_ms: int = 8000) -> None:
        """Wait until 분할 min/max (or 일반 qty) is populated on sell_re_reg."""
        try:
            await self.page.wait_for_function(
                """() => {
                  const dig = (el) => {
                    if (!el) return 0;
                    return parseInt(String(el.value || '').replace(/[^0-9]/g, ''), 10) || 0;
                  };
                  const typeEl = document.querySelector(
                    '[name="user_goods_type"]:checked, [name="user_goods_type"].on, .select_sell.on'
                  );
                  const type =
                    (typeEl && (typeEl.value || typeEl.dataset?.type || '')) ||
                    (document.querySelector('.select_sell.on')?.dataset?.type || '');
                  const isDiv =
                    type === 'division' ||
                    /분할/.test(typeEl?.innerText || '') ||
                    !!document.getElementById('user_division_price');
                  if (isDiv) {
                    const min = dig(document.getElementById('user_quantity_min'))
                      || dig(document.getElementById('user_quantity_min_tmp'));
                    const max = dig(document.getElementById('user_quantity_max'))
                      || dig(document.getElementById('user_quantity_max_tmp'));
                    const unit = dig(document.getElementById('user_division_unit'))
                      || dig(document.getElementById('user_division_unit_tmp'));
                    return min > 0 && max > 0 && unit > 0;
                  }
                  const q = dig(document.getElementById('user_quantity'))
                    || dig(document.getElementById('user_quantity_tmp'));
                  return q > 0;
                }""",
                timeout=timeout_ms,
            )
        except Exception:
            await asyncio.sleep(1.2)

    async def _read_user_title(self) -> str:
        """读取编辑页 #user_title."""
        try:
            return str(
                await self.page.evaluate(
                    """() => {
                      const el = document.getElementById('user_title')
                        || document.querySelector('[name="user_title"]');
                      return el ? (el.value || '') : '';
                    }"""
                )
                or ""
            ).strip()
        except Exception:
            return ""

    async def _prepare_edit_qty(
        self,
        data: dict[str, Any],
        qty_snap: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        """解析标题区间 + 页面数量，不一致则写成标题 ``1억~5억``.

        Returns (qty_text, qty_snap).
        """
        from core.pricing import (
            extract_title_qty_interval,
            is_fixed_qty_order,
            qty_has_range,
            resolve_qty_from_title,
        )

        order_title = str(data.get("title") or "")
        raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
        card_text = str(raw.get("card_text") or "")
        is_fixed = is_fixed_qty_order(data)

        title_iv = extract_title_qty_interval(order_title)
        page_title_iv = extract_title_qty_interval(await self._read_user_title())
        if page_title_iv and not is_fixed:
            title_iv = page_title_iv

        qty_text = resolve_qty_from_title(
            str(data.get("quantity") or "").strip(),
            order_title,
            card_text=card_text,
            use_title_range=not is_fixed,
        )
        # 前端手动数量优先（已同步到 data.quantity / title）
        qty_ov = str((raw or {}).get("qty_override") or "").strip()
        if qty_ov:
            qty_text = qty_ov
            if qty_has_range(qty_ov):
                title_iv = qty_ov
        page_info = await self._read_edit_page_qty()
        page_incomplete = bool(page_info.get("incomplete"))
        page_qty = str(page_info.get("qty_text") or "").strip()

        # 无标题区间时才采用页面数量
        if not (title_iv and qty_has_range(title_iv)):
            if page_qty and qty_has_range(page_qty) and not page_incomplete:
                qty_text = page_qty
            elif page_qty and (not qty_text or not re.search(r"[만억조]", qty_text)):
                qty_text = page_qty

        qty_text, qty_snap = await self._align_edit_qty_to_title(
            "" if is_fixed else title_iv,
            qty_text,
            qty_snap,
            page_incomplete=page_incomplete,
            page_qty=page_qty,
        )
        if not is_fixed and title_iv and qty_has_range(title_iv):
            qty_text = title_iv
        return qty_text, qty_snap

    async def _read_edit_page_qty(self) -> dict[str, Any]:
        """读取编辑页分割数量 min/max，返回 amounts / incomplete / qty_text."""
        try:
            page_qty = await self.page.evaluate(
                """() => {
                  const strip = (v) => String(v || '').replace(/\\s+/g, '');
                  const hasU = (v) => /[만억조]/.test(v || '');
                  const uEl = document.getElementById('gamemoney_unit1')
                    || document.getElementById('gamemoney_unit');
                  let unit = (uEl && uEl.value) ? String(uEl.value) : '';
                  const minT = document.getElementById('user_quantity_min_tmp')
                    || document.getElementById('user_quantity_min');
                  const maxT = document.getElementById('user_quantity_max_tmp')
                    || document.getElementById('user_quantity_max');
                  let minV = strip(minT && minT.value);
                  let maxV = strip(maxT && maxT.value);
                  const norm = (v, u) => {
                    if (!v) return '';
                    if (hasU(v)) return v;
                    return u ? (v + u) : v;
                  };
                  if (!unit) {
                    const m = (minV + maxV).match(/[만억조]/);
                    if (m) unit = m[0];
                  }
                  minV = norm(minV, unit);
                  maxV = norm(maxV, unit);
                  const amounts = [];
                  if (minV) amounts.push(minV);
                  if (maxV) amounts.push(maxV);
                  if (!amounts.length) {
                    const labels = Array.from(
                      document.querySelectorAll('label, p, div, span, th, td')
                    );
                    for (const el of labels) {
                      const t = (el.innerText || '').replace(/\\s+/g, ' ').trim();
                      if (!/판매\\s*수량|수량을\\s*입력/.test(t)) continue;
                      const box = el.closest('div,li,section,tr,dl') || el.parentElement;
                      for (const inp of Array.from(box?.querySelectorAll(
                        'input[type="text"], input[type="number"], input:not([type])'
                      ) || [])) {
                        const v = strip(inp.value);
                        if (v) amounts.push(norm(v, unit));
                      }
                      const um = (box?.innerText || '').match(/\\b(만|억|조)\\b/);
                      if (um) unit = um[1];
                      break;
                    }
                  }
                  return { amounts, minV, maxV, unit };
                }"""
            )
        except Exception:
            return {"qty_text": "", "incomplete": True, "amounts": []}

        from core.pricing import parse_kr_qty_abs

        amounts = [
            re.sub(r"\s+", "", str(x))
            for x in list((page_qty or {}).get("amounts") or [])
            if str(x).strip()
        ]
        min_v = str((page_qty or {}).get("minV") or "").strip()
        max_v = str((page_qty or {}).get("maxV") or "").strip()
        min_abs = parse_kr_qty_abs(min_v)
        max_abs = parse_kr_qty_abs(max_v)
        incomplete = (
            (bool(min_v) and not max_v)
            or (bool(min_v) and bool(max_v) and min_v == max_v)
            or len(amounts) < 2
            or (min_abs > 0 and max_abs > 0 and min_abs > max_abs)
        )
        if len(amounts) >= 2:
            qty_text = f"{amounts[0]}~{amounts[1]}"
        elif amounts:
            qty_text = amounts[0]
        else:
            qty_text = ""
        return {"qty_text": qty_text, "incomplete": incomplete, "amounts": amounts}

    async def _align_edit_qty_to_title(
        self,
        title_iv: str,
        qty_text: str,
        qty_snap: dict[str, Any],
        *,
        page_incomplete: bool = False,
        page_qty: str = "",
    ) -> tuple[str, dict[str, Any]]:
        """页面数量与标题区间不一致时，强制写成标题 ``1억~5억``."""
        from core.pricing import (
            qty_has_range,
            qty_needs_sync_to_title,
            split_quantity_range,
        )

        target = (title_iv or "").strip()
        if not target or not qty_has_range(target):
            return qty_text, qty_snap
        if not qty_needs_sync_to_title(
            page_qty or qty_text,
            target,
            incomplete=page_incomplete,
        ):
            return target, qty_snap
        arrow_lo, arrow_hi = split_quantity_range(target)
        try:
            ok = await self._fill_split_quantity(arrow_lo, arrow_hi)
            if ok:
                return target, await self._snapshot_edit_qty()
            return target, qty_snap
        except Exception:
            return target, qty_snap

    async def _rewrite_edit_title(
        self,
        data: dict[str, Any],
        qty_text: str,
        qty_snap: dict[str, Any] | None,
    ) -> None:
        """按数量上下限改写标题区间槽."""
        from core.pricing import (
            extract_title_qty_interval,
            fill_title_qty_interval,
            split_quantity_range,
            title_qty_interval_empty,
            title_qty_interval_incomplete,
        )

        qty_lo, qty_hi = split_quantity_range(qty_text)
        if (not qty_lo or not qty_hi) and qty_snap:
            ul = str(qty_snap.get("unit") or "억").strip() or "억"
            factor = {"만": 10_000, "억": 100_000_000, "조": 1_000_000_000_000}.get(
                ul, 100_000_000
            )
            min_abs = int(qty_snap.get("min_abs") or 0)
            max_abs = int(qty_snap.get("max_abs") or 0)
            if min_abs > 0 and max_abs > 0 and factor > 0:
                qty_lo = f"{max(1, min_abs // factor)}{ul}"
                qty_hi = f"{max(1, max_abs // factor)}{ul}"
        if not qty_lo:
            return
        if not qty_hi:
            qty_hi = qty_lo

        cur_title = await self._read_user_title()
        if not extract_title_qty_interval(cur_title) or title_qty_interval_incomplete(
            cur_title
        ):
            order_title = str(data.get("title") or "").strip()
            if order_title and (
                title_qty_interval_empty(order_title)
                or title_qty_interval_incomplete(order_title)
                or extract_title_qty_interval(order_title)
            ):
                cur_title = order_title
        new_title = fill_title_qty_interval(cur_title, qty_lo, qty_hi)
        if not new_title or new_title == cur_title:
            return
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
            new_title,
        )
        await asyncio.sleep(0.1)

    async def _snapshot_edit_qty(self) -> dict[str, Any]:
        """Snapshot quantity fields so we can restore after price-only edit.

        Stores absolute amounts (dataset.value) + unit, so restore won't turn
        1억~5억 into 1조~5조 when the page unit label changes.
        """
        try:
            snap = await self.page.evaluate(
                """() => {
                  const val = (id) => {
                    const el = document.getElementById(id);
                    return el ? String(el.value || '') : '';
                  };
                  const absOf = (tmpId, hidId, unitLabel) => {
                    const unitMap = { '1': 1, '만': 10000, '억': 100000000, '조': 1000000000000 };
                    const tmp = document.getElementById(tmpId);
                    const hid = document.getElementById(hidId);
                    const ds = tmp
                      ? parseInt(String(tmp.dataset?.value || '').replace(/[^0-9]/g, ''), 10)
                      : 0;
                    if (ds > 0) return ds;
                    const digits = hid
                      ? parseInt(String(hid.value || '').replace(/[^0-9]/g, ''), 10)
                      : 0;
                    const factor = unitMap[unitLabel] || 1;
                    return digits > 0 ? digits * factor : 0;
                  };
                  const unit =
                    document.getElementById('gamemoney_unit1')?.value ||
                    document.getElementById('gamemoney_unit')?.value ||
                    '';
                  return {
                    min: val('user_quantity_min'),
                    max: val('user_quantity_max'),
                    div_unit: val('user_division_unit'),
                    qty: val('user_quantity'),
                    min_tmp: val('user_quantity_min_tmp'),
                    max_tmp: val('user_quantity_max_tmp'),
                    div_tmp: val('user_division_unit_tmp'),
                    qty_tmp: val('user_quantity_tmp'),
                    min_abs: absOf('user_quantity_min_tmp', 'user_quantity_min', unit),
                    max_abs: absOf('user_quantity_max_tmp', 'user_quantity_max', unit),
                    div_abs: absOf('user_division_unit_tmp', 'user_division_unit', unit),
                    qty_abs: absOf('user_quantity_tmp', 'user_quantity', unit),
                    unit,
                  };
                }"""
            )
            return snap if isinstance(snap, dict) else {}
        except Exception:
            return {}

    async def _restore_edit_qty(self, snap: dict[str, Any] | None) -> None:
        """Restore min/max/분할단위 if site validation wiped them.

        Prefer absolute snapshot values + original unit, so digit-stream restore
        cannot reinterpret 1/5 under 조 as 1조~5조.
        若快照含 100/1000만당 而 unit=억，会先切回 만（억 下 perUnit=0 会清空개당）。
        """
        if not snap:
            return
        try:
            await self.page.evaluate(
                """(snap) => {
                  if (!snap) return false;
                  const unitMap = {
                    '1': 1, '만': 10000, '억': 100000000, '조': 1000000000000
                  };
                  const dig = (v) =>
                    parseInt(String(v || '').replace(/[^0-9]/g, ''), 10) || 0;
                  const isDivForm = !!document.getElementById('user_division_price')
                    || !!document.getElementById('user_quantity_min');

                  const applyUnit = (u) => {
                    if (!u || !(unitMap[u] || u === '1')) return;
                    for (const id of [
                      'gamemoney_unit1', 'gamemoney_unit', 'gamemoney_unit2'
                    ]) {
                      const el = document.getElementById(id);
                      if (el) el.value = u;
                    }
                    try {
                      if (typeof setUnit === 'function') {
                        setUnit(u, isDivForm ? 'division' : 'general');
                      }
                    } catch (e) {}
                  };

                  let wantUnit = String(snap.unit || '').trim();
                  const unitFactor = unitMap[wantUnit] || unitMap['만'] || 1;
                  const snapDivAbs = dig(snap.div_abs)
                    || (dig(snap.div_unit) || dig(snap.div_tmp)) * unitFactor;
                  // 분할단위绝对值小于当前单位因子 → 只能用 만 表达（如 100만당 + 数量억）
                  if (isDivForm && snapDivAbs > 0 && snapDivAbs < (unitMap[wantUnit] || 0)) {
                    wantUnit = '만';
                  }
                  applyUnit(wantUnit);

                  let factor = unitMap[
                    document.getElementById('gamemoney_unit1')?.value
                    || document.getElementById('gamemoney_unit')?.value
                    || wantUnit
                    || '억'
                  ] || 1;

                  const setAbs = (type, absRaw, f) => {
                    const abs = dig(absRaw);
                    const useF = f || factor;
                    if (abs <= 0 || useF <= 0) return;
                    const perUnit = Math.max(1, Math.round(abs / useF));
                    // qtyStream 对大数字（如 100000만=10억）常截断/清空；
                    // 必须同时写回 dataset.value，否则提交校验读不到绝对值。
                    if (typeof qtyStreamSetValue === 'function') {
                      try { qtyStreamSetValue(String(perUnit), type); } catch (e) {}
                    }
                    const map = {
                      min: ['user_quantity_min', 'user_quantity_min_tmp'],
                      max: ['user_quantity_max', 'user_quantity_max_tmp'],
                      div_unit: ['user_division_unit', 'user_division_unit_tmp'],
                      general: ['user_quantity', 'user_quantity_tmp'],
                    };
                    const uLabel =
                      document.getElementById('gamemoney_unit1')?.value
                      || document.getElementById('gamemoney_unit')?.value
                      || wantUnit
                      || '';
                    for (const id of (map[type] || [])) {
                      const el = document.getElementById(id);
                      if (!el) continue;
                      const isTmp = /_tmp$/.test(id);
                      if (isTmp && uLabel && uLabel !== '1') {
                        el.value = String(perUnit) + uLabel;
                      } else {
                        el.value = String(perUnit);
                      }
                      if (el.dataset) el.dataset.value = String(abs);
                    }
                  };

                  const curAbs = (tmpId, hidId) => {
                    const tmp = document.getElementById(tmpId);
                    const ds = tmp ? dig(tmp.dataset?.value) : 0;
                    if (ds > 0) return ds;
                    return dig(document.getElementById(hidId)?.value) * factor;
                  };

                  const uf = unitMap[wantUnit] || factor;
                  const snapMinAbs = dig(snap.min_abs)
                    || (dig(snap.min) || dig(snap.min_tmp)) * uf;
                  const snapMaxAbs = dig(snap.max_abs)
                    || (dig(snap.max) || dig(snap.max_tmp)) * uf;
                  const snapQtyAbs = dig(snap.qty_abs)
                    || (dig(snap.qty) || dig(snap.qty_tmp)) * uf;

                  if (snapMinAbs > 0
                      && curAbs('user_quantity_min_tmp', 'user_quantity_min') !== snapMinAbs) {
                    setAbs('min', snapMinAbs);
                  }
                  if (snapMaxAbs > 0
                      && curAbs('user_quantity_max_tmp', 'user_quantity_max') !== snapMaxAbs) {
                    setAbs('max', snapMaxAbs);
                  }
                  if (snapDivAbs > 0
                      && curAbs('user_division_unit_tmp', 'user_division_unit') !== snapDivAbs) {
                    if (snapDivAbs < factor || (snapDivAbs % factor) !== 0) {
                      wantUnit = '만';
                      factor = 10000;
                      applyUnit(wantUnit);
                      if (snapMinAbs > 0) setAbs('min', snapMinAbs, factor);
                      if (snapMaxAbs > 0) setAbs('max', snapMaxAbs, factor);
                    }
                    setAbs('div_unit', snapDivAbs, factor);
                  }
                  if (snapQtyAbs > 0
                      && curAbs('user_quantity_tmp', 'user_quantity') !== snapQtyAbs) {
                    setAbs('general', snapQtyAbs);
                  }
                  const w = document.getElementById('warn_quantity_txt');
                  if (w) w.innerText = '';
                  return true;
                }""",
                snap,
            )
        except Exception:
            pass

