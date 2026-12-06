"""Database CRUD for the AI assistant: settings, conversations, messages, tasks."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Literal

import aiosqlite

from app.database import db
from app.models import (
    AssistantConversationSummary,
    AssistantMessageRecord,
    AssistantTask,
)


class AssistantSettingsRepository:
    """The singleton ``assistant_settings`` row (``id = 1``)."""

    @staticmethod
    async def get_raw() -> dict[str, Any]:
        """Every column, the API key included. Never hand this to the API layer."""
        async with db.readonly() as conn:
            async with conn.execute("SELECT * FROM assistant_settings WHERE id = 1") as cursor:
                row = await cursor.fetchone()
        if row is None:
            async with db.tx() as conn:
                await conn.execute("INSERT OR IGNORE INTO assistant_settings (id) VALUES (1)")
            return await AssistantSettingsRepository.get_raw()
        data = dict(row)
        data["require_approval"] = bool(data["require_approval"])
        return data

    @staticmethod
    async def update(**fields: Any) -> None:
        allowed = {
            "provider",
            "api_key",
            "model",
            "effort",
            "require_approval",
            "max_tool_rounds",
            "custom_instructions",
            "deepseek_model",
            "deepseek_auth",
            "deepseek_api_key",
            "deepseek_account_token",
            "deepseek_account_label",
            "deepseek_device_id",
            "gemini_model",
            "gemini_api_key",
        }
        updates: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in allowed or value is None:
                continue
            updates.append(f"{key} = ?")
            params.append((1 if value else 0) if key == "require_approval" else value)
        if not updates:
            return
        await AssistantSettingsRepository.get_raw()  # make sure the row exists
        async with db.tx() as conn:
            await conn.execute(
                f"UPDATE assistant_settings SET {', '.join(updates)} WHERE id = 1", params
            )


def _row_to_conversation(row: aiosqlite.Row) -> AssistantConversationSummary:
    return AssistantConversationSummary(
        id=row["id"],
        title=row["title"],
        origin=row["origin"],
        task_id=row["task_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class AssistantConversationRepository:
    @staticmethod
    async def get_all(limit: int = 200) -> list[AssistantConversationSummary]:
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT * FROM assistant_conversations ORDER BY updated_at DESC LIMIT ?", (limit,)
            ) as cursor:
                rows = await cursor.fetchall()
        return [_row_to_conversation(row) for row in rows]

    @staticmethod
    async def get(conversation_id: str) -> AssistantConversationSummary | None:
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT * FROM assistant_conversations WHERE id = ?", (conversation_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return _row_to_conversation(row) if row else None

    @staticmethod
    async def create(
        title: str = "", *, origin: str = "chat", task_id: str | None = None
    ) -> AssistantConversationSummary:
        new_id = str(uuid.uuid4())
        now = int(time.time())
        async with db.tx() as conn:
            await conn.execute(
                "INSERT INTO assistant_conversations (id, title, origin, task_id, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id, title, origin, task_id, now, now),
            )
        conversation = await AssistantConversationRepository.get(new_id)
        assert conversation is not None
        return conversation

    @staticmethod
    async def rename(conversation_id: str, title: str) -> None:
        async with db.tx() as conn:
            await conn.execute(
                "UPDATE assistant_conversations SET title = ? WHERE id = ?",
                (title, conversation_id),
            )

    @staticmethod
    async def delete(conversation_id: str) -> bool:
        async with db.tx() as conn:
            await conn.execute(
                "DELETE FROM assistant_messages WHERE conversation_id = ?", (conversation_id,)
            )
            async with conn.execute(
                "DELETE FROM assistant_conversations WHERE id = ?", (conversation_id,)
            ) as cursor:
                return cursor.rowcount > 0

    @staticmethod
    async def append_message(
        conversation_id: str,
        role: Literal["user", "assistant"],
        content: list[dict[str, Any]],
        *,
        provider: str | None = None,
    ) -> AssistantMessageRecord:
        now = int(time.time())
        async with db.tx() as conn:
            async with conn.execute(
                "INSERT INTO assistant_messages (conversation_id, role, content, created_at, "
                "provider) VALUES (?, ?, ?, ?, ?)",
                (conversation_id, role, json.dumps(content, ensure_ascii=False), now, provider),
            ) as cursor:
                message_id = cursor.lastrowid
            await conn.execute(
                "UPDATE assistant_conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        assert message_id is not None
        return AssistantMessageRecord(
            id=message_id,
            role=role,
            content=content,
            created_at=now,
            provider=provider,
        )

    @staticmethod
    async def supersede_from(conversation_id: str, message_id: int) -> int:
        """Retire ``message_id`` and every later turn (edit / regenerate). Returns the count.

        The rows stay, stamped ``superseded_at``; their content is never touched.
        """
        now = int(time.time())
        async with db.tx() as conn:
            async with conn.execute(
                "UPDATE assistant_messages SET superseded_at = ? WHERE conversation_id = ? "
                "AND id >= ? AND superseded_at IS NULL",
                (now, conversation_id, message_id),
            ) as cursor:
                count = cursor.rowcount
            await conn.execute(
                "UPDATE assistant_conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return count

    @staticmethod
    async def get_messages(conversation_id: str) -> list[AssistantMessageRecord]:
        """The live history, oldest first (superseded turns left out)."""
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT * FROM assistant_messages WHERE conversation_id = ? "
                "AND superseded_at IS NULL ORDER BY id",
                (conversation_id,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [
            AssistantMessageRecord(
                id=row["id"],
                role=row["role"],
                content=json.loads(row["content"]),
                created_at=row["created_at"],
                provider=row["provider"],
            )
            for row in rows
        ]


def _row_to_task(row: aiosqlite.Row) -> AssistantTask:
    return AssistantTask(
        id=row["id"],
        name=row["name"],
        kind=row["kind"],
        cron=row["cron"],
        run_at=row["run_at"],
        timezone=row["timezone"] or "UTC",
        target_type=row["target_type"],
        target_key=row["target_key"],
        text=row["text"],
        prompt=row["prompt"],
        enabled=bool(row["enabled"]),
        next_run_at=row["next_run_at"],
        last_run_at=row["last_run_at"],
        last_result=row["last_result"],
        last_conversation_id=row["last_conversation_id"],
        created_at=row["created_at"],
    )


_TASK_COLUMNS = {
    "name",
    "kind",
    "cron",
    "run_at",
    "timezone",
    "target_type",
    "target_key",
    "text",
    "prompt",
    "enabled",
    "next_run_at",
    "last_run_at",
    "last_result",
    "last_conversation_id",
}


class AssistantTaskRepository:
    @staticmethod
    async def get_all() -> list[AssistantTask]:
        async with db.readonly() as conn:
            async with conn.execute("SELECT * FROM assistant_tasks ORDER BY created_at") as cursor:
                rows = await cursor.fetchall()
        return [_row_to_task(row) for row in rows]

    @staticmethod
    async def get(task_id: str) -> AssistantTask | None:
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT * FROM assistant_tasks WHERE id = ?", (task_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return _row_to_task(row) if row else None

    @staticmethod
    async def due(now: int) -> list[AssistantTask]:
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT * FROM assistant_tasks WHERE enabled = 1 AND next_run_at IS NOT NULL "
                "AND next_run_at <= ? ORDER BY next_run_at",
                (now,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [_row_to_task(row) for row in rows]

    @staticmethod
    async def create(**fields: Any) -> AssistantTask:
        new_id = str(uuid.uuid4())
        data = {key: value for key, value in fields.items() if key in _TASK_COLUMNS}
        if "enabled" in data:
            data["enabled"] = 1 if data["enabled"] else 0
        columns = ["id", "created_at", *data.keys()]
        values = [new_id, int(time.time()), *data.values()]
        placeholders = ", ".join("?" for _ in columns)
        async with db.tx() as conn:
            await conn.execute(
                f"INSERT INTO assistant_tasks ({', '.join(columns)}) VALUES ({placeholders})",
                values,
            )
        task = await AssistantTaskRepository.get(new_id)
        assert task is not None
        return task

    @staticmethod
    async def update(task_id: str, **fields: Any) -> AssistantTask | None:
        """Set the given columns. ``None`` values are written (they clear a column)."""
        updates: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in _TASK_COLUMNS:
                continue
            updates.append(f"{key} = ?")
            params.append((1 if value else 0) if key == "enabled" else value)
        if updates:
            params.append(task_id)
            async with db.tx() as conn:
                await conn.execute(
                    f"UPDATE assistant_tasks SET {', '.join(updates)} WHERE id = ?", params
                )
        return await AssistantTaskRepository.get(task_id)

    @staticmethod
    async def delete(task_id: str) -> bool:
        async with db.tx() as conn:
            async with conn.execute(
                "DELETE FROM assistant_tasks WHERE id = ?", (task_id,)
            ) as cursor:
                return cursor.rowcount > 0
