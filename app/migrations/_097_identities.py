import logging

import aiosqlite

logger = logging.getLogger(__name__)


async def migrate(conn: aiosqlite.Connection) -> None:
    """Adds ``identities`` and ``identity_messages``.

    Extra MeshCore identities this server receives direct messages for, next to
    the radio's own. Their messages live in their own table on purpose: nothing
    that answers or forwards ordinary DMs (bots, push, virtual node) may pick one
    up and reply as the radio's identity.
    """
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS identities (
            public_key TEXT PRIMARY KEY,
            private_key TEXT NOT NULL,
            name TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL,
            last_advert_at INTEGER
        )
        """
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS identity_messages (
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
            UNIQUE (identity_key, contact_key, sender_timestamp, text),
            FOREIGN KEY (identity_key) REFERENCES identities(public_key) ON DELETE CASCADE
        )
        """
    )
    await conn.commit()
