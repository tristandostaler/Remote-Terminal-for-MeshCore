"""Tests for migration 096: assistant_messages.superseded_at."""

import aiosqlite
import pytest

from app.migrations import get_version, run_migrations, set_version
from tests.test_migrations.conftest import LATEST_SCHEMA_VERSION


class TestMigration096:
    @pytest.mark.asyncio
    async def test_adds_superseded_at(self):
        conn = await aiosqlite.connect(":memory:")
        try:
            await set_version(conn, 94)
            await conn.commit()
            await run_migrations(conn)
            assert await get_version(conn) == LATEST_SCHEMA_VERSION
            cursor = await conn.execute("PRAGMA table_info(assistant_messages)")
            assert "superseded_at" in {row[1] for row in await cursor.fetchall()}
        finally:
            await conn.close()

    @pytest.mark.asyncio
    async def test_is_idempotent_and_skips_a_missing_table(self):
        from app.migrations._096_assistant_superseded import migrate

        conn = await aiosqlite.connect(":memory:")
        try:
            await migrate(conn)  # no table yet: nothing to do
            await conn.execute("CREATE TABLE assistant_messages (id INTEGER PRIMARY KEY)")
            await migrate(conn)
            await migrate(conn)
            cursor = await conn.execute("PRAGMA table_info(assistant_messages)")
            assert "superseded_at" in {row[1] for row in await cursor.fetchall()}
        finally:
            await conn.close()
