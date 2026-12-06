"""Tests for migration 095: AI assistant tables."""

import aiosqlite
import pytest

from app.migrations import get_version, run_migrations, set_version
from tests.test_migrations.conftest import LATEST_SCHEMA_VERSION


class TestMigration095:
    @pytest.mark.asyncio
    async def test_creates_assistant_tables_with_default_settings_row(self):
        conn = await aiosqlite.connect(":memory:")
        conn.row_factory = aiosqlite.Row
        try:
            await set_version(conn, 94)
            await conn.commit()

            applied = await run_migrations(conn)

            assert applied == LATEST_SCHEMA_VERSION - 94
            assert await get_version(conn) == LATEST_SCHEMA_VERSION
            cursor = await conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = {row[0] for row in await cursor.fetchall()}
            assert {
                "assistant_settings",
                "assistant_conversations",
                "assistant_messages",
                "assistant_tasks",
            } <= tables
            cursor = await conn.execute("SELECT * FROM assistant_settings")
            row = await cursor.fetchone()
            assert row["model"] == "claude-opus-5-5"
            assert row["require_approval"] == 1
            assert row["api_key"] == ""
            assert row["deepseek_model"] == "deepseek-v4-pro"
            assert row["deepseek_auth"] == "account"
            assert row["deepseek_account_token"] == ""
            assert row["gemini_model"] == "gemini-3.8-flash"
            assert row["gemini_api_key"] == ""
            cursor = await conn.execute("PRAGMA table_info(assistant_messages)")
            assert "provider" in {col[1] for col in await cursor.fetchall()}
        finally:
            await conn.close()

    @pytest.mark.asyncio
    async def test_is_idempotent(self):
        from app.migrations._095_assistant import migrate

        conn = await aiosqlite.connect(":memory:")
        try:
            await migrate(conn)
            await migrate(conn)
            cursor = await conn.execute("SELECT COUNT(*) FROM assistant_settings")
            assert (await cursor.fetchone())[0] == 1
        finally:
            await conn.close()
