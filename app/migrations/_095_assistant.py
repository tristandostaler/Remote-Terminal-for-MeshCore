import logging

import aiosqlite

logger = logging.getLogger(__name__)


async def migrate(conn: aiosqlite.Connection) -> None:
    """AI assistant: provider settings, chat history and scheduled tasks.

    - ``assistant_settings`` is a singleton row (``id = 1``) holding the provider
      choice (Claude, DeepSeek or Gemini), each provider's credentials (write-only
      over the API: a Claude key; a DeepSeek key or DeepSeek account sign-in
      token; a Gemini key),
      models, effort and whether actions that change something need the
      operator's approval.
    - ``assistant_conversations`` / ``assistant_messages`` keep every chat in the
      provider's own message format, appended to and never edited, so a
      conversation can be replayed to the model exactly as it was produced.
      ``provider`` records which provider wrote an assistant turn, because
      thinking blocks are only valid when replayed to the provider that made them.
    - ``assistant_tasks`` are one-shot or cron-scheduled jobs: either a plain
      message send (no AI call at fire time) or a prompt the assistant runs
      unattended in a fresh conversation.
    """
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            provider TEXT NOT NULL DEFAULT 'claude',
            api_key TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT 'claude-opus-5-5',
            effort TEXT NOT NULL DEFAULT 'medium',
            require_approval INTEGER NOT NULL DEFAULT 1,
            max_tool_rounds INTEGER NOT NULL DEFAULT 25,
            custom_instructions TEXT NOT NULL DEFAULT '',
            deepseek_model TEXT NOT NULL DEFAULT 'deepseek-v4-pro',
            deepseek_auth TEXT NOT NULL DEFAULT 'account',
            deepseek_api_key TEXT NOT NULL DEFAULT '',
            deepseek_account_token TEXT NOT NULL DEFAULT '',
            deepseek_account_label TEXT NOT NULL DEFAULT '',
            deepseek_device_id TEXT NOT NULL DEFAULT '',
            gemini_model TEXT NOT NULL DEFAULT 'gemini-3.8-flash',
            gemini_api_key TEXT NOT NULL DEFAULT ''
        )
        """
    )
    await conn.execute("INSERT OR IGNORE INTO assistant_settings (id) VALUES (1)")
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_conversations (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            origin TEXT NOT NULL DEFAULT 'chat',
            task_id TEXT,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        )
        """
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            provider TEXT,
            created_at INTEGER NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES assistant_conversations(id)
                ON DELETE CASCADE
        )
        """
    )
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_assistant_messages_conversation "
        "ON assistant_messages(conversation_id, id)"
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_tasks (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            cron TEXT,
            run_at INTEGER,
            timezone TEXT NOT NULL DEFAULT 'UTC',
            target_type TEXT,
            target_key TEXT,
            text TEXT,
            prompt TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            next_run_at INTEGER,
            last_run_at INTEGER,
            last_result TEXT,
            last_conversation_id TEXT,
            created_at INTEGER NOT NULL
        )
        """
    )
    await conn.commit()
