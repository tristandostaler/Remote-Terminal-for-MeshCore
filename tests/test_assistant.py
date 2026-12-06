"""AI assistant: settings, the tool loop with approval, tools, scheduled tasks.

The provider is replaced by a scripted fake, so nothing here calls Claude.
"""

from __future__ import annotations

import time
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.assistant import provider as provider_module
from app.assistant import tools as tools_module
from app.assistant.provider import ProviderTurn
from app.assistant.tasks import TaskValidationError, compute_next_run, create_task, task_scheduler
from app.assistant.tools import ToolContext, execute_tool
from app.repository import ChannelRepository, MessageRepository
from app.repository.assistant import AssistantConversationRepository, AssistantTaskRepository

PUBLIC_KEY = "8B3387E9C5CDEA6AC9E5EDBAA115CD72"


class FakeProvider:
    """Returns scripted turns and records every request it received."""

    def __init__(self, turns: list[ProviderTurn]):
        self.turns = list(turns)
        self.requests: list[dict[str, Any]] = []

    async def complete(self, *, config, system, tools, messages):
        self.requests.append({"system": system, "tools": tools, "messages": messages})
        return self.turns.pop(0)


def text_turn(text: str) -> ProviderTurn:
    return ProviderTurn(content=[{"type": "text", "text": text}], stop_reason="end_turn", model="m")


def tool_turn(name: str, tool_input: dict, tool_id: str = "toolu_1") -> ProviderTurn:
    return ProviderTurn(
        content=[
            {"type": "thinking", "thinking": "", "signature": "sig-abc"},
            {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input},
        ],
        stop_reason="tool_use",
        model="m",
    )


@pytest.fixture
def fake_provider(monkeypatch):
    def install(turns: list[ProviderTurn]) -> FakeProvider:
        fake = FakeProvider(turns)
        monkeypatch.setitem(provider_module._PROVIDERS, "claude", fake)
        return fake

    return install


@pytest.fixture
def sent(monkeypatch):
    """Capture radio sends instead of transmitting."""
    calls: list[tuple[str, str]] = []

    async def fake_channel(key: str, text: str) -> str:
        calls.append((key, text))
        return "Sent."

    monkeypatch.setattr(tools_module, "send_channel_text", fake_channel)
    return calls


@pytest.mark.asyncio
async def test_settings_never_return_the_api_key(test_db, client):
    response = await client.patch("/api/assistant/settings", json={"api_key": "sk-secret"})
    assert response.status_code == 200
    body = response.json()
    assert body["api_key_set"] is True
    assert "sk-secret" not in response.text
    assert body["model"] == "claude-opus-5-5"
    assert body["require_approval"] is True

    cleared = await client.patch("/api/assistant/settings", json={"api_key": ""})
    assert cleared.json()["api_key_set"] is False


@pytest.mark.asyncio
async def test_read_tools_run_without_approval_and_history_replays_verbatim(
    test_db, client, fake_provider
):
    fake = fake_provider([tool_turn("list_channels", {}), text_turn("You have one channel.")])
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    conversation = (await client.post("/api/assistant/conversations", json={})).json()

    response = await client.post(
        f"/api/assistant/conversations/{conversation['id']}/messages",
        json={"text": "Which channels do I have?", "timezone": "America/Toronto"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Which channels do I have?"
    assert body["pending_tool_calls"] == []
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    tool_result = body["messages"][2]["content"][0]
    assert tool_result["type"] == "tool_result"
    assert "Public" in tool_result["content"]

    # The first user turn carries the context block with the operator's zone.
    first_user = body["messages"][0]["content"]
    assert first_user[0]["text"].startswith("<context>")
    assert "America/Toronto" in first_user[0]["text"]

    # The second request replays the model's first turn exactly, thinking block included.
    second = fake.requests[1]["messages"]
    assert second[1] == {"role": "assistant", "content": tool_turn("list_channels", {}).content}


@pytest.mark.asyncio
async def test_changing_tool_waits_for_approval_then_runs(test_db, client, fake_provider, sent):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    fake_provider(
        [
            tool_turn("send_channel_message", {"channel": "Public", "text": "hello mesh"}),
            text_turn("Sent it."),
        ]
    )
    conversation = (await client.post("/api/assistant/conversations", json={})).json()
    url = f"/api/assistant/conversations/{conversation['id']}"

    paused = (await client.post(f"{url}/messages", json={"text": "say hello on Public"})).json()
    assert sent == []
    [pending] = paused["pending_tool_calls"]
    assert pending["needs_approval"] is True
    assert pending["summary"] == "Send on Public: “hello mesh”"

    done = (await client.post(f"{url}/approval", json={"approve": True})).json()
    assert sent == [(PUBLIC_KEY, "hello mesh")]
    assert done["pending_tool_calls"] == []
    assert done["messages"][-1]["content"][0]["text"] == "Sent it."


@pytest.mark.asyncio
async def test_declined_tool_never_runs(test_db, client, fake_provider, sent):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    fake = fake_provider(
        [
            tool_turn("send_channel_message", {"channel": "Public", "text": "spam"}),
            text_turn("Okay, not sending."),
        ]
    )
    conversation = (await client.post("/api/assistant/conversations", json={})).json()
    url = f"/api/assistant/conversations/{conversation['id']}"
    await client.post(f"{url}/messages", json={"text": "send spam"})

    await client.post(f"{url}/approval", json={"approve": False})
    assert sent == []
    result = fake.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True
    assert "declined" in result["content"]


@pytest.mark.asyncio
async def test_new_message_while_pending_answers_the_pending_call(
    test_db, client, fake_provider, sent
):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    fake = fake_provider(
        [
            tool_turn("send_channel_message", {"channel": "Public", "text": "x"}),
            text_turn("Understood."),
        ]
    )
    conversation = (await client.post("/api/assistant/conversations", json={})).json()
    url = f"/api/assistant/conversations/{conversation['id']}"
    await client.post(f"{url}/messages", json={"text": "send x"})
    await client.post(f"{url}/messages", json={"text": "actually never mind"})

    assert sent == []
    last_user = fake.requests[1]["messages"][-1]
    assert last_user["role"] == "user"
    assert last_user["content"][0]["type"] == "tool_result"
    assert last_user["content"][0]["tool_use_id"] == "toolu_1"
    assert last_user["content"][-1] == {"type": "text", "text": "actually never mind"}


@pytest.mark.asyncio
async def test_approval_not_required_runs_changing_tools(test_db, client, fake_provider, sent):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    await client.patch("/api/assistant/settings", json={"require_approval": False})
    fake_provider(
        [tool_turn("send_channel_message", {"channel": "#public", "text": "hi"}), text_turn("ok")]
    )
    conversation = (await client.post("/api/assistant/conversations", json={})).json()
    await client.post(
        f"/api/assistant/conversations/{conversation['id']}/messages", json={"text": "say hi"}
    )
    assert sent == [(PUBLIC_KEY, "hi")]


@pytest.mark.asyncio
async def test_provider_error_is_a_502_with_the_reason(test_db, client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    conversation = (await client.post("/api/assistant/conversations", json={})).json()
    response = await client.post(
        f"/api/assistant/conversations/{conversation['id']}/messages", json={"text": "hi"}
    )
    assert response.status_code == 502
    assert "API key" in response.json()["detail"]


@pytest.mark.asyncio
async def test_read_messages_filters_by_time_and_conversation(test_db):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    other = "AA" * 16
    await ChannelRepository.upsert(key=other, name="#other")
    now = int(time.time())
    await MessageRepository.create("CHAN", "Alice: old news", now - 3 * 86400, PUBLIC_KEY, 1)
    await MessageRepository.create("CHAN", "Bob: fresh news", now - 600, PUBLIC_KEY, 2)
    await MessageRepository.create("CHAN", "Carol: elsewhere", now - 600, other, 3)

    ctx = ToolContext(timezone=ZoneInfo("UTC"))
    text, is_error = await execute_tool(ctx, "read_messages", {"conversation": "public"})
    assert not is_error
    assert "Bob: fresh news" in text
    assert "old news" not in text
    assert "elsewhere" not in text
    assert text.startswith("1 message(s) in Public")

    text, _ = await execute_tool(ctx, "read_messages", {"hours": 24 * 7})
    assert "old news" in text and "elsewhere" in text


@pytest.mark.asyncio
async def test_unknown_channel_is_a_tool_error_listing_known_ones(test_db):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    ctx = ToolContext(timezone=ZoneInfo("UTC"))
    text, is_error = await execute_tool(
        ctx, "send_channel_message", {"channel": "nope", "text": "x"}
    )
    assert is_error
    assert "Public" in text


def test_call_api_classifies_reads_and_blocks_its_own_endpoints():
    tool = tools_module.TOOLS_BY_NAME["call_api"]
    assert tool.changes_something({"method": "GET", "path": "/api/health"}) is False
    assert tool.changes_something({"method": "post", "path": "/api/radio/advertise"}) is True
    assert tools_module._api_blocked("/api/assistant/settings")
    assert tools_module._api_blocked("/api/radio/private-key")
    assert not tools_module._api_blocked("/api/statistics")


@pytest.mark.asyncio
async def test_call_api_reads_this_server(test_db):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    ctx = ToolContext(timezone=ZoneInfo("UTC"))
    text, is_error = await execute_tool(ctx, "call_api", {"method": "GET", "path": "/api/channels"})
    assert not is_error
    assert text.startswith("HTTP 200") and "Public" in text
    text, is_error = await execute_tool(
        ctx, "call_api", {"method": "GET", "path": "/api/assistant/settings"}
    )
    assert is_error


def test_cron_next_run_uses_the_task_time_zone():
    # 2026-01-05 12:00 UTC is 07:00 in Toronto; "0 8 * * *" there is 13:00 UTC.
    after = 1767614400
    nxt = compute_next_run({"cron": "0 8 * * *", "timezone": "America/Toronto"}, after=after)
    assert nxt == after + 3600


@pytest.mark.asyncio
async def test_task_validation(test_db):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    with pytest.raises(TaskValidationError):
        await create_task(name="x", kind="prompt", prompt="hi")  # no schedule
    with pytest.raises(TaskValidationError):
        await create_task(name="x", kind="prompt", prompt="hi", cron="0 8 * * *", run_at=1)
    with pytest.raises(TaskValidationError):
        await create_task(name="x", kind="message", cron="nonsense", text="hi")
    with pytest.raises(TaskValidationError):
        await create_task(
            name="x",
            kind="message",
            run_at=int(time.time()) + 60,
            target_type="channel",
            target_key="00" * 16,
            text="hi",
        )


@pytest.mark.asyncio
async def test_one_shot_message_task_fires_once_and_disables(test_db, sent):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    now = int(time.time())
    task = await create_task(
        name="reminder",
        kind="message",
        run_at=now + 120,
        target_type="channel",
        target_key=PUBLIC_KEY.lower(),
        text="net in 5 min",
    )
    assert task.next_run_at == now + 120
    assert task.target_key == PUBLIC_KEY

    await task_scheduler.tick(now=now + 60)
    assert sent == []
    await task_scheduler.tick(now=now + 121)
    for _ in range(20):
        updated = await AssistantTaskRepository.get(task.id)
        if updated and updated.last_result:
            break
        import asyncio

        await asyncio.sleep(0.01)
    assert sent == [(PUBLIC_KEY, "net in 5 min")]
    assert updated is not None
    assert updated.enabled is False and updated.next_run_at is None
    assert updated.last_result == "Sent."

    await task_scheduler.tick(now=now + 300)
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_prompt_task_runs_unattended_in_its_own_conversation(test_db, fake_provider, sent):
    await ChannelRepository.upsert(key=PUBLIC_KEY, name="Public")
    fake_provider(
        [
            tool_turn("send_channel_message", {"channel": "Public", "text": "daily summary"}),
            text_turn("Posted the summary."),
        ]
    )
    task = await create_task(
        name="daily", kind="prompt", cron="0 8 * * *", timezone="UTC", prompt="summarise Public"
    )
    from app.assistant.tasks import run_task

    result = await run_task(task)
    assert result == "Done: Posted the summary."
    assert sent == [(PUBLIC_KEY, "daily summary")]  # no approval for unattended runs
    stored = await AssistantTaskRepository.get(task.id)
    assert stored is not None and stored.last_conversation_id
    conversation = await AssistantConversationRepository.get(stored.last_conversation_id)
    assert conversation is not None and conversation.origin == "task"
