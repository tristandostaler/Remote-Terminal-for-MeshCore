"""Assistant tools that answer questions directly: bot usage, bot detail, API discovery,
and the node identity carried in the context block."""

from __future__ import annotations

import time
from zoneinfo import ZoneInfo

import pytest

from app.assistant import engine as engine_module
from app.assistant.tools import ToolContext, execute_tool
from app.repository.bots import BotRepository, BotRunRepository

LISTENER_CODE = """
from remoteterm import bot

@bot.on_message()
async def log_it(ctx, msg):
    pass
"""

COMMAND_CODE = """
from remoteterm import bot

@bot.on_keyword("ping")
async def ping(ctx, msg):
    await ctx.reply("pong")
"""

CTX = ToolContext(timezone=ZoneInfo("UTC"))


async def _run(bot_id: str, trigger: str, *, sender: str = "Alice", replies: int = 0, **extra):
    await BotRunRepository.record(
        bot_id=bot_id,
        started_at=extra.pop("started_at", int(time.time()) - 60),
        duration_ms=20,
        trigger=trigger,
        sender_name=sender,
        sender_key=None,
        channel_key="A" * 32,
        channel_name="Public",
        is_dm=False,
        result=extra.pop("result", "replied" if replies else "ok"),
        replies=replies,
        error=None,
        test_run=extra.pop("test_run", False),
    )


@pytest.mark.asyncio
async def test_bot_stats_separate_commands_from_passive_runs(test_db):
    listener = await BotRepository.create(name="tool-mailbox", code=LISTENER_CODE, enabled=True)
    pinger = await BotRepository.create(name="tool-pinger", code=COMMAND_CODE, enabled=True)
    idle = await BotRepository.create(name="tool-idle", code=COMMAND_CODE, enabled=True)
    for _ in range(30):
        await _run(listener.id, "message")
    await _run(pinger.id, "kw ping", sender="Alice", replies=1)
    await _run(pinger.id, "kw ping", sender="Bob", replies=1)
    await _run(pinger.id, "kw ping", sender="Bob", replies=1, result="error")
    await _run(pinger.id, "kw ping", sender="Zed", test_run=True)
    await _run(pinger.id, "kw ping", sender="Old", started_at=int(time.time()) - 2 * 86400)

    per_bot = await BotRunRepository.per_bot(86400)
    rows = {b["name"]: b for b in per_bot["bots"]}
    assert rows["tool-pinger"]["commands"] == 3
    assert rows["tool-pinger"]["command_users"] == 2
    assert rows["tool-pinger"]["errors"] == 1
    assert rows["tool-mailbox"]["passive"] == 30 and rows["tool-mailbox"]["commands"] == 0
    # Ranked by use, not by how often a bot fired.
    assert per_bot["bots"][0]["name"] == "tool-pinger"

    text, is_error = await execute_tool(CTX, "get_bot_stats", {"window": "24h"})
    assert not is_error
    assert text.startswith("Bot activity over the last 24h (since ")
    assert "commands 3 by 2 user(s) | passive 0" in text
    assert "commands 0 by 0 user(s) | passive 30" in text
    assert f"tool-idle (id {idle.id})" in text.split("Enabled with no runs in the window:")[1]
    # The run two days ago only shows in the wider window.
    text, _ = await execute_tool(CTX, "get_bot_stats", {"window": "7d"})
    assert "commands 4 by 3 user(s)" in text

    _, is_error = await execute_tool(CTX, "get_bot_stats", {"window": "1y"})
    assert is_error


@pytest.mark.asyncio
async def test_list_bots_shows_what_triggers_each_bot(test_db):
    await BotRepository.create(name="tool-mailbox", code=LISTENER_CODE)
    await BotRepository.create(name="tool-pinger", code=COMMAND_CODE)
    text, is_error = await execute_tool(CTX, "list_bots", {})
    assert not is_error
    lines = {line.split(" | ")[1]: line for line in text.splitlines()[1:]}
    assert "every in-scope message (passive)" in lines["tool-mailbox"]
    assert "commands !ping" in lines["tool-pinger"]
    assert "runs_24h 0" in lines["tool-pinger"]


@pytest.mark.asyncio
async def test_get_bot_by_name_with_runs_and_optional_code(test_db):
    pinger = await BotRepository.create(name="tool-pinger", code=COMMAND_CODE)
    await BotRepository.create(name="tool-pinger-two", code=COMMAND_CODE)
    await _run(pinger.id, "kw ping", replies=1)

    text, is_error = await execute_tool(CTX, "get_bot", {"bot": "Tool-Pinger"})
    assert not is_error
    assert pinger.id in text and "kw ping by Alice in Public" in text
    assert "on_keyword" not in text  # code only on request
    text, _ = await execute_tool(CTX, "get_bot", {"bot": pinger.id, "include_code": True})
    assert "on_keyword" in text

    text, is_error = await execute_tool(CTX, "get_bot", {"bot": "tool-ping"})
    assert is_error and "several bots" in text
    _, is_error = await execute_tool(CTX, "get_bot", {"bot": "nothing-like-it"})
    assert is_error


@pytest.mark.asyncio
async def test_list_api_endpoints_groups_by_area_and_filters_on_it(test_db):
    text, is_error = await execute_tool(CTX, "list_api_endpoints", {"filter": "bots"})
    assert not is_error
    assert "## bots" in text
    assert "GET /api/bots/stats" in text
    assert "/api/statistics" not in text
    everything, _ = await execute_tool(CTX, "list_api_endpoints", {})
    assert "/api/assistant" not in everything
    _, is_error = await execute_tool(CTX, "list_api_endpoints", {"filter": "zzz-none"})
    assert not is_error


def test_context_block_names_this_node(monkeypatch):
    class FakeMeshCore:
        self_info = {"name": "Base Station", "public_key": "ab" * 32}

    from app.services.radio_runtime import radio_runtime

    monkeypatch.setattr(type(radio_runtime.manager), "meshcore", FakeMeshCore(), raising=False)
    block = engine_module._context_block(ZoneInfo("UTC"))
    assert "This node: Base Station, public key abababababababab." in block["text"]
    assert block["text"].startswith(engine_module.CONTEXT_PREFIX)


@pytest.mark.asyncio
async def test_bot_stats_say_when_the_window_is_partial(test_db, monkeypatch):
    pinger = await BotRepository.create(name="tool-pinger", code=COMMAND_CODE)
    await _run(pinger.id, "kw ping", replies=1)
    text, _ = await execute_tool(CTX, "get_bot_stats", {"window": "7d"})
    assert "window is partial" not in text

    monkeypatch.setattr(BotRunRepository, "MAX_RUNS_KEPT", 1)
    text, _ = await execute_tool(CTX, "get_bot_stats", {"window": "7d"})
    assert "window is partial" in text


@pytest.mark.asyncio
async def test_changing_tool_tells_open_browsers_to_refetch(test_db, monkeypatch):
    """Endpoints like mark-all-read broadcast nothing; the browser that called them
    updates itself. When the assistant is the caller, the UI must still refresh."""
    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        "app.websocket.broadcast_event",
        lambda event_type, data, realtime=True: sent.append((event_type, data)),
    )

    _, is_error = await execute_tool(
        CTX, "call_api", {"method": "POST", "path": "/api/read-state/mark-all-read"}
    )
    assert not is_error
    assert sent == [("data_changed", {"source": "assistant", "tool": "call_api"})]

    # Reads and failures change nothing, so they announce nothing.
    sent.clear()
    await execute_tool(CTX, "call_api", {"method": "GET", "path": "/api/read-state/unreads"})
    await execute_tool(CTX, "call_api", {"method": "POST", "path": "/api/no-such-endpoint"})
    assert sent == []
