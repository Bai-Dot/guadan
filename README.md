# 挂单助手（Itembay + Itemmania + DD373）

桌面端自动挂单：**塔2** 按 DD373 反算改价（≥10亿与韩网第3低价比韩币单价选源）；**其它游戏** 按韩站行情与 DD373 比价改价；**[DD373](https://www.dd373.com/) 仅行情监控**（ApiGetShopList，不改价）。

## 结构

```
guadan/
  desktop/   Electron + React UI
  engine/    Python Playwright 引擎 (ws://127.0.0.1:8765)
  shared/    协议说明
```

## 环境

- Windows
- Python 3.11+（已测 3.14）
- Node.js 18+

```bash
# 引擎依赖
cd engine
python -m pip install -r requirements.txt
python -m playwright install chromium

# 桌面端
cd ../desktop
npm install
```

## 启动

**方式一（推荐）**：先起引擎，再起 UI

```bash
# 终端 1
cd engine
python main.py

# 终端 2
cd desktop
npm run dev
```

也可双击根目录 `start-engine.bat` / `start-ui.bat`。

**离线 Mock 联调**（不打开真实站点）：

```bash
set GUADAN_MOCK=1
cd engine
python main.py
```

**方式二**：仅 `npm run dev`（Electron 会尝试自动拉起 `python main.py`）

## 账号配置

本地文件（已 gitignore，勿提交）：`engine/data/credentials.json`

```json
{
  "itembay": { "username": "...", "password": "..." },
  "itemmania": { "username": "...", "password": "..." }
}
```

点击 UI「登录」会自动填写账号；遇验证码需在弹出浏览器中手动完成。

## 检测节奏

监控每轮结束后，在 **60–300 秒（1–5 分钟）** 内随机等待再检测，避免固定频率。

## 使用流程

1. 确认 `engine/data/credentials.json` 账号正确
2. 点击 **Itembay / Mania → 登录**（自动填账号；验证码需手动）
3. 选择游戏快捷按钮或粘贴监控 URL
4. 填写「我的名字」、过滤卖家、单价上下限
5. 保持 **Dry-run** 先点「开始监控」，看日志中的目标价是否合理
6. 确认无误后开启 **实盘改价**（挂单循环以实盘开关为准）

## 塔2改价口径

- **DD373**：同服 ≥5000万，按单价升序累加；累计优先 **>上限**，池深不够则按步长下调至 **下限 3亿**（上限可选 5/8/10/15/18亿）
- **反算**：`/汇率/0.912` × 千万口径 → 韩价
- **比价选源**：上限 **5/8亿** 不比价；**≥10亿** 韩币单价直接比：**DD373反算 > 韩网第3 → 用 DD373；否则用韩网第3**
- **Itembay / Itemmania**：目标价默认由 DD373 反算（≥10亿时与韩网第3比价选源）
- **挂单监控**：**一单一单**（隐藏单先单独显示，再算价改价；改完重新隐藏；浏览器后台最小化不抢前台）

## DD373 行情监控

在「市场行情」页选择 **DD373** 快捷按钮：

| 游戏 | 页面 |
|------|------|
| 塔2 | [永恒之塔2 基纳](https://www.dd373.com/s-r0f5te.html) |
| 天堂经典 | [天堂:经典版](https://www.dd373.com/s-q0kacj.html) |
| sol | [SOL:enchant 钻石](https://www.dd373.com/s-a9bc2a-c-rf5hgr.html) |

- 走官方 **ApiGetShopList**（比例排序），仅韩服区服
- Itembay / Itemmania 刷新时自动与同游戏 DD373 **按区服对齐比价**（如 `지켈`↔`지켈`；跳过世界交易所）

## 安全说明

- Cookie 保存在 `engine/data/profiles/`
- 实盘默认关闭（`live_trade_enabled=0`）
- 不包含验证码自动破解；登录失效时需人工重新登录
- 站点 DOM 变更可能导致选择器失效，需调整 `engine/adapters/`

## 协议

见 [shared/protocol.md](shared/protocol.md)
