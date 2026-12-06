"""DeepSeek provider: request shape for API-key and account auth, provider switching,
and the DeepSeek account sign-in flow. Every HTTP call goes to a mock transport."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest

from app.assistant import deepseek_account as account_module
from app.assistant import provider as provider_module
from app.assistant.deepseek_account import DeepSeekAccountError, DeepSeekAccountLogin, pkce_pair
from app.assistant.engine import replay_messages
from app.assistant.provider import DeepSeekProvider, ProviderConfig, ProviderTurn
from app.models import AssistantMessageRecord
from app.repository.assistant import AssistantSettingsRepository

DEEPSEEK_REPLY = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "deepseek-v4-pro",
    "content": [
        {"type": "thinking", "thinking": "plan", "signature": "ds-sig"},
        {"type": "text", "text": "hello"},
    ],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 10, "output_tokens": 3},
}


def _deepseek(handler) -> DeepSeekProvider:
    return DeepSeekProvider(http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))


async def _complete(provider: DeepSeekProvider, config: ProviderConfig) -> ProviderTurn:
    return await provider.complete(
        config=config,
        system="sys",
        tools=[{"name": "t", "description": "d", "input_schema": {"type": "object"}}],
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
    )


@pytest.mark.asyncio
async def test_account_token_is_sent_in_its_own_header_and_nothing_else(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-never-leak")
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=DEEPSEEK_REPLY)

    turn = await _complete(
        _deepseek(handler),
        ProviderConfig(model="deepseek-v4-pro", effort="high", account_token="dsh-token"),
    )

    request = seen[0]
    assert str(request.url) == "https://api.deepseek.com/anthropic/v1/messages"
    assert request.headers["x-dsh-auth-token"] == "dsh-token"
    assert "authorization" not in request.headers
    assert "x-api-key" not in request.headers
    body = json.loads(request.content)
    assert body["model"] == "deepseek-v4-pro"
    assert body["system"] == "sys"
    for claude_only in ("output_config", "fallbacks", "cache_control", "betas"):
        assert claude_only not in body
    assert "anthropic-beta" not in request.headers
    assert turn.content[0] == {"type": "thinking", "thinking": "plan", "signature": "ds-sig"}


@pytest.mark.asyncio
async def test_api_key_never_falls_back_to_the_claude_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-never-leak")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds-env")
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=DEEPSEEK_REPLY)

    provider = _deepseek(handler)
    await _complete(provider, ProviderConfig(model="deepseek-flash", effort="medium"))
    assert seen[0].headers["authorization"] == "Bearer sk-ds-env"

    await _complete(provider, ProviderConfig(model="deepseek-flash", effort="medium", api_key="k2"))
    assert seen[1].headers["authorization"] == "Bearer k2"
    assert "sk-ant" not in str(seen[0].headers) + str(seen[1].headers)


@pytest.mark.asyncio
async def test_balance_and_auth_errors_read_well(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    def broke(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            402, json={"error": {"type": "payment_required", "message": "Insufficient Balance"}}
        )

    with pytest.raises(provider_module.AssistantProviderError, match="balance is used up"):
        await _complete(_deepseek(broke), ProviderConfig(model="m", effort="m", api_key="k"))

    def denied(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            401, json={"error": {"type": "authentication_error", "message": "bad"}}
        )

    with pytest.raises(provider_module.AssistantProviderError, match="sign in again"):
        await _complete(
            _deepseek(denied), ProviderConfig(model="m", effort="m", account_token="old")
        )

    with pytest.raises(provider_module.AssistantProviderError, match="not signed in"):
        await _complete(_deepseek(denied), ProviderConfig(model="m", effort="m"))


def test_switching_provider_drops_only_the_other_providers_thinking():
    thinking = {"type": "thinking", "thinking": "x", "signature": "s"}
    tool_use = {"type": "tool_use", "id": "t1", "name": "get_overview", "input": {}}
    history = [
        AssistantMessageRecord(
            id=1, role="user", content=[{"type": "text", "text": "hi"}], created_at=1
        ),
        AssistantMessageRecord(
            id=2, role="assistant", content=[thinking, tool_use], created_at=2, provider="claude"
        ),
        AssistantMessageRecord(
            id=3,
            role="user",
            content=[{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}],
            created_at=3,
        ),
        AssistantMessageRecord(
            id=4, role="assistant", content=[thinking], created_at=4, provider="deepseek"
        ),
    ]
    for_deepseek = replay_messages(history, "deepseek")
    assert for_deepseek[1]["content"] == [tool_use]
    assert for_deepseek[3]["content"] == [thinking]
    for_claude = replay_messages(history, "claude")
    assert for_claude[1]["content"] == [thinking, tool_use]
    assert for_claude[3]["content"] == [{"type": "text", "text": "(no output)"}]
    # The stored records are untouched.
    assert history[1].content == [thinking, tool_use]


@pytest.mark.asyncio
async def test_settings_report_deepseek_readiness(test_db, client, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    body = (await client.patch("/api/assistant/settings", json={"provider": "deepseek"})).json()
    assert body["provider"] == "deepseek"
    assert body["deepseek_auth"] == "account"
    assert body["deepseek_model"] == "deepseek-v4-pro"
    assert body["ready"] is False

    response = await client.patch(
        "/api/assistant/settings",
        json={"deepseek_auth": "api_key", "deepseek_api_key": " sk-ds-1 "},
    )
    body = response.json()
    assert body["deepseek_api_key_set"] is True
    assert body["ready"] is True
    assert "sk-ds-1" not in response.text
    assert (await AssistantSettingsRepository.get_raw())["deepseek_api_key"] == "sk-ds-1"


# -- account sign-in ------------------------------------------------------------


class FakePlatform:
    """platform.deepseek.com's dsh auth endpoints, recording each request."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, dict[str, Any], httpx.Headers]] = []
        self.challenge = ""

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        path = request.url.path
        self.requests.append((path, body, request.headers))

        def ok(biz: dict[str, Any]) -> httpx.Response:
            return httpx.Response(200, json={"code": 0, "data": {"biz_code": 0, "biz_data": biz}})

        if path == "/auth-api/v0/dsh/auth_init":
            self.challenge = body["code_challenge"]
            return ok(
                {
                    "authorize_url": "https://platform.deepseek.com/dsh/authorize?id=a1",
                    "authorize_id": "a1",
                    "expires_in": 300,
                }
            )
        if path == "/auth-api/v0/dsh/auth_exchange":
            import base64
            import hashlib

            digest = hashlib.sha256(body["code_verifier"].encode()).digest()
            expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if body["code"] != "good-code" or expected != self.challenge:
                return httpx.Response(
                    200, json={"code": 0, "data": {"biz_code": 1, "biz_msg": "bad code"}}
                )
            return ok(
                {
                    "token": "dsh-account-token",
                    "authorized_url": "https://platform.deepseek.com/dsh/authorized",
                    "user": {"email": "op@example.com", "id_profile": {"name": "Operator"}},
                }
            )
        if path in ("/auth-api/v0/dsh/auth_cancel", "/auth-api/v0/users/logout"):
            return ok({})
        return httpx.Response(404)


@pytest.fixture
def platform_login(monkeypatch):
    fake = FakePlatform()
    login = DeepSeekAccountLogin(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    )
    monkeypatch.setattr(account_module, "deepseek_login", login)
    monkeypatch.setattr("app.routers.assistant.deepseek_login", login)
    yield fake, login


def test_pkce_pair_is_s256_base64url():
    import base64
    import hashlib

    verifier, challenge = pkce_pair()
    assert len(verifier) == 43 and "=" not in verifier
    assert challenge == (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )


@pytest.mark.asyncio
async def test_sign_in_by_pasting_the_redirect_address(test_db, client, platform_login):
    fake, login = platform_login
    started = (await client.post("/api/assistant/deepseek/login", json={"locale": "fr-CA"})).json()
    assert started["status"] == "pending"
    assert started["authorize_url"].startswith("https://platform.deepseek.com/dsh/authorize")
    redirect_uri = started["redirect_uri"]
    assert redirect_uri.startswith("http://127.0.0.1:") and redirect_uri.endswith("/oauth/callback")
    path, init_body, headers = fake.requests[0]
    assert init_body["code_challenge_method"] == "S256"
    assert init_body["redirect_uri"] == redirect_uri
    assert init_body["login_source"] == "web"
    assert headers["x-client-version"] == account_module.CLIENT_VERSION
    assert headers["x-client-locale"] == "en_US"
    state = init_body["state"]

    wrong = await client.post(
        "/api/assistant/deepseek/login/complete",
        json={"callback_url": f"{redirect_uri}?code=good-code&state=someone-else"},
    )
    assert wrong.status_code == 400
    assert "different sign-in attempt" in wrong.json()["detail"]

    done = await client.post(
        "/api/assistant/deepseek/login/complete",
        json={"callback_url": f"{redirect_uri}?code=good-code&state={state}"},
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "signed_in"
    assert done.json()["account_label"] == "Operator"
    raw = await AssistantSettingsRepository.get_raw()
    assert raw["deepseek_account_token"] == "dsh-account-token"
    assert raw["deepseek_device_id"]
    exchange = next(body for p, body, _ in fake.requests if p.endswith("auth_exchange"))
    assert exchange["redirect_uri"] == redirect_uri
    assert exchange["device_id"] == raw["deepseek_device_id"]

    settings = await client.patch("/api/assistant/settings", json={"provider": "deepseek"})
    assert settings.json()["deepseek_account_signed_in"] is True
    assert settings.json()["ready"] is True
    assert "dsh-account-token" not in settings.text

    signed_out = (await client.post("/api/assistant/deepseek/logout")).json()
    assert signed_out["deepseek_account_signed_in"] is False
    logout = next(h for p, _, h in fake.requests if p.endswith("users/logout"))
    assert logout["x-dsh-auth-token"] == "dsh-account-token"
    assert (await AssistantSettingsRepository.get_raw())["deepseek_account_token"] == ""


@pytest.mark.asyncio
async def test_sign_in_completes_through_the_loopback_listener(test_db, platform_login):
    fake, login = platform_login
    attempt = await login.start("zh-CN")
    state = parse_qs(urlsplit(attempt.redirect_uri).query).get("state")  # none in the URI
    assert state is None
    async with httpx.AsyncClient(trust_env=False) as browser:
        response = await browser.get(
            attempt.redirect_uri, params={"code": "good-code", "state": attempt.state}
        )
    assert response.status_code == 302
    assert response.headers["location"] == (
        "https://platform.deepseek.com/dsh/authorized?login_source=web"
    )
    assert login.status()["status"] == "signed_in"
    raw = await AssistantSettingsRepository.get_raw()
    assert raw["deepseek_account_token"] == "dsh-account-token"
    assert raw["deepseek_auth"] == "account"


@pytest.mark.asyncio
async def test_failed_exchange_and_bad_paste_are_reported(test_db, platform_login):
    fake, login = platform_login
    with pytest.raises(DeepSeekAccountError, match="No sign-in is in progress"):
        await login.complete("http://127.0.0.1:1/oauth/callback?code=x&state=y")
    attempt = await login.start(None)
    with pytest.raises(DeepSeekAccountError, match="whole address"):
        await login.complete("http://127.0.0.1:1/oauth/callback")
    with pytest.raises(DeepSeekAccountError, match="bad code"):
        await login.complete(f"?code=wrong&state={attempt.state}")
    assert login.status()["status"] == "failed"
    assert (await AssistantSettingsRepository.get_raw())["deepseek_account_token"] == ""
    await login.cancel()
    assert login.status()["status"] == "idle"
