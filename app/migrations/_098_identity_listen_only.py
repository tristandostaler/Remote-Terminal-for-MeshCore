import aiosqlite


async def migrate(conn: aiosqlite.Connection) -> None:
    """Adds ``identities.listen_only``: receive without acknowledging or advertising."""
    cursor = await conn.execute("PRAGMA table_info(identities)")
    columns = {row[1] for row in await cursor.fetchall()}
    if columns and "listen_only" not in columns:
        await conn.execute(
            "ALTER TABLE identities ADD COLUMN listen_only INTEGER NOT NULL DEFAULT 0"
        )
    await conn.commit()
