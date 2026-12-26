"""基于 SQLite 的轻量级长期记忆、每日观察日记、伴侣状态、对话历史与提醒存储。"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from backend.memory.semantic import SemanticMemoryRanker


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _clamp(val: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, val))


class MemoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ranker = SemanticMemoryRanker()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        now = _now_iso()
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS companion_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    mood INTEGER NOT NULL DEFAULT 80,
                    energy INTEGER NOT NULL DEFAULT 85,
                    intimacy INTEGER NOT NULL DEFAULT 10,
                    dorayaki_count INTEGER NOT NULL DEFAULT 0,
                    last_interaction_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    emotion TEXT NOT NULL DEFAULT 'neutral',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL DEFAULT 'fact',
                    content TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 3,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    trigger_at TEXT NOT NULL,
                    triggered INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_diaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    diary_date TEXT UNIQUE NOT NULL,
                    summary TEXT NOT NULL,
                    mood_avg INTEGER NOT NULL DEFAULT 80,
                    message_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO companion_state
                (id, mood, energy, intimacy, dorayaki_count, last_interaction_at)
                VALUES (1, 80, 85, 10, 0, ?)
                """,
                (now,),
            )

    # ---------- 伴侣状态 ----------

    def get_state(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT mood, energy, intimacy, dorayaki_count, last_interaction_at "
                "FROM companion_state WHERE id = 1"
            ).fetchone()
            if row is None:
                return {
                    "mood": 80,
                    "energy": 85,
                    "intimacy": 10,
                    "dorayaki_count": 0,
                    "last_interaction_at": _now_iso(),
                }
            return dict(row)

    def update_state(
        self,
        mood_delta: int = 0,
        energy_delta: int = 0,
        intimacy_delta: int = 0,
        dorayaki_delta: int = 0,
    ) -> dict[str, Any]:
        now = _now_iso()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT mood, energy, intimacy, dorayaki_count "
                "FROM companion_state WHERE id = 1"
            ).fetchone()
            mood = _clamp((row["mood"] if row else 80) + mood_delta, 0, 100)
            energy = _clamp((row["energy"] if row else 85) + energy_delta, 0, 100)
            intimacy = max(0, (row["intimacy"] if row else 10) + intimacy_delta)
            dorayaki_count = max(
                0, (row["dorayaki_count"] if row else 0) + dorayaki_delta
            )
            conn.execute(
                """
                UPDATE companion_state
                SET mood = ?, energy = ?, intimacy = ?, dorayaki_count = ?, last_interaction_at = ?
                WHERE id = 1
                """,
                (mood, energy, intimacy, dorayaki_count, now),
            )
            return {
                "mood": mood,
                "energy": energy,
                "intimacy": intimacy,
                "dorayaki_count": dorayaki_count,
                "last_interaction_at": now,
            }

    # ---------- 对话历史 ----------

    def add_message(self, role: str, content: str, emotion: str = "neutral") -> int:
        now = _now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO messages (role, content, emotion, created_at) VALUES (?, ?, ?, ?)",
                (role, content, emotion, now),
            )
            return int(cur.lastrowid)

    def get_recent_messages(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, role, content, emotion, created_at FROM messages "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in reversed(rows)]

    def get_messages_for_date(self, date_str: str) -> list[dict[str, Any]]:
        prefix = f"{date_str.strip()}%"
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, role, content, emotion, created_at FROM messages "
                "WHERE created_at LIKE ? ORDER BY id ASC",
                (prefix,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_messages(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM messages")

    # ---------- 长期记忆 ----------

    def add_memory(
        self, content: str, category: str = "fact", importance: int = 3
    ) -> dict[str, Any]:
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("记忆内容不能为空")
        imp = _clamp(int(importance), 1, 5)
        cat = (category or "fact").strip()[:32]
        now = _now_iso()

        with self._connect() as conn:
            existing_rows = conn.execute(
                "SELECT id, category, content, importance, created_at, updated_at FROM memories"
            ).fetchall()
            cleaned_lower = cleaned.lower()
            for row in existing_rows:
                ex_lower = row["content"].strip().lower()
                if ex_lower == cleaned_lower or cleaned_lower in ex_lower:
                    new_imp = max(row["importance"], imp)
                    conn.execute(
                        "UPDATE memories SET importance = ?, updated_at = ? WHERE id = ?",
                        (new_imp, now, row["id"]),
                    )
                    updated = dict(row)
                    updated["importance"] = new_imp
                    updated["updated_at"] = now
                    updated["deduplicated"] = True
                    return updated
                if ex_lower in cleaned_lower:
                    new_imp = max(row["importance"], imp)
                    conn.execute(
                        "UPDATE memories SET content = ?, category = ?, importance = ?, updated_at = ? "
                        "WHERE id = ?",
                        (cleaned, cat, new_imp, now, row["id"]),
                    )
                    return {
                        "id": row["id"],
                        "category": cat,
                        "content": cleaned,
                        "importance": new_imp,
                        "created_at": row["created_at"],
                        "updated_at": now,
                        "deduplicated": True,
                    }

            cur = conn.execute(
                "INSERT INTO memories (category, content, importance, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (cat, cleaned, imp, now, now),
            )
            return {
                "id": int(cur.lastrowid),
                "category": cat,
                "content": cleaned,
                "importance": imp,
                "created_at": now,
                "updated_at": now,
                "deduplicated": False,
            }

    def list_memories(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, category, content, importance, created_at, updated_at "
                "FROM memories ORDER BY importance DESC, updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def search_memories(self, query: str, limit: int = 6) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, category, content, importance, created_at, updated_at "
                "FROM memories ORDER BY importance DESC, updated_at DESC"
            ).fetchall()
        memories = [dict(r) for r in rows]
        return self._ranker.rank(query=query, memories=memories, limit=limit)

    def delete_memory(self, memory_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            return cur.rowcount > 0

    # ---------- 每日观察日记 ----------

    def save_diary(
        self,
        diary_date: str,
        summary: str,
        mood_avg: int = 80,
        message_count: int = 0,
    ) -> dict[str, Any]:
        cleaned = summary.strip()
        if not cleaned:
            raise ValueError("日记内容不能为空")
        now = _now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_diaries (diary_date, summary, mood_avg, message_count, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(diary_date) DO UPDATE SET
                    summary = excluded.summary,
                    mood_avg = excluded.mood_avg,
                    message_count = excluded.message_count,
                    created_at = excluded.created_at
                """,
                (diary_date, cleaned, _clamp(int(mood_avg), 0, 100), int(message_count), now),
            )
            row = conn.execute(
                "SELECT id, diary_date, summary, mood_avg, message_count, created_at "
                "FROM daily_diaries WHERE diary_date = ?",
                (diary_date,),
            ).fetchone()
            return dict(row)

    def list_diaries(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, diary_date, summary, mood_avg, message_count, created_at "
                "FROM daily_diaries ORDER BY diary_date DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_latest_diary(self) -> dict[str, Any] | None:
        diaries = self.list_diaries(limit=1)
        return diaries[0] if diaries else None

    def delete_diary(self, diary_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM daily_diaries WHERE id = ?", (diary_id,))
            return cur.rowcount > 0

    # ---------- 定时铃铛提醒 ----------

    def add_reminder(self, content: str, trigger_at_iso: str) -> dict[str, Any]:
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("提醒内容不能为空")
        now = _now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (content, trigger_at, triggered, created_at) "
                "VALUES (?, ?, 0, ?)",
                (cleaned, trigger_at_iso, now),
            )
            return {
                "id": int(cur.lastrowid),
                "content": cleaned,
                "trigger_at": trigger_at_iso,
                "triggered": 0,
                "created_at": now,
            }

    def list_reminders(self, include_triggered: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if include_triggered:
                rows = conn.execute(
                    "SELECT id, content, trigger_at, triggered, created_at "
                    "FROM reminders ORDER BY trigger_at ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, content, trigger_at, triggered, created_at "
                    "FROM reminders WHERE triggered = 0 ORDER BY trigger_at ASC"
                ).fetchall()
            return [dict(r) for r in rows]

    def pop_due_reminders(self, now_iso: str | None = None) -> list[dict[str, Any]]:
        """原子获取并标记所有已到时间的提醒。"""
        now_dt = (
            datetime.fromisoformat(now_iso)
            if now_iso
            else datetime.now().astimezone()
        )
        if now_dt.tzinfo is None:
            now_dt = now_dt.astimezone()

        due: list[dict[str, Any]] = []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, content, trigger_at, triggered, created_at "
                "FROM reminders WHERE triggered = 0 ORDER BY trigger_at ASC"
            ).fetchall()
            due_ids: list[int] = []
            for row in rows:
                try:
                    t_dt = datetime.fromisoformat(row["trigger_at"])
                    if t_dt.tzinfo is None:
                        t_dt = t_dt.astimezone()
                except ValueError:
                    continue
                if t_dt <= now_dt:
                    due_ids.append(row["id"])
                    item = dict(row)
                    item["triggered"] = 1
                    due.append(item)

            if due_ids:
                placeholders = ",".join("?" for _ in due_ids)
                conn.execute(
                    f"UPDATE reminders SET triggered = 1 WHERE id IN ({placeholders})",
                    due_ids,
                )
        return due

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            return cur.rowcount > 0
