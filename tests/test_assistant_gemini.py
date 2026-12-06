"""Google Gemini provider: request translation, thought-signature round trip through
the engine, errors, settings, and switching providers. HTTP goes to a mock transport."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.assistant import gemini
from app.assistant import provider as provider_module
from app.assistant.engine import assistant_engine, replay_messages
from app.assistant.provider import AssistantProviderError, GeminiProvider, ProviderConfig
from app.models import AssistantMessageRecord
from app.repository.assistant import AssistantConversationRepository


def _gemini(handler) -> GeminiProvider:
    return GeminiProvider(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def _reply(parts: list[dict[str, Any]], finish: str = "STOP") -> dict[str, Any]:
    return {
        "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4},
        "modelVersion": "gemini-3.8-flash",
    }


def test_translation_round_trip_keeps_signatures_and_call_ids():
    parts = [
        {"text": "Let me look.", "thoughtSignature": "sig-text"},
        {
            "functionCall": {"id": "fc-1", "name": "read_messages", "args": {"hours": 24}},
            "thoughtSignature": "sig-call",
        },
        {"thought": True, "text": "private", "thoughtSignature": "sig-thought"},
    ]
    blocks = gemini.parts_to_blocks(parts)
    assert blocks[0] == {
        "type": "text",
        "text": "Let me look.",
        "gemini": {"thought_signature": "sig-text"},
    }
    assert blocks[1]["type"] == "tool_use"
    assert blocks[1]["id"] == "fc-1"
    assert blocks[1]["input"] == {"hours": 24}
    assert blocks[1]["gemini"] == {"thought_signature": "sig-call", "call_id": "fc-1"}
    assert blocks[2] == {"type": "gemini_part", "part": parts[2]}

    contents = gemini.to_contents(
        [
            {"role": "user", "content": [{"type": "text", "text": "hi"}]},
            {"role": "assistant", "content": blocks},
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "fc-1", "content": "3 messages"},
                    {"type": "text", "text": "thanks"},
                ],
            },
        ]
    )
    assert contents[0] == {"role": "user", "parts": [{"text": "hi"}]}
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"] == parts  # byte-for-byte what Gemini sent
    assert contents[2]["parts"][0] == {
        "functionResponse": {
            "name": "read_messages",
            "response": {"result": "3 messages"},
            "id": "fc-1",
        }
    }
    assert contents[2]["parts"][1] == {"text": "thanks"}


def test_call_without_id_gets_a_portable_id_and_none_is_echoed():
    blocks = gemini.parts_to_blocks([{"functionCall": {"name": "get_overview", "args": {}}}])
    assert blocks[0]["id"].startswith("call_")
    assert "gemini" not in blocks[0]
    contents = gemini.to_contents(
        [
            {"role": "assistant", "content": blocks},
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": blocks[0]["id"],
                        "content": "boom",
                        "is_error": True,
                    }
                ],
            },
        ]
    )
    assert contents[0]["parts"] == [{"functionCall": {"name": "get_overview", "args": {}}}]
    assert contents[1]["parts"] == [
        {"functionResponse": {"name": "get_overview", "response": {"error": "boom"}}}
    ]


@pytest.mark.asyncio
async def test_request_shape(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_reply([{"text": "hello"}]))

    turn = await _gemini(handler).complete(
        config=ProviderConfig(model="gemini-3.8-flash", effort="max", api_key="AIza-test"),
        system="sys",
        tools=[{"name": "t", "description": "d", "input_schema": {"type": "object"}}],
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
    )
    request = seen[0]
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    )
    assert request.headers["x-goog-api-key"] == "AIza-test"
    assert "key=" not in str(request.url)
    body = json.loads(request.content)
    assert body["systemInstruction"] == {"parts": [{"text": "sys"}]}
    assert body["tools"] == [
        {
            "functionDeclarations": [
                {"name": "t", "description": "d", "parametersJsonSchema": {"type": "object"}}
            ]
        }
    ]
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "HIGH"}
    assert turn.stop_reason == "end_turn"
    assert turn.content == [{"type": "text", "text": "hello"}]
    assert turn.usage == {"input_tokens": 12, "output_tokens": 4}


@pytest.mark.asyncio
async def test_errors_read_well(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    config = ProviderConfig(model="gemini-3.8-flash", effort="medium", api_key="k")

    def quota(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}
            },
        )

    with pytest.raises(AssistantProviderError, match="quota for this key is used up"):
        await _gemini(quota).complete(config=config, system="s", tools=[], messages=[])

    def blocked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})

    with pytest.raises(AssistantProviderError, match="SAFETY"):
        await _gemini(blocked).complete(config=config, system="s", tools=[], messages=[])

    with pytest.raises(AssistantProviderError, match="aistudio.google.com"):
        await _gemini(blocked).complete(
            config=ProviderConfig(model="m", effort="medium"), system="s", tools=[], messages=[]
        )


@pytest.mark.asyncio
async def test_tool_loop_echoes_the_thought_signature(test_db, client, monkeypatch):
    """A read tool runs without approval and the next request carries the signature back."""
    requests: list[dict[str, Any]] = []
    replies = [
        _reply(
            [
                {
                    "functionCall": {"id": "fc-9", "name": "get_overview", "args": {}},
                    "thoughtSignature": "sig-9",
                }
            ]
        ),
        _reply([{"text": "All quiet.", "thoughtSignature": "sig-10"}]),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=replies.pop(0))

    monkeypatch.setitem(provider_module._PROVIDERS, "gemini", _gemini(handler))
    await client.patch(
        "/api/assistant/settings", json={"provider": "gemini", "gemini_api_key": "AIza-1"}
    )
    conversation = (await client.post("/api/assistant/conversations", json={})).json()
    response = await client.post(
        f"/api/assistant/conversations/{conversation['id']}/messages",
        json={"text": "how is the mesh?", "timezone": "UTC"},
    )
    assert response.status_code == 200, response.text

    second = requests[1]["contents"]
    assert second[1] == {
        "role": "model",
        "parts": [
            {
                "functionCall": {"id": "fc-9", "name": "get_overview", "args": {}},
                "thoughtSignature": "sig-9",
            }
        ],
    }
    assert second[2]["parts"][0]["functionResponse"]["id"] == "fc-9"
    assert second[2]["parts"][0]["functionResponse"]["name"] == "get_overview"
    messages = await AssistantConversationRepository.get_messages(conversation["id"])
    assert messages[-1].provider == "gemini"
    assert messages[-1].content[0]["text"] == "All quiet."
    assert not assistant_engine.is_busy(conversation["id"])


def test_switching_away_from_gemini_sends_portable_blocks():
    history = [
        AssistantMessageRecord(
            id=1,
            role="assistant",
            provider="gemini",
            created_at=1,
            content=[
                {"type": "text", "text": "", "gemini": {"thought_signature": "s"}},
                {"type": "text", "text": "hi", "gemini": {"thought_signature": "s2"}},
                {"type": "gemini_part", "part": {"thought": True, "text": "x"}},
                {
                    "type": "tool_use",
                    "id": "fc-1",
                    "name": "get_overview",
                    "input": {},
                    "gemini": {"call_id": "fc-1"},
                },
            ],
        )
    ]
    assert replay_messages(history, "claude")[0]["content"] == [
        {"type": "text", "text": "hi"},
        {"type": "tool_use", "id": "fc-1", "name": "get_overview", "input": {}},
    ]
    assert replay_messages(history, "gemini")[0]["content"] == history[0].content


@pytest.mark.asyncio
async def test_settings_report_gemini_readiness(test_db, client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    body = (await client.patch("/api/assistant/settings", json={"provider": "gemini"})).json()
    assert body["gemini_model"] == "gemini-3.8-flash"
    assert body["ready"] is False
    monkeypatch.setenv("GOOGLE_API_KEY", "AIza-env")
    body = (await client.get("/api/assistant/settings")).json()
    assert body["gemini_api_key_from_env"] is True
    assert body["ready"] is True
    response = await client.patch("/api/assistant/settings", json={"gemini_api_key": " AIza-2 "})
    assert response.json()["gemini_api_key_set"] is True
    assert "AIza-2" not in response.text
