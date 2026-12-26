"""Extra MeshCore identities and their direct messages."""

from __future__ import annotations

from typing import Any

from app.database import db
from app.models import Identity, IdentityMessage

_IDENTITY_SELECT = """
    SELECT i.public_key, i.name, i.enabled, i.listen_only, i.created_at, i.last_advert_at,
           COUNT(m.id) AS message_count,
           COALESCE(SUM(m.read = 0), 0) AS unread_count
    FROM identities i LEFT JOIN identity_messages m ON m.identity_key = i.public_key
"""


def _to_identity(row: Any) -> Identity:
    return Identity(
        public_key=row["public_key"],
        name=row["name"],
        enabled=bool(row["enabled"]),
        listen_only=bool(row["listen_only"]),
        created_at=row["created_at"],
        last_advert_at=row["last_advert_at"],
        message_count=row["message_count"],
        unread_count=row["unread_count"],
    )


def _to_message(row: Any) -> IdentityMessage:
    return IdentityMessage(
        **{**dict(row), "read": bool(row["read"]), "outgoing": bool(row["outgoing"])}
    )


class IdentityRepository:
    @staticmethod
    async def create(
        *, public_key: str, private_key: str, name: str, now: int, listen_only: bool = False
    ) -> None:
        async with db.tx() as conn:
            await conn.execute(
                "INSERT INTO identities (public_key, private_key, name, created_at, listen_only) "
                "VALUES (?, ?, ?, ?, ?)",
                (public_key, private_key, name, now, int(listen_only)),
            )

    @staticmethod
    async def list_all() -> list[Identity]:
        async with db.readonly() as conn:
            async with conn.execute(
                _IDENTITY_SELECT + " GROUP BY i.public_key ORDER BY i.created_at, i.rowid"
            ) as cursor:
                return [_to_identity(row) for row in await cursor.fetchall()]

    @staticmethod
    async def get(public_key: str) -> Identity | None:
        async with db.readonly() as conn:
            async with conn.execute(
                _IDENTITY_SELECT + " WHERE i.public_key = ? GROUP BY i.public_key",
                (public_key.lower(),),
            ) as cursor:
                row = await cursor.fetchone()
        return _to_identity(row) if row else None

    @staticmethod
    async def load_keys() -> list[tuple[str, str, bool, bool]]:
        """Every identity as ``(private_key_hex, name, enabled, listen_only)``."""
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT private_key, name, enabled, listen_only FROM identities "
                "ORDER BY created_at, rowid"
            ) as cursor:
                rows = await cursor.fetchall()
        return [
            (row["private_key"], row["name"], bool(row["enabled"]), bool(row["listen_only"]))
            for row in rows
        ]

    @staticmethod
    async def update(
        public_key: str,
        *,
        name: str | None = None,
        enabled: bool | None = None,
        listen_only: bool | None = None,
    ) -> None:
        async with db.tx() as conn:
            await conn.execute(
                "UPDATE identities SET name = COALESCE(?, name), enabled = COALESCE(?, enabled), "
                "listen_only = COALESCE(?, listen_only) WHERE public_key = ?",
                (
                    name,
                    None if enabled is None else int(enabled),
                    None if listen_only is None else int(listen_only),
                    public_key,
                ),
            )

    @staticmethod
    async def set_last_advert(public_key: str, at: int) -> None:
        async with db.tx() as conn:
            await conn.execute(
                "UPDATE identities SET last_advert_at = ? WHERE public_key = ?", (at, public_key)
            )

    @staticmethod
    async def delete(public_key: str) -> None:
        async with db.tx() as conn:
            # Explicit rather than relying on the cascade, which needs the
            # foreign_keys pragma to be on.
            await conn.execute(
                "DELETE FROM identity_messages WHERE identity_key = ?", (public_key,)
            )
            await conn.execute("DELETE FROM identities WHERE public_key = ?", (public_key,))

    @staticmethod
    async def store_message(
        *,
        identity_key: str,
        contact_key: str,
        sender_name: str | None,
        text: str,
        sender_timestamp: int,
        received_at: int,
        path: str | None,
        path_len: int | None,
        rssi: int | None,
        snr: float | None,
        ack_state: str = "pending",
    ) -> tuple[IdentityMessage, bool]:
        """Store a message once. Returns it and whether it is new (not a retry or repeat)."""
        async with db.tx() as conn:
            cursor = await conn.execute(
                """
                INSERT OR IGNORE INTO identity_messages
                    (identity_key, contact_key, sender_name, text, sender_timestamp,
                     received_at, path, path_len, rssi, snr, ack_state)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    identity_key,
                    contact_key,
                    sender_name,
                    text,
                    sender_timestamp,
                    received_at,
                    path,
                    path_len,
                    rssi,
                    snr,
                    ack_state,
                ),
            )
            is_new = cursor.rowcount > 0
            async with conn.execute(
                "SELECT * FROM identity_messages WHERE identity_key = ? AND contact_key = ? "
                "AND sender_timestamp = ? AND text = ? AND outgoing = 0",
                (identity_key, contact_key, sender_timestamp, text),
            ) as rows:
                row = await rows.fetchone()
        assert row is not None
        return _to_message(row), is_new

    @staticmethod
    async def store_outgoing(
        *, identity_key: str, contact_key: str, contact_name: str | None, text: str, now: int
    ) -> IdentityMessage:
        """Store a message about to be sent, with a timestamp no equal message has.

        The recipient drops a second message with the same text and timestamp as
        a retry of the first.
        """
        async with db.tx() as conn:
            timestamp = now
            while True:
                cursor = await conn.execute(
                    """
                    INSERT OR IGNORE INTO identity_messages
                        (identity_key, contact_key, sender_name, text, sender_timestamp,
                         received_at, read, outgoing)
                    VALUES (?, ?, ?, ?, ?, ?, 1, 1)
                    """,
                    (identity_key, contact_key, contact_name, text, timestamp, now),
                )
                if cursor.rowcount > 0:
                    break
                timestamp += 1
            async with conn.execute(
                "SELECT * FROM identity_messages WHERE id = ?", (cursor.lastrowid,)
            ) as rows:
                row = await rows.fetchone()
        assert row is not None
        return _to_message(row)

    @staticmethod
    async def was_sent(
        *, identity_key: str, contact_key: str, text: str, sender_timestamp: int
    ) -> bool:
        """Whether this is a message we sent, so a stored copy of it is only an echo."""
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT 1 FROM identity_messages WHERE identity_key = ? AND contact_key = ? "
                "AND sender_timestamp = ? AND text = ? AND outgoing = 1",
                (identity_key, contact_key, sender_timestamp, text),
            ) as cursor:
                return await cursor.fetchone() is not None

    @staticmethod
    async def close_interrupted_sends() -> None:
        """After a restart nothing retries or waits for these any more."""
        async with db.tx() as conn:
            await conn.execute(
                "UPDATE identity_messages SET ack_state = "
                "CASE ack_state WHEN 'pending' THEN 'failed' ELSE 'undelivered' END "
                "WHERE outgoing = 1 AND ack_state IN ('pending', 'waiting')"
            )

    @staticmethod
    async def set_ack_state(message_id: int, state: str) -> IdentityMessage | None:
        """Record an outcome. An acknowledgement sent or received is never downgraded."""
        async with db.tx() as conn:
            await conn.execute(
                "UPDATE identity_messages SET ack_state = ? "
                "WHERE id = ? AND ack_state NOT IN ('sent', 'delivered')",
                (state, message_id),
            )
            async with conn.execute(
                "SELECT * FROM identity_messages WHERE id = ?", (message_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return _to_message(row) if row else None

    @staticmethod
    async def list_messages(
        identity_key: str, *, limit: int, before_id: int | None = None
    ) -> list[IdentityMessage]:
        """Newest first, by when each was heard: a recovered message has a new id but an old time."""
        async with db.readonly() as conn:
            async with conn.execute(
                "SELECT * FROM identity_messages WHERE identity_key = ? AND (? IS NULL OR "
                "(received_at, id) < (SELECT received_at, id FROM identity_messages WHERE id = ?)) "
                "ORDER BY received_at DESC, id DESC LIMIT ?",
                (identity_key, before_id, before_id, limit),
            ) as cursor:
                return [_to_message(row) for row in await cursor.fetchall()]

    @staticmethod
    async def mark_read(identity_key: str, *, up_to_id: int) -> None:
        async with db.tx() as conn:
            await conn.execute(
                "UPDATE identity_messages SET read = 1 WHERE identity_key = ? AND id <= ?",
                (identity_key, up_to_id),
            )
