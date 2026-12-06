"""Translation between the stored conversation format and Google's Gemini API.

Conversations are stored in the Anthropic Messages block format (see
``provider.py``). Gemini's native ``generateContent`` REST API speaks
``contents[].parts`` instead, so the Gemini provider translates at its edge:

- text block            <-> ``{"text": …}`` part
- tool_use block        <-> ``{"functionCall": {"id"?, "name", "args"}}`` part
- tool_result block      -> ``{"functionResponse": {"id"?, "name", "response"}}`` part
- anything else Gemini returns (thought parts, code execution, …) is kept as
  ``{"type": "gemini_part", "part": <raw part>}`` and replayed untouched.

Gemini attaches an opaque ``thoughtSignature`` to some parts and current models
reject a follow-up request (HTTP 400) unless each signature comes back on the
same part. Stored blocks therefore carry a ``gemini`` key holding the signature
and the original function-call id; nothing else reads it, and turns replayed to
another provider are stripped of it (``engine.replay_messages``).
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

GEMINI_META = "gemini"
_TOOL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _new_tool_id() -> str:
    return f"call_{uuid.uuid4().hex[:24]}"


def parts_to_blocks(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A Gemini model turn as stored content blocks."""
    blocks: list[dict[str, Any]] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        meta: dict[str, Any] = {}
        if part.get("thoughtSignature"):
            meta["thought_signature"] = part["thoughtSignature"]
        call = part.get("functionCall")
        if isinstance(call, dict) and not part.get("thought"):
            original_id = call.get("id")
            tool_id = (
                original_id
                if isinstance(original_id, str) and _TOOL_ID_RE.match(original_id)
                else _new_tool_id()
            )
            if original_id:
                meta["call_id"] = original_id
            block: dict[str, Any] = {
                "type": "tool_use",
                "id": tool_id,
                "name": str(call.get("name") or ""),
                "input": call.get("args") if isinstance(call.get("args"), dict) else {},
            }
        elif "text" in part and not part.get("thought") and len(part) <= 2:
            # A plain text part (possibly empty, carrying only a signature).
            block = {"type": "text", "text": str(part.get("text") or "")}
        else:
            blocks.append({"type": "gemini_part", "part": part})
            continue
        if meta:
            block[GEMINI_META] = meta
        blocks.append(block)
    return blocks


def _tool_names(messages: list[dict[str, Any]]) -> dict[str, tuple[str, str | None]]:
    """tool_use id -> (function name, Gemini's own call id if it gave one)."""
    names: dict[str, tuple[str, str | None]] = {}
    for message in messages:
        for block in message.get("content") or []:
            if block.get("type") == "tool_use":
                meta = block.get(GEMINI_META) or {}
                names[str(block.get("id"))] = (str(block.get("name") or ""), meta.get("call_id"))
    return names


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(item.get("text", "")) for item in content if isinstance(item, dict))
    return json.dumps(content, ensure_ascii=False)


def to_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Stored request messages as Gemini ``contents``."""
    names = _tool_names(messages)
    contents: list[dict[str, Any]] = []
    for message in messages:
        role = "model" if message.get("role") == "assistant" else "user"
        parts: list[dict[str, Any]] = []
        for block in message.get("content") or []:
            kind = block.get("type")
            meta = block.get(GEMINI_META) or {}
            part: dict[str, Any] | None = None
            if kind == "text":
                text = str(block.get("text") or "")
                if text or meta.get("thought_signature"):
                    part = {"text": text}
            elif kind == "tool_use":
                call: dict[str, Any] = {
                    "name": block.get("name") or "",
                    "args": block.get("input") or {},
                }
                if meta.get("call_id"):
                    call["id"] = meta["call_id"]
                part = {"functionCall": call}
            elif kind == "tool_result":
                name, call_id = names.get(str(block.get("tool_use_id")), ("", None))
                text = _result_text(block.get("content"))
                response: dict[str, Any] = {
                    "name": name or "tool",
                    "response": {"error": text} if block.get("is_error") else {"result": text},
                }
                if call_id:
                    response["id"] = call_id
                part = {"functionResponse": response}
            elif kind == "gemini_part" and isinstance(block.get("part"), dict):
                part = dict(block["part"])
            # thinking / redacted_thinking blocks from other providers: nothing to send.
            if part is None:
                continue
            if meta.get("thought_signature") and "thoughtSignature" not in part:
                part["thoughtSignature"] = meta["thought_signature"]
            parts.append(part)
        if not parts:
            parts = [{"text": "(no output)" if role == "model" else "(empty)"}]
        contents.append({"role": role, "parts": parts})
    return contents


def to_function_declarations(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parametersJsonSchema": tool.get("input_schema") or {"type": "object"},
        }
        for tool in tools
    ]


# Gemini's thinkingLevel values; xhigh/max fall back to HIGH, which every
# thinking model accepts.
_THINKING_LEVELS = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH"}


def thinking_level(effort: str) -> str:
    return _THINKING_LEVELS.get(effort, "HIGH")


def usage_from(metadata: Any) -> dict[str, Any]:
    if not isinstance(metadata, dict):
        return {}
    usage = {
        "input_tokens": metadata.get("promptTokenCount"),
        "output_tokens": (metadata.get("candidatesTokenCount") or 0)
        + (metadata.get("thoughtsTokenCount") or 0),
        "cache_read_input_tokens": metadata.get("cachedContentTokenCount"),
    }
    return {key: value for key, value in usage.items() if value is not None}
