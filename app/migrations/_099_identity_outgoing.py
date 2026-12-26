import aiosqlite


async def migrate(conn: aiosqlite.Connection) -> None:
    """Adds ``identity_messages.outgoing`` for messages sent from an extra identity.

    The table is rebuilt because the direction has to be part of the uniqueness
    rule: "ok" sent and "ok" received in the same second are two messages.
    """
    cursor = await conn.execute("PRAGMA table_info(identity_messages)")
    columns = {row[1] for row in await cursor.fetchall()}
    if not columns or "outgoing" in columns:
        await conn.commit()
        return
    # All or nothing: DDL alone does not open a transaction, and stopping between
    # the DROP and the RENAME would lose the messages.
    if not conn.in_transaction:
        await conn.execute("BEGIN")
    try:
        await conn.execute(
            """
            CREATE TABLE identity_messages_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                identity_key TEXT NOT NULL,
                contact_key TEXT NOT NULL,
                sender_name TEXT,
                text TEXT NOT NULL,
                sender_timestamp INTEGER NOT NULL,
                received_at INTEGER NOT NULL,
                path TEXT,
                path_len INTEGER,
                rssi INTEGER,
                snr REAL,
                ack_state TEXT NOT NULL DEFAULT 'pending',
                read INTEGER NOT NULL DEFAULT 0,
                outgoing INTEGER NOT NULL DEFAULT 0,
                UNIQUE (identity_key, contact_key, sender_timestamp, text, outgoing),
                FOREIGN KEY (identity_key) REFERENCES identities(public_key) ON DELETE CASCADE
            )
            """
        )
        kept = (
            "id, identity_key, contact_key, sender_name, text, sender_timestamp, received_at, "
            "path, path_len, rssi, snr, ack_state, read"
        )
        await conn.execute(
            f"INSERT INTO identity_messages_new ({kept}) SELECT {kept} FROM identity_messages"
        )
        await conn.execute("DROP TABLE identity_messages")
        await conn.execute("ALTER TABLE identity_messages_new RENAME TO identity_messages")
    except Exception:
        await conn.rollback()
        raise
    await conn.commit()
