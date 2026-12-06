"""Assistant chat actions: retry, regenerate, edit, stop and rename.

The provider is a scripted fake (see ``tests/test_assistant.py``).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.assistant import provider as provider_module
from app.assistant.engine import STOP_PROVIDER, STOPPED_RESULT, assistant_engine
from app.assistant.provider import AssistantProviderError, ProviderTurn
from app.repository import assistant as assistant_repo
from tests.test_assistant import FakeProvider, text_turn, tool_turn


class ScriptedProvider(FakeProvider):
    """Turns may be ProviderTurn, an exception to raise, or an async callable."""

    async def complete(self, *, config, system, tools, messages):
        self.requests.append({"system": system, "tools": tools, "messages": messages})
        step = self.turns.pop(0)
        if isinstance(step, Exception):
            raise step
        if callable(step):
            return await step()
        return step


@pytest.fixture
def scripted(monkeypatch):
    def install(turns: list[Any]) -> ScriptedProvider:
        fake = ScriptedProvider(turns)
        monkeypatch.setitem(provider_module._PROVIDERS, "claude", fake)
        return fake

    return install


async def _new(client) -> str:
    return (await client.post("/api/assistant/conversations", json={})).json()["id"]


async def _send(client, cid: str, text: str):
    return await client.post(
        f"/api/assistant/conversations/{cid}/messages", json={"text": text, "timezone": "UTC"}
    )


def _texts(body: dict[str, Any]) -> list[tuple[str, str]]:
    out = []
    for message in body["messages"]:
        for block in message["content"]:
            if block.get("type") == "text" and not block["text"].startswith("<context>"):
                out.append((message["role"], block["text"]))
    return out


async def _row_count(cid: str) -> int:
    async with assistant_repo.db.readonly() as conn:
        async with conn.execute(
            "SELECT COUNT(*) FROM assistant_messages WHERE conversation_id = ?", (cid,)
        ) as cursor:
            row = await cursor.fetchone()
    return row[0]


@pytest.mark.asyncio
async def test_retry_after_a_failed_answer_does_not_repeat_the_message(test_db, client, scripted):
    scripted([AssistantProviderError("overloaded"), text_turn("Here you go.")])
    cid = await _new(client)
    failed = await _send(client, cid, "summarize Public")
    assert failed.status_code == 502

    body = (await client.get(f"/api/assistant/conversations/{cid}")).json()
    assert body["can_continue"] is True

    retried = await client.post(f"/api/assistant/conversations/{cid}/retry", json={})
    assert retried.status_code == 200
    body = retried.json()
    assert _texts(body) == [("user", "summarize Public"), ("assistant", "Here you go.")]
    assert body["can_continue"] is False

    again = await client.post(f"/api/assistant/conversations/{cid}/retry", json={})
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_regenerate_replaces_the_answer_and_keeps_the_rows(test_db, client, scripted):
    fake = scripted([text_turn("First."), text_turn("Second.")])
    cid = await _new(client)
    await _send(client, cid, "hello")

    response = await client.post(f"/api/assistant/conversations/{cid}/regenerate", json={})
    assert response.status_code == 200
    assert _texts(response.json()) == [("user", "hello"), ("assistant", "Second.")]
    # The second request saw only the operator's message, not the replaced answer.
    assert [m["role"] for m in fake.requests[1]["messages"]] == ["user"]
    assert await _row_count(cid) == 3  # superseded, not deleted


@pytest.mark.asyncio
async def test_edit_replaces_the_message_and_everything_after_it(test_db, client, scripted):
    scripted([text_turn("A1"), text_turn("B1"), text_turn("C1")])
    cid = await _new(client)
    await _send(client, cid, "first question")
    body = (await _send(client, cid, "second question")).json()
    first_id = body["messages"][0]["id"]
    assistant_id = body["messages"][1]["id"]

    refused = await client.patch(
        f"/api/assistant/conversations/{cid}/messages/{assistant_id}", json={"text": "x"}
    )
    assert refused.status_code == 409

    edited = await client.patch(
        f"/api/assistant/conversations/{cid}/messages/{first_id}",
        json={"text": "better question", "timezone": "UTC"},
    )
    assert edited.status_code == 200
    body = edited.json()
    assert _texts(body) == [("user", "better question"), ("assistant", "C1")]
    assert body["title"] == "better question"


@pytest.mark.asyncio
async def test_stop_cancels_the_call_in_flight(test_db, client, scripted):
    started = asyncio.Event()

    async def slow() -> ProviderTurn:
        started.set()
        await asyncio.sleep(30)
        return text_turn("too late")

    fake = scripted([slow, text_turn("Next answer.")])
    cid = await _new(client)
    assert (await client.post(f"/api/assistant/conversations/{cid}/stop")).status_code == 409

    sending = asyncio.create_task(_send(client, cid, "long job"))
    await asyncio.wait_for(started.wait(), 5)
    stopped = await client.post(f"/api/assistant/conversations/{cid}/stop")
    assert stopped.status_code == 200
    response = await asyncio.wait_for(sending, 5)
    assert response.status_code == 200

    body = response.json()
    assert body["busy"] is False
    assert body["can_continue"] is False
    assert body["messages"][-1]["provider"] == STOP_PROVIDER
    assert _texts(body)[-1] == ("assistant", "_Stopped._")

    # The next message works and the history still alternates.
    body = (await _send(client, cid, "something else")).json()
    assert _texts(body)[-1] == ("assistant", "Next answer.")
    assert [m["role"] for m in fake.requests[1]["messages"]] == ["user", "assistant", "user"]


@pytest.mark.asyncio
async def test_stop_before_tools_run_answers_them_as_not_run(test_db, client, scripted):
    cid = await _new(client)

    async def asks_for_a_tool_then_stop() -> ProviderTurn:
        assistant_engine._stop_requested.add(cid)  # as if stop arrived with the reply
        return tool_turn("list_channels", {})

    scripted([asks_for_a_tool_then_stop])
    body = (await _send(client, cid, "list channels")).json()
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    result = body["messages"][2]["content"][0]
    assert result["type"] == "tool_result"
    assert result["content"] == STOPPED_RESULT
    assert body["pending_tool_calls"] == []


@pytest.mark.asyncio
async def test_rename(test_db, client):
    cid = await _new(client)
    response = await client.patch(
        f"/api/assistant/conversations/{cid}", json={"title": "  Net   prep "}
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Net prep"
    missing = await client.patch("/api/assistant/conversations/nope", json={"title": "x"})
    assert missing.status_code == 404
