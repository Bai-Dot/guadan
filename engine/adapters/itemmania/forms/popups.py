"""Itemmania forms: popup dismissal mixin."""

from __future__ import annotations

import asyncio
import re
from typing import Any

class PopupsMixin:
    async def _dismiss_blocking_popups(self) -> bool:
        """关掉挡操作的层：프리미엄 등록안내 / receipt / 残留 mask."""
        if not self.page:
            return False
        try:
            # 站点固定结构：#dvPremium + #premium_btn（listener 在 button 上，点外层 div 无效）
            opened = await self.page.evaluate(
                """() => {
                  const vis = (el) => {
                    if (!el) return false;
                    const st = window.getComputedStyle(el);
                    if (st.display === 'none' || st.visibility === 'hidden') return false;
                    const r = el.getBoundingClientRect();
                    return r.width > 20 && r.height > 20;
                  };
                  return {
                    premium: vis(document.getElementById('dvPremium')),
                    receipt: vis(document.getElementById('receipt_layer')),
                    mask: document.body.classList.contains('mask_on')
                      || vis(document.getElementById('g_SLEEP'))
                      || vis(document.getElementById('g_OVERLAY')),
                  };
                }"""
            )
            if opened and opened.get("premium"):
                clicked = False
                loc = self.page.locator("#premium_btn")
                try:
                    if await loc.count() > 0:
                        await loc.first.click(timeout=3000, force=True)
                        clicked = True
                except Exception:
                    clicked = False
                if not clicked:
                    clicked = bool(
                        await self.page.evaluate(
                            """() => {
                              try {
                                if (typeof premiumSet === 'function') {
                                  premiumSet();
                                  return true;
                                }
                              } catch (e) {}
                              const el = document.getElementById('premium_btn');
                              if (!el) return false;
                              el.click();
                              return true;
                            }"""
                        )
                    )
                if clicked:
                    await asyncio.sleep(0.8)
                return bool(clicked)

            if opened and opened.get("receipt"):
                clicked = bool(
                    await self.page.evaluate(
                        """() => {
                          const btn = document.getElementById('receipt_ok_btn')
                            || Array.from(document.querySelectorAll('button, a')).find((el) => {
                              const t = (el.innerText || '').replace(/\\s+/g, '').trim();
                              return t === '물품등록하기' || t === '확인' || t === '등록하기';
                            });
                          if (!btn) return false;
                          btn.click();
                          return true;
                        }"""
                    )
                )
                if clicked:
                    await asyncio.sleep(0.8)
                return clicked

            # 蒙层残留但弹层已关：清 mask，避免永久卡住
            if opened and opened.get("mask"):
                await self.page.evaluate(
                    """() => {
                      try {
                        const dv = document.getElementById('dvPremium');
                        if (dv && typeof LayerControl !== 'undefined' && LayerControl.close) {
                          LayerControl.close({ layer: dv, mask: true });
                        }
                      } catch (e) {}
                      document.body.classList.remove('mask_on');
                      for (const id of ['g_SLEEP', 'g_OVERLAY']) {
                        const el = document.getElementById(id);
                        if (!el) continue;
                        el.classList.add('g_hidden');
                        el.style.display = 'none';
                      }
                    }"""
                )
                await asyncio.sleep(0.3)
                return True

            # 兜底：其它确认层（仍优先 button/a/input，勿点仅含文案的包装 div）
            marked = await self.page.evaluate(
                """() => {
                  const visible = (el) => {
                    if (!el) return false;
                    const st = window.getComputedStyle(el);
                    if (st.display === 'none' || st.visibility === 'hidden'
                        || Number(st.opacity || '1') === 0) return false;
                    const r = el.getBoundingClientRect();
                    return r.width > 8 && r.height > 8;
                  };
                  const okText = (el) => {
                    const own = (el.childNodes && Array.from(el.childNodes)
                      .filter(n => n.nodeType === 3)
                      .map(n => n.textContent || '').join('')) || '';
                    const t = (own || el.value || el.getAttribute?.('title') || el.innerText || '')
                      .replace(/\\s+/g, '').trim();
                    return t === '확인' || t === '확인하기' || t === '닫기';
                  };
                  const rank = (el) => {
                    const tag = (el.tagName || '').toUpperCase();
                    if (tag === 'BUTTON' || tag === 'INPUT') return 0;
                    if (tag === 'A') return 1;
                    return 5;
                  };
                  const cands = Array.from(document.querySelectorAll(
                    'button, a, input[type=button], input[type=submit]'
                  )).filter((b) => okText(b) && visible(b));
                  cands.sort((a, b) => rank(a) - rank(b));
                  const target = cands[0];
                  if (!target) return false;
                  target.setAttribute('data-guadan-dismiss', '1');
                  return true;
                }"""
            )
            if not marked:
                return False
            loc = self.page.locator("[data-guadan-dismiss='1']")
            try:
                await loc.first.click(timeout=2500, force=True)
            except Exception:
                await self.page.evaluate(
                    """() => {
                      const el = document.querySelector('[data-guadan-dismiss=\"1\"]');
                      if (el) el.click();
                    }"""
                )
            await asyncio.sleep(0.5)
            return True
        except Exception:
            return False

    async def _skip_premium_upsell(self) -> None:
        """改价提交前：跳过增值弹层，并防止 editor.sendImages 挂死."""
        if not self.page:
            return
        try:
            await self.page.evaluate(
                """() => {
                  // 里程 >100 时站点会弹 #dvPremium；直接放行
                  window.premiumLayerOpen = function () { return true; };
                  // createLayerContentProceed 依赖 editor.sendImages().then(submit)
                  // 若上传 Promise 永不 settle，页面会一直停在 sell_re_reg + mask
                  try {
                    if (window.editor && typeof window.editor.sendImages === 'function') {
                      const orig = window.editor.sendImages.bind(window.editor);
                      window.editor.sendImages = function () {
                        try {
                          const p = Promise.resolve(orig());
                          return Promise.race([
                            p.catch(() => undefined),
                            new Promise((resolve) => setTimeout(resolve, 2500)),
                          ]);
                        } catch (e) {
                          return Promise.resolve();
                        }
                      };
                    } else if (!window.editor) {
                      window.editor = {
                        sendImages: () => Promise.resolve(),
                        root: { innerHTML: '' },
                        getText: () => '',
                      };
                    }
                  } catch (e) {}
                }"""
            )
        except Exception:
            pass

