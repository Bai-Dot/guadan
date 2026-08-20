"""SQLite persistence for accounts, monitor jobs, logs, settings."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite

from runtime_paths import data_dir

DEFAULT_DB = data_dir() / "guadan.db"


class Database:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path or DEFAULT_DB)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                platform TEXT PRIMARY KEY,
                username TEXT DEFAULT '',
                profile_path TEXT DEFAULT '',
                balance TEXT DEFAULT '',
                extra_json TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS monitor_jobs (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                label TEXT DEFAULT '',
                url TEXT NOT NULL,
                price_floor REAL,
                price_ceiling REAL,
                filter_sellers TEXT DEFAULT '',
                my_name TEXT DEFAULT '',
                exclude_titles TEXT DEFAULT '',
                interval_sec INTEGER DEFAULT 60,
                undercut INTEGER DEFAULT 5,
                enabled INTEGER DEFAULT 0,
                dry_run INTEGER DEFAULT 1,
                live_trade INTEGER DEFAULT 0,
                extra_json TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS action_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                platform TEXT DEFAULT '',
                level TEXT DEFAULT 'info',
                action TEXT DEFAULT '',
                message TEXT DEFAULT '',
                success INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        await self._db.commit()
        await self._ensure_defaults()

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if not self._db:
            raise RuntimeError("Database not connected")
        return self._db

    async def _ensure_defaults(self) -> None:
        defaults = {
            "default_interval_sec": "0",
            "interval_min_sec": "0",
            "interval_max_sec": "0",
            "default_undercut": "0",
            "live_trade_enabled": "0",
            "engine_port": "8765",
            "fx_rate_itembay": "",
            "fx_rate_itemmania": "",
            "ta2_cum_qty_max": "5",
            "ta2_kr_min_unit_100man": "400",
            "ta2_kr_compare_rank": "",
            "hang_unit_prices_itembay": "{}",
            "hang_unit_prices_itemmania": "{}",
            "hang_quantities_itembay": "{}",
            "hang_quantities_itemmania": "{}",
            "selected_orders_itembay": "[]",
            "selected_orders_itemmania": "[]",
        }
        for k, v in defaults.items():
            cur = await self.db.execute(
                "SELECT value FROM settings WHERE key=?", (k,)
            )
            if await cur.fetchone() is None:
                await self.db.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?)", (k, v)
                )
        # 比价第几不再默认 4：清空历史默认值，须自行填写
        await self.db.execute(
            "UPDATE settings SET value='' "
            "WHERE key='ta2_kr_compare_rank' AND value='4'"
        )
        # 去掉历史强制的 1–5 分钟随机间隔
        await self.db.execute(
            "INSERT INTO settings(key, value) VALUES('interval_min_sec', '0') "
            "ON CONFLICT(key) DO UPDATE SET value='0'"
        )
        await self.db.execute(
            "INSERT INTO settings(key, value) VALUES('interval_max_sec', '0') "
            "ON CONFLICT(key) DO UPDATE SET value='0'"
        )
        # 排除标题（比价跳过标题相同的挂单）
        try:
            await self.db.execute(
                "ALTER TABLE monitor_jobs ADD COLUMN exclude_titles TEXT DEFAULT ''"
            )
            await self.db.commit()
        except Exception:
            pass
        # Ensure Itembay / Itemmania / DD373 share the same 3 games for compare
        await self._ensure_game_jobs()

    async def _ensure_game_jobs(self) -> None:
        """Ensure Itembay / Itemmania / DD373 share the same 3 games for compare."""
        from adapters.dd373 import DD373_JOB_URLS

        games = [
            (
                "itembay-poe1",
                "itembay",
                "塔2",
                "https://www.itembay.com/item/sell/game-3603",
            ),
            (
                "itembay-poe2",
                "itembay",
                "天堂经典",
                "https://www.itembay.com/item/sell/game-3828/type-3",
            ),
            (
                "itembay-d4",
                "itembay",
                "sol",
                "https://www.itembay.com/item/sell/game-4469/server-0/type-4",
            ),
            (
                "itemmania-poe1",
                "itemmania",
                "塔2",
                "https://www.itemmania.com/sell/list.html?search_game=5799&search_server=all&search_goods=all",
            ),
            (
                "itemmania-poe2",
                "itemmania",
                "天堂经典",
                "https://www.itemmania.com/sell/list.html?search_game=5913&search_server=all&search_goods=all",
            ),
            (
                "itemmania-d4",
                "itemmania",
                "sol",
                "https://www.itemmania.com/sell/list.html?search_game=5885&search_server=all&search_goods=all",
            ),
            ("dd373-ta2", "dd373", "塔2", DD373_JOB_URLS["dd373-ta2"]),
            (
                "dd373-lineage",
                "dd373",
                "天堂经典",
                DD373_JOB_URLS["dd373-lineage"],
            ),
            ("dd373-sol", "dd373", "sol", DD373_JOB_URLS["dd373-sol"]),
        ]
        for jid, platform, label, url in games:
            cur = await self.db.execute(
                "SELECT id, label, url FROM monitor_jobs WHERE id=?", (jid,)
            )
            row = await cur.fetchone()
            if row is None:
                await self.db.execute(
                    """
                    INSERT INTO monitor_jobs
                    (id, platform, label, url, price_floor, price_ceiling,
                     filter_sellers, my_name, interval_sec, undercut, enabled, dry_run, live_trade)
                    VALUES (?, ?, ?, ?, NULL, NULL, '', '', 60, 5, 0, 1, 0)
                    """,
                    (jid, platform, label, url),
                )
            else:
                # Keep label/url aligned with DD373 game mapping for compare
                await self.db.execute(
                    "UPDATE monitor_jobs SET label=?, url=?, platform=? WHERE id=?",
                    (label, url, platform, jid),
                )
        await self.db.commit()

    async def get_settings(self) -> dict[str, str]:
        cur = await self.db.execute("SELECT key, value FROM settings")
        rows = await cur.fetchall()
        return {r["key"]: r["value"] for r in rows}

    async def update_settings(self, data: dict[str, Any]) -> dict[str, str]:
        for k, v in data.items():
            await self.db.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, str(v)),
            )
        await self.db.commit()
        return await self.get_settings()

    async def upsert_account(self, platform: str, **fields: Any) -> dict[str, Any]:
        cur = await self.db.execute(
            "SELECT * FROM accounts WHERE platform=?", (platform,)
        )
        existing = await cur.fetchone()
        if existing is None:
            await self.db.execute(
                "INSERT INTO accounts(platform) VALUES(?)", (platform,)
            )
        allowed = {"username", "profile_path", "balance", "extra_json"}
        sets = []
        vals: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                continue
            # Don't wipe a known nick with empty scrape
            if k == "username" and not (str(v or "").strip()):
                continue
            if k == "extra_json" and not isinstance(v, str):
                v = json.dumps(v, ensure_ascii=False)
            sets.append(f"{k}=?")
            vals.append(v)
        if sets:
            vals.append(platform)
            await self.db.execute(
                f"UPDATE accounts SET {', '.join(sets)} WHERE platform=?",
                vals,
            )
        await self.db.commit()
        return await self.get_account(platform)

    async def get_account(self, platform: str) -> dict[str, Any]:
        cur = await self.db.execute(
            "SELECT * FROM accounts WHERE platform=?", (platform,)
        )
        row = await cur.fetchone()
        if not row:
            return {"platform": platform, "username": "", "balance": "", "profile_path": ""}
        return dict(row)

    async def list_jobs(self) -> list[dict[str, Any]]:
        cur = await self.db.execute("SELECT * FROM monitor_jobs ORDER BY platform, label")
        rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        cur = await self.db.execute(
            "SELECT * FROM monitor_jobs WHERE id=?", (job_id,)
        )
        row = await cur.fetchone()
        return dict(row) if row else None

    async def upsert_job(self, job: dict[str, Any]) -> dict[str, Any]:
        jid = job["id"]
        existing = await self.get_job(jid)
        if existing is None:
            await self.db.execute(
                """
                INSERT INTO monitor_jobs
                (id, platform, label, url, price_floor, price_ceiling,
                 filter_sellers, my_name, exclude_titles, interval_sec, undercut, enabled, dry_run, live_trade, extra_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    jid,
                    job.get("platform", "itembay"),
                    job.get("label", ""),
                    job.get("url", ""),
                    job.get("price_floor"),
                    job.get("price_ceiling"),
                    job.get("filter_sellers", ""),
                    job.get("my_name", ""),
                    job.get("exclude_titles", ""),
                    int(job.get("interval_sec", 60)),
                    int(job.get("undercut", 5)),
                    1 if job.get("enabled") else 0,
                    1 if job.get("dry_run", True) else 0,
                    1 if job.get("live_trade") else 0,
                    json.dumps(job.get("extra_json", {}), ensure_ascii=False)
                    if not isinstance(job.get("extra_json"), str)
                    else job.get("extra_json", "{}"),
                ),
            )
        else:
            fields = [
                "platform", "label", "url", "price_floor", "price_ceiling",
                "filter_sellers", "my_name", "exclude_titles", "interval_sec",
                "undercut", "enabled", "dry_run", "live_trade", "extra_json",
            ]
            sets = []
            vals: list[Any] = []
            for f in fields:
                if f in job:
                    v = job[f]
                    if f in ("enabled", "dry_run", "live_trade"):
                        v = 1 if v else 0
                    if f == "extra_json" and not isinstance(v, str):
                        v = json.dumps(v, ensure_ascii=False)
                    sets.append(f"{f}=?")
                    vals.append(v)
            if sets:
                vals.append(jid)
                await self.db.execute(
                    f"UPDATE monitor_jobs SET {', '.join(sets)} WHERE id=?",
                    vals,
                )
        await self.db.commit()
        result = await self.get_job(jid)
        assert result is not None
        return result

    async def add_log(
        self,
        platform: str,
        message: str,
        *,
        level: str = "info",
        action: str = "",
        success: bool = True,
    ) -> dict[str, Any]:
        ts = datetime.now().strftime("%H:%M:%S")
        await self.db.execute(
            """
            INSERT INTO action_logs(ts, platform, level, action, message, success)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ts, platform, level, action, message, 1 if success else 0),
        )
        await self.db.commit()
        # Keep last 500
        await self.db.execute(
            """
            DELETE FROM action_logs WHERE id NOT IN (
                SELECT id FROM action_logs ORDER BY id DESC LIMIT 500
            )
            """
        )
        await self.db.commit()
        cur = await self.db.execute("SELECT last_insert_rowid()")
        row = await cur.fetchone()
        log_id = int(row[0]) if row else None
        return {
            "id": log_id,
            "time": ts,
            "platform": platform,
            "level": level,
            "action": action,
            "message": message,
            "success": success,
        }

    async def list_logs(self, limit: int = 200) -> list[dict[str, Any]]:
        cur = await self.db.execute(
            "SELECT * FROM action_logs ORDER BY id DESC LIMIT ?", (limit,)
        )
        rows = await cur.fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "time": r["ts"],
                    "platform": r["platform"],
                    "level": r["level"],
                    "action": r["action"],
                    "message": r["message"],
                    "success": bool(r["success"]),
                }
            )
        return list(reversed(out))

    async def clear_logs(self) -> None:
        await self.db.execute("DELETE FROM action_logs")
        await self.db.commit()


def profile_dir(platform: str) -> Path:
    base = data_dir() / "profiles" / platform
    base.mkdir(parents=True, exist_ok=True)
    return base
