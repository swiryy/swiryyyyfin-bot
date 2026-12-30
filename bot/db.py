from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import aiosqlite

DEFAULT_GOAL_NAME = "Samsung S24 Ultra"
DEFAULT_GOAL_AMOUNT = 12000
DEFAULT_PLAN_MONTHS = 3
DEFAULT_SCHOLARSHIP = 4000
DEFAULT_WORK_TARGET = 1500
DEFAULT_PLEASURE_LIMIT = 1200
DEFAULT_SPLIT_PHONE = 70
DEFAULT_SPLIT_PLEASURE = 20
DEFAULT_SPLIT_BASE = 10

ENVELOPES = ("phone", "pleasure", "base")


class Database:
    def __init__(self, db_path: Path, tz: ZoneInfo) -> None:
        self.db_path = db_path
        self.tz = tz
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._init_schema()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    def now(self) -> datetime:
        return datetime.now(self.tz)

    async def _init_schema(self) -> None:
        await self.conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                goal_name TEXT NOT NULL DEFAULT '{DEFAULT_GOAL_NAME}',
                goal_amount INTEGER NOT NULL DEFAULT {DEFAULT_GOAL_AMOUNT},
                plan_months INTEGER NOT NULL DEFAULT {DEFAULT_PLAN_MONTHS},
                scholarship_amount INTEGER NOT NULL DEFAULT {DEFAULT_SCHOLARSHIP},
                work_target_monthly INTEGER NOT NULL DEFAULT {DEFAULT_WORK_TARGET},
                pleasure_monthly_limit INTEGER NOT NULL DEFAULT {DEFAULT_PLEASURE_LIMIT},
                split_phone_pct INTEGER NOT NULL DEFAULT {DEFAULT_SPLIT_PHONE},
                split_pleasure_pct INTEGER NOT NULL DEFAULT {DEFAULT_SPLIT_PLEASURE},
                split_base_pct INTEGER NOT NULL DEFAULT {DEFAULT_SPLIT_BASE},
                checkin_hour INTEGER NOT NULL DEFAULT 21,
                checkin_minute INTEGER NOT NULL DEFAULT 0,
                checkin_enabled INTEGER NOT NULL DEFAULT 1,
                streak_days INTEGER NOT NULL DEFAULT 0,
                last_checkin_date TEXT,
                last_weekly_date TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS envelopes (
                user_id INTEGER NOT NULL,
                envelope TEXT NOT NULL,
                balance INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, envelope),
                FOREIGN KEY (user_id) REFERENCES user_settings(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                category TEXT NOT NULL,
                label TEXT NOT NULL,
                amount INTEGER NOT NULL,
                phone_delta INTEGER NOT NULL DEFAULT 0,
                pleasure_delta INTEGER NOT NULL DEFAULT 0,
                base_delta INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                tx_date TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES user_settings(user_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id, tx_date);

            CREATE TABLE IF NOT EXISTS pending_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                amount INTEGER NOT NULL,
                category TEXT NOT NULL,
                label TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        await self.conn.commit()

    async def ensure_user(self, user_id: int, chat_id: int) -> dict[str, Any]:
        now_iso = self.now().isoformat(timespec="seconds")
        await self.conn.execute(
            """
            INSERT INTO user_settings (user_id, chat_id, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET chat_id = excluded.chat_id
            """,
            (user_id, chat_id, now_iso),
        )
        for env in ENVELOPES:
            await self.conn.execute(
                """
                INSERT OR IGNORE INTO envelopes (user_id, envelope, balance)
                VALUES (?, ?, 0)
                """,
                (user_id, env),
            )
        await self.conn.commit()
        return await self.get_user_settings(user_id)

    async def get_user_settings(self, user_id: int) -> dict[str, Any]:
        cursor = await self.conn.execute(
            "SELECT * FROM user_settings WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            raise KeyError(f"User {user_id} not initialized")
        return dict(row)

    async def list_checkin_users(self) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            "SELECT * FROM user_settings WHERE checkin_enabled = 1"
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def update_user_settings(self, user_id: int, **fields: Any) -> dict[str, Any]:
        allowed = {
            "goal_name",
            "goal_amount",
            "plan_months",
            "scholarship_amount",
            "work_target_monthly",
            "pleasure_monthly_limit",
            "split_phone_pct",
            "split_pleasure_pct",
            "split_base_pct",
            "checkin_hour",
            "checkin_minute",
            "checkin_enabled",
            "streak_days",
            "last_checkin_date",
            "last_weekly_date",
        }
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return await self.get_user_settings(user_id)
        assignments = ", ".join(f"{k} = ?" for k in clean)
        params = list(clean.values()) + [user_id]
        await self.conn.execute(
            f"UPDATE user_settings SET {assignments} WHERE user_id = ?",
            params,
        )
        await self.conn.commit()
        return await self.get_user_settings(user_id)

    async def get_balances(self, user_id: int) -> dict[str, int]:
        cursor = await self.conn.execute(
            "SELECT envelope, balance FROM envelopes WHERE user_id = ?",
            (user_id,),
        )
        rows = await cursor.fetchall()
        result = {env: 0 for env in ENVELOPES}
        for row in rows:
            result[row["envelope"]] = int(row["balance"])
        return result

    async def record_transaction(
        self,
        *,
        user_id: int,
        kind: str,
        category: str,
        label: str,
        amount: int,
        phone_delta: int = 0,
        pleasure_delta: int = 0,
        base_delta: int = 0,
        at: datetime | None = None,
    ) -> dict[str, Any]:
        ts = at or self.now()
        created_at = ts.isoformat(timespec="seconds")
        tx_date = ts.strftime("%Y-%m-%d")

        cursor = await self.conn.execute(
            """
            INSERT INTO transactions (
                user_id, kind, category, label, amount,
                phone_delta, pleasure_delta, base_delta, created_at, tx_date
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                kind,
                category,
                label,
                int(amount),
                int(phone_delta),
                int(pleasure_delta),
                int(base_delta),
                created_at,
                tx_date,
            ),
        )
        tx_id = cursor.lastrowid

        deltas = {
            "phone": int(phone_delta),
            "pleasure": int(pleasure_delta),
            "base": int(base_delta),
        }
        for env, delta in deltas.items():
            if delta != 0:
                await self.conn.execute(
                    """
                    UPDATE envelopes
                    SET balance = balance + ?
                    WHERE user_id = ? AND envelope = ?
                    """,
                    (delta, user_id, env),
                )

        await self.conn.commit()
        return {
            "id": tx_id,
            "user_id": user_id,
            "kind": kind,
            "category": category,
            "label": label,
            "amount": int(amount),
            "phone_delta": int(phone_delta),
            "pleasure_delta": int(pleasure_delta),
            "base_delta": int(base_delta),
            "created_at": created_at,
            "tx_date": tx_date,
        }

    async def undo_last_transaction(self, user_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            """
            SELECT * FROM transactions
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        tx = dict(row)
        deltas = {
            "phone": -int(tx["phone_delta"]),
            "pleasure": -int(tx["pleasure_delta"]),
            "base": -int(tx["base_delta"]),
        }
        for env, delta in deltas.items():
            if delta != 0:
                await self.conn.execute(
                    """
                    UPDATE envelopes
                    SET balance = balance + ?
                    WHERE user_id = ? AND envelope = ?
                    """,
                    (delta, user_id, env),
                )
        await self.conn.execute("DELETE FROM transactions WHERE id = ?", (tx["id"],))
        await self.conn.commit()
        return tx

    async def get_recent_transactions(self, user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            """
            SELECT * FROM transactions
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_transactions_in_range(
        self, user_id: int, start_date: str, end_date: str
    ) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            """
            SELECT * FROM transactions
            WHERE user_id = ? AND tx_date >= ? AND tx_date <= ?
            ORDER BY id ASC
            """,
            (user_id, start_date, end_date),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_today_summary(self, user_id: int, date_str: str) -> dict[str, int]:
        cursor = await self.conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN kind = 'expense' THEN amount ELSE 0 END), 0) AS spent_total,
                COALESCE(SUM(CASE WHEN kind = 'expense' AND pleasure_delta < 0 THEN -pleasure_delta ELSE 0 END), 0) AS spent_pleasure,
                COALESCE(SUM(CASE WHEN kind = 'expense' AND base_delta < 0 THEN -base_delta ELSE 0 END), 0) AS spent_base,
                COALESCE(SUM(CASE WHEN kind = 'income' THEN amount ELSE 0 END), 0) AS income_total,
                COALESCE(SUM(CASE WHEN phone_delta < 0 THEN -phone_delta ELSE 0 END), 0) AS phone_withdrawn,
                COALESCE(SUM(CASE WHEN phone_delta > 0 THEN phone_delta ELSE 0 END), 0) AS phone_added,
                COUNT(*) AS tx_count
            FROM transactions
            WHERE user_id = ? AND tx_date = ?
            """,
            (user_id, date_str),
        )
        row = await cursor.fetchone()
        return {k: int(row[k]) for k in row.keys()} if row else {
            "spent_total": 0,
            "spent_pleasure": 0,
            "spent_base": 0,
            "income_total": 0,
            "phone_withdrawn": 0,
            "phone_added": 0,
            "tx_count": 0,
        }

    async def create_pending_action(
        self,
        *,
        user_id: int,
        action_type: str,
        amount: int,
        category: str,
        label: str,
    ) -> int:
        now_iso = self.now().isoformat(timespec="seconds")
        cursor = await self.conn.execute(
            """
            INSERT INTO pending_actions (user_id, action_type, amount, category, label, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, action_type, int(amount), category, label, now_iso),
        )
        await self.conn.commit()
        return int(cursor.lastrowid)

    async def pop_pending_action(self, pending_id: int, user_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            """
            SELECT * FROM pending_actions
            WHERE id = ? AND user_id = ?
            """,
            (pending_id, user_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        await self.conn.execute("DELETE FROM pending_actions WHERE id = ?", (pending_id,))
        await self.conn.commit()
        return dict(row)

    async def get_pending_action(self, pending_id: int, user_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            "SELECT * FROM pending_actions WHERE id = ? AND user_id = ?",
            (pending_id, user_id),
        )
        row = await cursor.fetchone()
        return dict(row) if row is not None else None
