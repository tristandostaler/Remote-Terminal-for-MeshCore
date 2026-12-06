import logging

import aiosqlite

logger = logging.getLogger(__name__)


async def migrate(conn: aiosqlite.Connection) -> None:
    """Adds ``assistant_messages.superseded_at``.

    Editing a sent message or regenerating an answer replaces the tail of a
    conversation. The replaced turns are kept, stamped with the time they were
    superseded, and drop out of the replayed history and the chat view; no
    stored content is rewritten or deleted.
    """
    tables_cursor = await conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    if "assistant_messages" in {row[0] for row in await tables_cursor.fetchall()}:
        col_cursor = await conn.execute("PRAGMA table_info(assistant_messages)")
        columns = {row[1] for row in await col_cursor.fetchall()}
        if "superseded_at" not in columns:
            await conn.execute("ALTER TABLE assistant_messages ADD COLUMN superseded_at INTEGER")
    await conn.commit()
