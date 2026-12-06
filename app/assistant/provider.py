"""AI provider seam for the assistant: Claude, DeepSeek and Google Gemini.

A provider takes a system prompt, tool definitions and the stored conversation
(Anthropic Messages format, which is also the storage format) and returns one
model turn as plain JSON-able content blocks. The engine stores those blocks
verbatim and replays them unchanged on the next request: current Claude models
bind their thinking blocks to the exact conversation that produced them, so the
history must only ever be appended to, never edited.

DeepSeek serves the same Messages format at ``https://api.deepseek.com/anthropic``,
so both providers go through the official ``anthropic`` SDK; only the base URL,
the credential and the Claude-only request fields differ. DeepSeek accepts an API
key, or the token from signing in with a DeepSeek account (see
``deepseek_account.py``), which spends that account's balance.

Google Gemini (free tier with an AI Studio key) has its own wire format; the
:class:`GeminiProvider` calls its REST API directly and ``gemini.py`` translates
to and from the stored blocks.

Adding a provider with another wire format means implementing
:class:`AssistantProvider` and translating to/from these blocks at its edge.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Protocol, cast

logger = logging.getLogger(__name__)

DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
MAX_OUTPUT_TOKENS = 16000

# Models that accept the server-side refusal fallback (`fallbacks: "default"`).
# On a policy decline the API re-runs the turn on a fallback model in the same
# call instead of returning an empty refusal.
_FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AssistantProviderError(Exception):
    """A provider call failed in a way worth showing to the operator verbatim."""


@dataclass
class ProviderTurn:
    content: list[dict[str, Any]]
    stop_reason: str | None
    model: str
    usage: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderConfig:
    model: str
    effort: str
    api_key: str = ""
    # DeepSeek account sign-in token (sent as ``x-dsh-auth-token``); used instead
    # of ``api_key`` when the operator chose to sign in with a DeepSeek account.
    account_token: str = ""


class AssistantProvider(Protocol):
    async def complete(
        self,
        *,
        config: ProviderConfig,
        system: str,
        tools: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> ProviderTurn: ...


PROVIDER_LABELS = {"claude": "Claude", "deepseek": "DeepSeek", "gemini": "Gemini"}
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_DEEPSEEK_MODEL = "deepseek-v4-pro"
DEEPSEEK_ANTHROPIC_BASE_URL = "https://api.deepseek.com/anthropic"
DEEPSEEK_ACCOUNT_HEADER = "x-dsh-auth-token"


def api_key_in_environment() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def deepseek_key_in_environment() -> bool:
    return bool(os.environ.get("DEEPSEEK_API_KEY"))


def gemini_env_key() -> str:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""


def config_from_settings(raw: dict[str, Any]) -> tuple[str, ProviderConfig]:
    """The active provider's name and request config, from the settings row."""
    provider = raw.get("provider") or "claude"
    effort = raw.get("effort") or "medium"
    if provider == "deepseek":
        use_account = (raw.get("deepseek_auth") or "account") == "account"
        return provider, ProviderConfig(
            model=raw.get("deepseek_model") or DEFAULT_DEEPSEEK_MODEL,
            effort=effort,
            api_key="" if use_account else (raw.get("deepseek_api_key") or ""),
            account_token=(raw.get("deepseek_account_token") or "") if use_account else "",
        )
    if provider == "gemini":
        return provider, ProviderConfig(
            model=raw.get("gemini_model") or DEFAULT_GEMINI_MODEL,
            effort=effort,
            api_key=raw.get("gemini_api_key") or "",
        )
    return provider, ProviderConfig(
        model=raw.get("model") or DEFAULT_CLAUDE_MODEL,
        effort=effort,
        api_key=raw.get("api_key") or "",
    )


def provider_ready(raw: dict[str, Any]) -> bool:
    """Whether the active provider has a credential to call with."""
    provider, config = config_from_settings(raw)
    if provider == "deepseek":
        if (raw.get("deepseek_auth") or "account") == "account":
            return bool(config.account_token)
        return bool(config.api_key) or deepseek_key_in_environment()
    if provider == "gemini":
        return bool(config.api_key or gemini_env_key())
    return bool(config.api_key) or api_key_in_environment()


def _supports_effort(model: str) -> bool:
    # Haiku 4.5 and older models reject output_config.effort.
    return not (model.startswith("claude-haiku-4") or model.startswith("claude-3"))


def _dump_turn(response: Any, label: str) -> ProviderTurn:
    usage = response.usage.model_dump(mode="json", exclude_none=True) if response.usage else {}
    logger.info(
        "Assistant turn (%s): model=%s stop=%s in=%s out=%s cache_read=%s",
        label,
        response.model,
        response.stop_reason,
        usage.get("input_tokens"),
        usage.get("output_tokens"),
        usage.get("cache_read_input_tokens"),
    )
    return ProviderTurn(
        content=[
            block.model_dump(mode="json", by_alias=True, exclude_none=True)
            for block in response.content
        ],
        stop_reason=response.stop_reason,
        model=response.model,
        usage=usage,
    )


async def _call(create: Any, kwargs: dict[str, Any], label: str, *, auth_hint: str) -> Any:
    """Run one Messages request, turning SDK errors into operator-readable text."""
    import anthropic

    model = kwargs.get("model")
    try:
        return await create(**kwargs)
    except anthropic.AuthenticationError as exc:
        raise AssistantProviderError(f"{label} rejected the credential: {auth_hint}") from exc
    except anthropic.PermissionDeniedError as exc:
        raise AssistantProviderError(f"{label} refused the request: {exc.message}") from exc
    except anthropic.NotFoundError as exc:
        raise AssistantProviderError(
            f"{label} does not know the model {model!r}: {exc.message}"
        ) from exc
    except anthropic.RateLimitError as exc:
        raise AssistantProviderError(
            f"{label} is rate limiting these requests; try again in a little while."
        ) from exc
    except anthropic.BadRequestError as exc:
        raise AssistantProviderError(f"{label} rejected the request: {exc.message}") from exc
    except anthropic.APIStatusError as exc:
        if exc.status_code == 402:
            raise AssistantProviderError(
                f"{label} says the account balance is used up ({exc.message}). Top it up, "
                "then try again."
            ) from exc
        raise AssistantProviderError(
            f"{label} returned an error ({exc.status_code}): {exc.message}"
        ) from exc
    except anthropic.APIConnectionError as exc:
        raise AssistantProviderError(
            f"Could not reach the {label} API. Check this server's internet connection."
        ) from exc


class ClaudeProvider:
    """Claude through the official ``anthropic`` SDK (Messages API, manual tool loop)."""

    def __init__(self) -> None:
        self._clients: dict[str, Any] = {}

    def _client(self, api_key: str) -> Any:
        import anthropic

        cache_key = api_key or "<env>"
        client = self._clients.get(cache_key)
        if client is None:
            # Empty key: let the SDK resolve ANTHROPIC_API_KEY / an `ant auth login` profile.
            client = (
                anthropic.AsyncAnthropic(api_key=api_key) if api_key else anthropic.AsyncAnthropic()
            )
            self._clients = {cache_key: client}  # one live client; drop old keys
        return client

    async def complete(
        self,
        *,
        config: ProviderConfig,
        system: str,
        tools: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> ProviderTurn:
        import anthropic

        if not config.api_key and not api_key_in_environment():
            raise AssistantProviderError(
                "No Claude API key configured. Add one in the assistant settings, or set "
                "ANTHROPIC_API_KEY in the server environment."
            )
        try:
            client = self._client(config.api_key)
        except anthropic.AnthropicError as exc:
            raise AssistantProviderError(f"Could not set up the Claude client: {exc}") from exc

        model = config.model or DEFAULT_CLAUDE_MODEL
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            # Stable system prompt and tool list first, so the cached prefix holds
            # across turns; the top-level breakpoint caches the growing history.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "tools": tools,
            "messages": messages,
            "cache_control": {"type": "ephemeral"},
        }
        if _supports_effort(model):
            kwargs["output_config"] = {"effort": config.effort}
        betas: list[str] = []
        if model in _FALLBACK_MODELS:
            betas.append(_FALLBACK_BETA)
            kwargs["fallbacks"] = "default"
        if betas:
            kwargs["betas"] = betas

        response = await _call(
            client.beta.messages.create,
            kwargs,
            "Claude",
            auth_hint="check the API key in the assistant settings.",
        )
        return _dump_turn(response, "claude")


class DeepSeekProvider:
    """DeepSeek through its Anthropic-compatible endpoint, with a key or an account token.

    Only standard Messages fields are sent: no betas, effort, refusal fallback or
    cache_control (DeepSeek caches repeated prefixes on its own). Thinking is on
    by default for DeepSeek's models and its blocks are replayed like Claude's.
    """

    def __init__(self, http_client: Any = None) -> None:
        self._clients: dict[tuple[str, str], Any] = {}
        self._http_client = http_client  # tests inject a mock transport

    def _client(self, config: ProviderConfig) -> Any:
        import anthropic

        if config.account_token:
            cache_key = ("account", config.account_token)
        else:
            cache_key = ("key", config.api_key or os.environ.get("DEEPSEEK_API_KEY", ""))
        client = self._clients.get(cache_key)
        if client is None:
            extra: dict[str, Any] = {}
            if self._http_client is not None:
                extra["http_client"] = self._http_client
            if config.account_token:
                # The account token travels in its own header; drop the SDK's
                # Authorization header so no placeholder key is sent.
                client = anthropic.AsyncAnthropic(
                    api_key="deepseek-account",
                    base_url=DEEPSEEK_ANTHROPIC_BASE_URL,
                    default_headers=cast(
                        Any,
                        {
                            "Authorization": anthropic.Omit(),
                            DEEPSEEK_ACCOUNT_HEADER: config.account_token,
                        },
                    ),
                    **extra,
                )
            else:
                # Always pass the key explicitly: an empty api_key would make the
                # SDK fall back to ANTHROPIC_API_KEY and send a Claude key to DeepSeek.
                client = anthropic.AsyncAnthropic(
                    api_key=cache_key[1], base_url=DEEPSEEK_ANTHROPIC_BASE_URL, **extra
                )
            self._clients = {cache_key: client}
        return client

    async def complete(
        self,
        *,
        config: ProviderConfig,
        system: str,
        tools: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> ProviderTurn:
        if not config.account_token and not config.api_key and not deepseek_key_in_environment():
            raise AssistantProviderError(
                "DeepSeek is not signed in. In the assistant settings, sign in with your "
                "DeepSeek account or add a DeepSeek API key (or set DEEPSEEK_API_KEY)."
            )
        client = self._client(config)
        kwargs: dict[str, Any] = {
            "model": config.model or DEFAULT_DEEPSEEK_MODEL,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": system,
            "tools": tools,
            "messages": messages,
        }
        hint = (
            "the DeepSeek account sign-in is no longer valid; sign in again in the assistant "
            "settings."
            if config.account_token
            else "check the DeepSeek API key in the assistant settings."
        )
        response = await _call(client.messages.create, kwargs, "DeepSeek", auth_hint=hint)
        return _dump_turn(response, "deepseek")


class GeminiProvider:
    """Google Gemini through its native REST API (``generateContent``), API-key auth.

    The free tier needs only a key from Google AI Studio. Requests send the
    system prompt as ``systemInstruction``, the tools as function declarations
    (full JSON Schema via ``parametersJsonSchema``) and effort as
    ``thinkingConfig.thinkingLevel``.
    """

    def __init__(self, http_client: Any = None) -> None:
        self._http_client = http_client  # tests inject a mock transport

    async def complete(
        self,
        *,
        config: ProviderConfig,
        system: str,
        tools: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> ProviderTurn:
        import httpx

        from app.assistant import gemini

        key = config.api_key or gemini_env_key()
        if not key:
            raise AssistantProviderError(
                "No Gemini API key configured. Create a free one in Google AI Studio "
                "(aistudio.google.com), then add it in the assistant settings or set "
                "GEMINI_API_KEY in the server environment."
            )
        model = config.model or DEFAULT_GEMINI_MODEL
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": gemini.to_contents(messages),
            "tools": [{"functionDeclarations": gemini.to_function_declarations(tools)}],
            "generationConfig": {
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
                "thinkingConfig": {"thinkingLevel": gemini.thinking_level(config.effort)},
            },
        }
        url = f"{GEMINI_API_BASE}/models/{model}:generateContent"
        client = self._http_client or httpx.AsyncClient(timeout=180.0)
        try:
            response = await client.post(url, json=body, headers={"x-goog-api-key": key})
        except httpx.HTTPError as exc:
            raise AssistantProviderError(
                "Could not reach the Gemini API. Check this server's internet connection."
            ) from exc
        finally:
            if self._http_client is None:
                await client.aclose()

        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code >= 400:
            raise AssistantProviderError(_gemini_error(response.status_code, payload, model))

        candidates = payload.get("candidates") or []
        if not candidates:
            reason = (payload.get("promptFeedback") or {}).get("blockReason") or "no answer"
            raise AssistantProviderError(f"Gemini returned no answer ({reason}).")
        candidate = candidates[0]
        content = gemini.parts_to_blocks((candidate.get("content") or {}).get("parts") or [])
        finish = candidate.get("finishReason") or "STOP"
        if any(block.get("type") == "tool_use" for block in content):
            stop_reason = "tool_use"
        elif finish == "STOP":
            stop_reason = "end_turn"
        elif finish == "MAX_TOKENS":
            stop_reason = "max_tokens"
        else:
            stop_reason = "refusal"
            content.append(
                {"type": "text", "text": f"(Gemini stopped without finishing: {finish})"}
            )
        usage = gemini.usage_from(payload.get("usageMetadata"))
        logger.info(
            "Assistant turn (gemini): model=%s finish=%s in=%s out=%s",
            payload.get("modelVersion") or model,
            finish,
            usage.get("input_tokens"),
            usage.get("output_tokens"),
        )
        return ProviderTurn(
            content=content,
            stop_reason=stop_reason,
            model=payload.get("modelVersion") or model,
            usage=usage,
        )


def _gemini_error(status: int, payload: Any, model: str) -> str:
    error = payload.get("error") if isinstance(payload, dict) else None
    message = (error or {}).get("message") or f"HTTP {status}"
    code = (error or {}).get("status") or ""
    if status == 429 or code == "RESOURCE_EXHAUSTED":
        return (
            "Gemini's quota for this key is used up for now (the free tier allows a limited "
            "number of requests per minute and per day). Wait a bit and try again, or pick "
            f"another model. Google said: {message}"
        )
    if status in (401, 403) or code in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
        return f"Gemini rejected the API key: {message}"
    if status == 404 or code == "NOT_FOUND":
        return f"Gemini does not know the model {model!r}: {message}"
    if status == 400:
        return f"Gemini rejected the request: {message}"
    return f"Gemini returned an error ({status}): {message}"


_PROVIDERS: dict[str, AssistantProvider] = {
    "claude": ClaudeProvider(),
    "deepseek": DeepSeekProvider(),
    "gemini": GeminiProvider(),
}


def get_provider(name: str) -> AssistantProvider:
    provider = _PROVIDERS.get(name)
    if provider is None:
        raise AssistantProviderError(f"Unknown AI provider {name!r}")
    return provider
