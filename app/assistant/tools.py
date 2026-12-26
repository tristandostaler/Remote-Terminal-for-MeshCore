"""The assistant's tools: what it can read and do in this server.

Curated tools cover the common jobs (reading and searching messages, sending,
statistics, scheduled tasks, bots) with compact, model-friendly output. Two
generic tools, ``list_api_endpoints`` and ``call_api``, reach every other part
of the system through this server's own REST API, called in-process, so the
assistant can do anything the web UI can without a tool per endpoint.

Every tool declares whether a call *changes* something. When the assistant
settings require approval, such calls wait for the operator in the chat before
they run; reads always run straight away.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.models import Channel, Contact, Message
from app.repository import (
    AmbiguousPublicKeyPrefixError,
    AppSettingsRepository,
    ChannelRepository,
    ContactRepository,
    MessageRepository,
)

logger = logging.getLogger(__name__)

MAX_RESULT_CHARS = 60_000
MAX_MESSAGE_TEXT_CHARS = 400

CONTACT_TYPE_NAMES = {0: "unknown", 1: "client", 2: "repeater", 3: "room", 4: "sensor"}

# Paths the generic API tool refuses: the assistant's own endpoints (no
# recursion, no reading its own API key), private key export, the WebSocket.
_BLOCKED_API_PREFIXES = (
    "/api/assistant",
    "/api/radio/private-key",
    "/api/identities",
    "/api/ws",
    "/api/hooks",
)


class ToolError(Exception):
    """A tool failed in a way the model should read and react to."""


@dataclass
class ToolContext:
    timezone: ZoneInfo
    unattended: bool = False

    def fmt(self, ts: int | float | None) -> str:
        if not ts:
            return "never"
        return datetime.fromtimestamp(ts, self.timezone).strftime("%Y-%m-%d %H:%M")

    def parse_time(self, value: str | int | float | None, field: str) -> int | None:
        """ISO 8601 (naive = operator's time zone) or unix seconds."""
        if value is None or value == "":
            return None
        if isinstance(value, int | float):
            return int(value)
        text = str(value).strip()
        if re.fullmatch(r"\d{9,11}", text):
            return int(text)
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ToolError(f"{field}: expected an ISO 8601 time, got {value!r}") from exc
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=self.timezone)
        return int(moment.timestamp())


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[ToolContext, dict[str, Any]], Awaitable[str]]
    writes: bool | Callable[[dict[str, Any]], bool] = False
    summarize: Callable[[dict[str, Any]], str] | None = None

    def changes_something(self, tool_input: dict[str, Any]) -> bool:
        return self.writes(tool_input) if callable(self.writes) else self.writes

    def summary(self, tool_input: dict[str, Any]) -> str:
        if self.summarize is not None:
            try:
                return self.summarize(tool_input)
            except Exception:
                pass
        return f"{self.name}({json.dumps(tool_input, ensure_ascii=False)[:300]})"

    def definition(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _truncate(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… [truncated, {len(text) - limit} more characters]"


def _short(text: str, limit: int = 80) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------------
# In-process calls to this server's own REST API
# ---------------------------------------------------------------------------


async def internal_api(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: Any = None,
    timeout: float = 120.0,
) -> tuple[int, Any]:
    """Call this server's REST API in-process. Returns (status, parsed JSON or text)."""
    from app.config import settings as server_settings
    from app.main import app

    headers: dict[str, str] = {}
    if server_settings.basic_auth_enabled:
        token = base64.b64encode(
            f"{server_settings.basic_auth_username}:{server_settings.basic_auth_password}".encode()
        ).decode()
        headers["Authorization"] = f"Basic {token}"
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://assistant.internal", timeout=timeout
    ) as client:
        response = await client.request(
            method.upper(), path, params=params, json=body, headers=headers
        )
    try:
        payload: Any = response.json()
    except ValueError:
        payload = response.text
    return response.status_code, payload


def _api_error(status: int, payload: Any) -> ToolError:
    detail = payload.get("detail") if isinstance(payload, dict) else payload
    return ToolError(f"HTTP {status}: {json.dumps(detail, ensure_ascii=False)[:2000]}")


# ---------------------------------------------------------------------------
# Name resolution
# ---------------------------------------------------------------------------


async def resolve_channel(ref: str) -> Channel:
    ref = (ref or "").strip()
    if not ref:
        raise ToolError("A channel name or key is required")
    channels = await ChannelRepository.get_all()
    if re.fullmatch(r"[0-9a-fA-F]{32}", ref):
        for channel in channels:
            if channel.key.upper() == ref.upper():
                return channel
    wanted = ref.lower()
    for channel in channels:
        if channel.name.lower() == wanted:
            return channel
    for channel in channels:
        if channel.name.lower().lstrip("#") == wanted.lstrip("#"):
            return channel
    known = ", ".join(c.name for c in channels[:60])
    raise ToolError(f"No channel named {ref!r}. Known channels: {known}")


async def resolve_contact(ref: str) -> Contact:
    ref = (ref or "").strip()
    if not ref:
        raise ToolError("A contact name or public key is required")
    if re.fullmatch(r"[0-9a-fA-F]{6,64}", ref):
        try:
            contact = await ContactRepository.get_by_key_or_prefix(ref.lower())
        except AmbiguousPublicKeyPrefixError as exc:
            raise ToolError(
                f"Key prefix {ref!r} matches several contacts; use more characters"
            ) from exc
        if contact is not None:
            return contact
    contacts = await ContactRepository.get_all(limit=100_000)
    exact = [c for c in contacts if (c.name or "").lower() == ref.lower()]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        options = ", ".join(f"{c.name} ({c.public_key[:12]})" for c in exact[:10])
        raise ToolError(f"Several contacts are named {ref!r}: {options}. Use a key prefix.")
    partial = [c for c in contacts if ref.lower() in (c.name or "").lower()]
    if len(partial) == 1:
        return partial[0]
    if partial:
        options = ", ".join(f"{c.name} ({c.public_key[:12]})" for c in partial[:15])
        raise ToolError(f"{ref!r} is ambiguous. Candidates: {options}")
    raise ToolError(f"No contact named {ref!r}")


async def _contact_names() -> dict[str, str]:
    return {
        c.public_key: c.name or c.public_key[:12]
        for c in await ContactRepository.get_all(limit=100_000)
    }


# ---------------------------------------------------------------------------
# Sends (shared with message-kind scheduled tasks)
# ---------------------------------------------------------------------------


async def send_channel_text(channel_key: str, text: str) -> str:
    status, payload = await internal_api(
        "POST", "/api/messages/channel", body={"channel_key": channel_key, "text": text}
    )
    if status >= 400:
        raise _api_error(status, payload)
    name = payload.get("channel_name") if isinstance(payload, dict) else None
    message_id = payload.get("id") if isinstance(payload, dict) else None
    return f"Sent to {name or channel_key} (message id {message_id})."


async def send_direct_text(public_key: str, text: str) -> str:
    status, payload = await internal_api(
        "POST", "/api/messages/direct", body={"destination": public_key, "text": text}
    )
    if status >= 400:
        raise _api_error(status, payload)
    message_id = payload.get("id") if isinstance(payload, dict) else None
    return f"Direct message sent (message id {message_id}); delivery is confirmed by ACK later."


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


async def _get_overview(ctx: ToolContext, _: dict[str, Any]) -> str:
    status, health = await internal_api("GET", "/api/health")
    radio: dict[str, Any] = {}
    s2, config = await internal_api("GET", "/api/radio/config")
    if s2 < 400 and isinstance(config, dict):
        radio = {
            k: config.get(k)
            for k in ("name", "public_key", "lat", "lon", "tx_power", "radio", "path_hash_mode")
            if k in config
        }
    channels = await ChannelRepository.get_all()
    contacts = await ContactRepository.get_all(limit=100_000)
    by_type: dict[str, int] = {}
    for contact in contacts:
        label = CONTACT_TYPE_NAMES.get(contact.type, str(contact.type))
        by_type[label] = by_type.get(label, 0) + 1
    overview = {
        "now": ctx.fmt(time.time()),
        "timezone": str(ctx.timezone),
        "radio_connected": health.get("radio_connected") if isinstance(health, dict) else None,
        "health": health if status < 400 else None,
        "radio": radio or None,
        "channels": len(channels),
        "contacts_by_type": by_type,
    }
    return _truncate(json.dumps(overview, ensure_ascii=False, default=str))


async def _list_channels(ctx: ToolContext, _: dict[str, Any]) -> str:
    channels = await ChannelRepository.get_all()
    activity = await ChannelRepository.last_activity_by_key()
    lines = []
    for channel in sorted(channels, key=lambda c: -(activity.get(c.key) or 0)):
        flags = [f for f, on in (("favorite", channel.favorite), ("muted", channel.muted)) if on]
        lines.append(
            f"{channel.name} | key {channel.key} | last activity {ctx.fmt(activity.get(channel.key))}"
            + (f" | {', '.join(flags)}" if flags else "")
        )
    return "\n".join(lines) or "No channels."


async def _list_contacts(ctx: ToolContext, args: dict[str, Any]) -> str:
    query = (args.get("query") or "").strip().lower()
    wanted_type = args.get("type")
    limit = max(1, min(int(args.get("limit") or 100), 1000))
    contacts = await ContactRepository.get_all(limit=100_000)
    type_codes = {v: k for k, v in CONTACT_TYPE_NAMES.items()}
    if wanted_type:
        code = type_codes.get(str(wanted_type).lower())
        contacts = [c for c in contacts if c.type == code]
    if query:
        contacts = [
            c for c in contacts if query in (c.name or "").lower() or c.public_key.startswith(query)
        ]
    contacts.sort(key=lambda c: -(c.last_seen or c.last_advert or 0))
    lines = [
        f"{c.name or '(unnamed)'} | {CONTACT_TYPE_NAMES.get(c.type, c.type)} | key {c.public_key[:16]}"
        f" | last seen {ctx.fmt(c.last_seen or c.last_advert)}"
        + (f" | at {c.lat:.4f},{c.lon:.4f}" if c.lat and c.lon else "")
        + (" | favorite" if c.favorite else "")
        for c in contacts[:limit]
    ]
    more = len(contacts) - limit
    if more > 0:
        lines.append(f"… {more} more; narrow with query/type or raise limit.")
    return "\n".join(lines) or "No matching contacts."


def _format_message(ctx: ToolContext, m: Message, names: dict[str, str]) -> str:
    text = (
        m.text if len(m.text) <= MAX_MESSAGE_TEXT_CHARS else m.text[:MAX_MESSAGE_TEXT_CHARS] + "…"
    )
    text = text.replace("\n", " ⏎ ")
    when = ctx.fmt(m.received_at)
    if m.type == "CHAN":
        where = m.channel_name or m.conversation_key[:8]
        prefix = "(me) " if m.outgoing else ""
        return f"[{when}] {where} | {prefix}{text} (id {m.id})"
    peer = names.get(m.conversation_key, m.conversation_key[:12])
    who = "me" if m.outgoing else (m.sender_name or peer)
    return f"[{when}] DM with {peer} | {who}: {text} (id {m.id})"


async def _read_messages(ctx: ToolContext, args: dict[str, Any]) -> str:
    conversation = (args.get("conversation") or "").strip()
    search = (args.get("search") or "").strip() or None
    limit = max(1, min(int(args.get("limit") or 300), 2000))
    since = ctx.parse_time(args.get("since"), "since")
    until = ctx.parse_time(args.get("until"), "until")
    hours = args.get("hours")
    if since is None and hours:
        since = int(time.time() - float(hours) * 3600)
    if since is None and not search:
        since = int(time.time() - 24 * 3600)

    msg_type: str | None = None
    key: str | None = None
    label = "all conversations"
    if conversation:
        kind = (args.get("conversation_type") or "").lower()
        if kind != "contact":
            try:
                channel = await resolve_channel(conversation)
                msg_type, key, label = "CHAN", channel.key, channel.name
            except ToolError:
                if kind == "channel":
                    raise
        if key is None:
            contact = await resolve_contact(conversation)
            msg_type, key = "PRIV", contact.public_key
            label = f"DM with {contact.name or contact.public_key[:12]}"
    if args.get("type") in ("channel", "dm") and not key:
        msg_type = "CHAN" if args["type"] == "channel" else "PRIV"

    settings = await AppSettingsRepository.get()
    collected: list[Message] = []
    after = (since - 1) if since else 0
    after_id = 0
    more = False
    page = 500
    while True:
        batch = await MessageRepository.get_all(
            limit=page,
            msg_type=msg_type,
            conversation_key=key,
            after=after,
            after_id=after_id,
            q=search,
            blocked_keys=settings.blocked_keys or None,
            blocked_names=settings.blocked_names or None,
        )
        stop = False
        for message in batch:
            if until and message.received_at > until:
                stop = True
                break
            if len(collected) >= limit:
                more = True
                stop = True
                break
            collected.append(message)
        if stop or len(batch) < page:
            break
        after, after_id = batch[-1].received_at, batch[-1].id

    if not args.get("include_outgoing", True):
        collected = [m for m in collected if not m.outgoing]
    names = await _contact_names()
    window = f"since {ctx.fmt(since)}" if since else "all time"
    if until:
        window += f" until {ctx.fmt(until)}"
    header = f"{len(collected)} message(s) in {label}, {window}" + (
        f", matching {search!r}" if search else ""
    )
    lines = [header, *(_format_message(ctx, m, names) for m in collected)]
    if more and collected:
        lines.append(
            f"… more messages exist after {ctx.fmt(collected[-1].received_at)}; "
            f"call again with since={collected[-1].received_at + 1} to continue."
        )
    return _truncate("\n".join(lines))


async def _send_channel_message(_: ToolContext, args: dict[str, Any]) -> str:
    channel = await resolve_channel(args.get("channel", ""))
    return await send_channel_text(channel.key, args.get("text", ""))


async def _send_direct_message(_: ToolContext, args: dict[str, Any]) -> str:
    contact = await resolve_contact(args.get("contact", ""))
    if len(contact.public_key) < 64:
        raise ToolError("That contact is only known by a key prefix; it cannot be messaged yet")
    return await send_direct_text(contact.public_key, args.get("text", ""))


async def _get_statistics(_: ToolContext, args: dict[str, Any]) -> str:
    status, payload = await internal_api("GET", "/api/statistics")
    if status >= 400:
        raise _api_error(status, payload)
    section = args.get("section")
    if section and isinstance(payload, dict):
        if section not in payload:
            return f"No section {section!r}. Sections: {', '.join(payload.keys())}"
        payload = {section: payload[section]}
    return _truncate(json.dumps(payload, ensure_ascii=False, default=str))


# --- scheduled tasks -------------------------------------------------------


async def _task_line(ctx: ToolContext, task) -> str:
    from app.assistant.tasks import describe_target

    when = (
        f"cron '{task.cron}' ({task.timezone})" if task.cron else f"once at {ctx.fmt(task.run_at)}"
    )
    what = (
        f"send to {await describe_target(task)}: {task.text!r}"
        if task.kind == "message"
        else f"run prompt: {_short(task.prompt or '', 200)!r}"
    )
    return (
        f"id {task.id} | {task.name} | {'enabled' if task.enabled else 'disabled'} | {when} | "
        f"next {ctx.fmt(task.next_run_at)} | last {ctx.fmt(task.last_run_at)}"
        f"{' (' + task.last_result + ')' if task.last_result else ''} | {what}"
    )


async def _list_tasks(ctx: ToolContext, _: dict[str, Any]) -> str:
    from app.repository.assistant import AssistantTaskRepository

    tasks = await AssistantTaskRepository.get_all()
    return "\n".join([await _task_line(ctx, t) for t in tasks]) or "No scheduled tasks."


async def _resolve_task_target(args: dict[str, Any]) -> tuple[str | None, str | None]:
    if args.get("kind") != "message":
        return None, None
    if args.get("channel"):
        return "channel", (await resolve_channel(args["channel"])).key
    if args.get("contact"):
        return "contact", (await resolve_contact(args["contact"])).public_key
    raise ToolError("A message task needs a channel or a contact")


async def _create_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    from app.assistant.tasks import TaskValidationError, create_task

    target_type, target_key = await _resolve_task_target(args)
    try:
        task = await create_task(
            name=args.get("name") or "Assistant task",
            kind=args.get("kind"),
            cron=args.get("cron"),
            run_at=ctx.parse_time(args.get("run_at"), "run_at"),
            timezone=args.get("timezone") or str(ctx.timezone),
            target_type=target_type,
            target_key=target_key,
            text=args.get("text"),
            prompt=args.get("prompt"),
            enabled=True,
        )
    except TaskValidationError as exc:
        raise ToolError(str(exc)) from exc
    return "Created: " + await _task_line(ctx, task)


async def _delete_task(_: ToolContext, args: dict[str, Any]) -> str:
    from app.repository.assistant import AssistantTaskRepository

    if not await AssistantTaskRepository.delete(str(args.get("task_id", ""))):
        raise ToolError("No task with that id")
    return "Deleted."


async def _set_task_enabled(ctx: ToolContext, args: dict[str, Any]) -> str:
    from app.assistant.tasks import TaskValidationError, update_task

    try:
        task = await update_task(str(args.get("task_id", "")), enabled=bool(args.get("enabled")))
    except KeyError as exc:
        raise ToolError("No task with that id") from exc
    except TaskValidationError as exc:
        raise ToolError(str(exc)) from exc
    return "Updated: " + await _task_line(ctx, task)


# --- bots ------------------------------------------------------------------

BOT_GUIDE = """\
Bots are Python scripts stored in this server and run in-process on mesh events.
Create one with create_bot; it starts DISABLED unless enabled=true. New bots are
scoped to the #bot / #bots channels plus DMs; change that with
call_api PATCH /api/bots/{id} {"scope": {"channels": "all" | {"only": [CHANNEL_KEYS]}
| {"except": [...]}, "rooms": {"only": []}}, "respond_to_dms": true}.
Never scope a chatty bot to every channel without the operator asking for it.

Skeleton:

    from remoteterm import bot

    BOT_META = {
        "key": "",                 # leave empty for custom bots
        "name": "my-bot",
        "category": "Custom",
        "description": "One line for the bots list",
        "long_description": "3-5 lines for the editor",
        "version": "1.0.0",
        # optional: "settings_schema": [{"key": "city", "type": "text", "label": "City",
        #            "default": "Montreal"}]  -> read as ctx.settings["city"]
    }

    @bot.on_keyword("ping")            # replies to "!ping" (engine prefix rules apply)
    async def ping(ctx, msg):
        await ctx.reply(f"pong {msg.sender_name or ''}".strip())

    @bot.on_cron("0 8 * * *")          # 5-field cron; day-of-week 0 = Monday
    async def morning(ctx, msg):
        await ctx.send("#bots", "Good morning!")

Other triggers: @bot.on_message() (every in-scope message; filter yourself),
@bot.on_event("new_contact"), @bot.on_webhook("slug") (POST /api/hooks/slug).

msg fields: text, keyword, args (words after keyword), sender_name, sender_key,
is_dm, channel_key, channel_name, is_room, room_key, hops, region, message_id.

ctx: reply(text), reply_split(text) (long text in (i/n) parts), send(channel, text),
send_dm(public_key, text), send_room(room, text), settings (dict),
state (persistent dict), http (async httpx client), mesh_stats(), log(...),
time_limit_seconds. Keep replies short: one mesh message carries ~140 bytes.

Bots can be tested with call_api POST /api/bots/{id}/test
{"text": "!ping", "is_dm": true} — it captures replies instead of transmitting.
"""


async def _bot_guide(_: ToolContext, __: dict[str, Any]) -> str:
    return BOT_GUIDE


def _bot_triggers(b: dict[str, Any]) -> str:
    """What starts a bot, from its declared handlers: the passive/interactive split."""
    parts = []
    keywords = b.get("declared_keywords") or []
    if keywords:
        parts.append("commands " + ", ".join(f"!{k}" for k in keywords[:12]))
        if len(keywords) > 12:
            parts[-1] += f" (+{len(keywords) - 12})"
    if b.get("listens_to_all_messages"):
        parts.append("every in-scope message (passive)")
    crons = b.get("declared_crons") or []
    if crons:
        parts.append("cron " + ", ".join(f"'{c}'" for c in crons[:4]))
    for label, key in (("event", "declared_events"), ("webhook", "declared_webhooks")):
        values = b.get(key) or []
        if values:
            parts.append(f"{label} " + ", ".join(values[:4]))
    return "; ".join(parts) or "no triggers declared"


async def _resolve_bot(ref: str) -> dict[str, Any]:
    ref = (ref or "").strip()
    if not ref:
        raise ToolError("Give a bot id or name")
    status, payload = await internal_api("GET", "/api/bots")
    if status >= 400:
        raise _api_error(status, payload)
    bots = payload if isinstance(payload, list) else []
    lowered = ref.lower()
    for match in (
        [b for b in bots if b.get("id") == ref],
        [b for b in bots if (b.get("name") or "").lower() == lowered],
        [b for b in bots if lowered in (b.get("name") or "").lower()],
    ):
        if len(match) == 1:
            return match[0]
        if len(match) > 1:
            names = ", ".join(f"{b.get('name')} ({b.get('id')})" for b in match[:10])
            raise ToolError(f"{ref!r} matches several bots: {names}. Use the id.")
    raise ToolError(f"No bot {ref!r}; list_bots shows them")


async def _list_bots(_: ToolContext, __: dict[str, Any]) -> str:
    status, payload = await internal_api("GET", "/api/bots")
    if status >= 400:
        raise _api_error(status, payload)
    bots = payload if isinstance(payload, list) else []
    lines = [f"{len(bots)} bot(s). runs_24h counts every run, passive ones included."]
    for b in bots:
        problem = b.get("load_error") or b.get("last_error")
        lines.append(
            f"id {b.get('id')} | {b.get('name')} | {'enabled' if b.get('enabled') else 'disabled'}"
            f" | {b.get('category')} | runs_24h {b.get('runs_24h', 0)}"
            f" | triggers: {_bot_triggers(b)}"
            + (f" | error: {_short(problem, 120)}" if problem else "")
            + (f" | {_short(b['description'], 120)}" if b.get("description") else "")
        )
    return "\n".join(lines)


async def _get_bot(ctx: ToolContext, args: dict[str, Any]) -> str:
    from app.repository.bots import BotRunRepository

    bot = await _resolve_bot(str(args.get("bot", "")))
    detail = {
        k: v
        for k, v in bot.items()
        if k not in ("code", "settings_schema") and v not in (None, "", [], {})
    }
    detail["triggers"] = _bot_triggers(bot)
    if args.get("include_code"):
        detail["code"] = bot.get("code")
    runs = await BotRunRepository.recent(bot_id=bot["id"], limit=10)
    detail["recent_runs"] = [
        f"{ctx.fmt(r.started_at)} {r.trigger} by {r.sender_name or r.sender_key or '-'}"
        f" in {'DM' if r.is_dm else (r.channel_name or r.channel_key or '-')}: {r.result}"
        f", {r.replies} repl{'y' if r.replies == 1 else 'ies'}"
        + (f", {_short(r.error, 100)}" if r.error else "")
        + (" (test)" if r.test_run else "")
        for r in runs
    ]
    return _truncate(json.dumps(detail, ensure_ascii=False, default=str))


_BOT_STATS_WINDOWS = {"1h": 3600, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}


async def _get_bot_stats(ctx: ToolContext, args: dict[str, Any]) -> str:
    from app.repository.bots import BotRunRepository

    window = str(args.get("window") or "24h")
    seconds = _BOT_STATS_WINDOWS.get(window)
    if seconds is None:
        raise ToolError(f"window must be one of {', '.join(_BOT_STATS_WINDOWS)}")
    per_bot = await BotRunRepository.per_bot(seconds)
    totals = await BotRunRepository.stats(seconds)
    status, payload = await internal_api("GET", "/api/bots")
    installed = payload if status < 400 and isinstance(payload, list) else []

    since = per_bot["since"]
    lines = [
        f"Bot activity over the last {window} (since {ctx.fmt(since)}, {ctx.timezone}); "
        "test runs excluded.",
        f"Totals: {totals['runs']} runs, {totals['replies']} replies, {totals['errors']} errors, "
        f"{totals['unique_users']} distinct senders.",
    ]
    oldest = per_bot["oldest_run_at"]
    if oldest and oldest > since:
        lines.append(
            f"Note: only the newest runs are kept and they start at {ctx.fmt(oldest)}, so this "
            "window is partial."
        )
    lines.append(
        "Columns: commands = someone invoked the bot (keyword or DM), with distinct users; "
        "passive = ran on a message nobody addressed to it; scheduled = cron; other = event or "
        "webhook. Judge usage by commands and replies, not by runs."
    )
    seen = set()
    for b in per_bot["bots"]:
        seen.add(b["bot_id"])
        top = ", ".join(f"{t['trigger']}×{t['count']}" for t in b["triggers"][:4])
        lines.append(
            f"{b['name']} (id {b['bot_id']}) | commands {b['commands']} by {b['command_users']} "
            f"user(s) | passive {b['passive']} | scheduled {b['scheduled']} | other {b['other']}"
            f" | replies {b['replies']} | errors {b['errors']} | last run {ctx.fmt(b['last_run_at'])}"
            + (f" | avg {b['avg_duration_ms']} ms" if b["avg_duration_ms"] is not None else "")
            + (f" | top triggers: {top}" if top else "")
        )
    idle = [b for b in installed if b.get("enabled") and b.get("id") not in seen]
    if idle:
        lines.append(
            "Enabled with no runs in the window: "
            + ", ".join(f"{b.get('name')} (id {b.get('id')})" for b in idle)
        )
    if not per_bot["bots"]:
        lines.append("No bot runs in this window.")
    return _truncate("\n".join(lines))


async def _create_bot(_: ToolContext, args: dict[str, Any]) -> str:
    body = {
        "name": args.get("name"),
        "description": args.get("description") or "",
        "category": "Custom",
        "code": args.get("code") or "",
        "enabled": bool(args.get("enabled", False)),
    }
    status, payload = await internal_api("POST", "/api/bots", body=body)
    if status >= 400:
        raise _api_error(status, payload)
    return (
        f"Created bot {payload.get('name')!r} (id {payload.get('id')}), "
        f"{'enabled' if payload.get('enabled') else 'disabled'}."
    )


# --- generic API -----------------------------------------------------------


def _api_blocked(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in _BLOCKED_API_PREFIXES)


async def _list_api_endpoints(_: ToolContext, args: dict[str, Any]) -> str:
    from app.main import app

    needle = (args.get("filter") or "").strip().lower()
    groups: dict[str, list[str]] = {}
    for path, operations in sorted(app.openapi().get("paths", {}).items()):
        if _api_blocked(path):
            continue
        for method, op in operations.items():
            area = (op.get("tags") or ["other"])[0]
            line = f"{method.upper()} {path} — {op.get('summary') or ''}"
            description = (op.get("description") or "").strip().split("\n")[0]
            if description:
                line += f": {_short(description, 160)}"
            if needle and needle not in line.lower() and needle not in area.lower():
                continue
            groups.setdefault(area, []).append(line)
    if not groups:
        return f"No endpoints match {needle!r}. Call without a filter to see every area."
    count = sum(len(lines) for lines in groups.values())
    out = [f"{count} endpoint(s)" + (f" matching {needle!r}" if needle else "") + ", by area:"]
    for area in sorted(groups):
        out.append(f"\n## {area}")
        out.extend(groups[area])
    return _truncate("\n".join(out))


async def _describe_api_endpoint(_: ToolContext, args: dict[str, Any]) -> str:
    from app.main import app

    spec = app.openapi()
    path = args.get("path", "")
    method = (args.get("method") or "get").lower()
    op = spec.get("paths", {}).get(path, {}).get(method)
    if op is None or _api_blocked(path):
        raise ToolError(f"No endpoint {method.upper()} {path}")
    schemas = spec.get("components", {}).get("schemas", {})
    refs: dict[str, Any] = {}

    def collect(node: Any, depth: int = 0) -> None:
        if depth > 4:
            return
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[-1]
                if name not in refs and name in schemas:
                    refs[name] = schemas[name]
                    collect(schemas[name], depth + 1)
            for value in node.values():
                collect(value, depth)
        elif isinstance(node, list):
            for value in node:
                collect(value, depth)

    collect(op.get("requestBody"))
    collect(op.get("parameters"))
    detail = {
        "summary": op.get("summary"),
        "description": op.get("description"),
        "parameters": op.get("parameters"),
        "requestBody": op.get("requestBody"),
        "schemas": refs,
    }
    return _truncate(json.dumps(detail, ensure_ascii=False))


async def _call_api(_: ToolContext, args: dict[str, Any]) -> str:
    method = (args.get("method") or "GET").upper()
    path = args.get("path") or ""
    if not path.startswith("/api/"):
        raise ToolError("path must start with /api/")
    if _api_blocked(path):
        raise ToolError("That endpoint is not available to the assistant")
    status, payload = await internal_api(
        method, path, params=args.get("query") or None, body=args.get("body")
    )
    rendered = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    if status >= 400:
        raise ToolError(f"HTTP {status}: {rendered[:4000]}")
    return _truncate(f"HTTP {status}\n{rendered}")


def _call_api_writes(args: dict[str, Any]) -> bool:
    return (args.get("method") or "GET").upper() != "GET"


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_WHEN = {
    "since": {
        "type": "string",
        "description": "Start time: ISO 8601 (no offset = operator's time zone) or unix seconds",
    },
    "until": {"type": "string", "description": "End time, same format as since"},
}

TOOLS: list[Tool] = [
    Tool(
        name="get_overview",
        description=(
            "Current state of this node: server time, radio connection and identity, radio "
            "parameters, health of integrations, channel and contact counts. Call this first "
            "when you need context about the node."
        ),
        input_schema=_schema({}),
        handler=_get_overview,
    ),
    Tool(
        name="list_channels",
        description="Every channel this node knows (name, 32-hex key, last activity), most active first.",
        input_schema=_schema({}),
        handler=_list_channels,
    ),
    Tool(
        name="list_contacts",
        description=(
            "Contacts this node has heard (clients, repeaters, rooms, sensors) with key prefix, "
            "type, last seen and location. Filter by name/key query and type."
        ),
        input_schema=_schema(
            {
                "query": {"type": "string", "description": "Substring of the name, or key prefix"},
                "type": {
                    "type": "string",
                    "enum": ["client", "repeater", "room", "sensor", "unknown"],
                },
                "limit": {"type": "integer", "description": "Default 100, max 1000"},
            }
        ),
        handler=_list_contacts,
    ),
    Tool(
        name="read_messages",
        description=(
            "Read stored messages, oldest first, one line each with time, conversation, sender "
            "and message id. Use it to summarise or analyse conversations. With no time given, "
            "covers the last 24 hours (or all time when searching). `conversation` is a channel "
            "name (e.g. 'Public', '#test'), channel key, contact name or key prefix; omit it for "
            "every conversation. `search` uses the app's search syntax: free text plus optional "
            "user:<name> channel:<name> region:<name> terms."
        ),
        input_schema=_schema(
            {
                "conversation": {"type": "string"},
                "conversation_type": {"type": "string", "enum": ["channel", "contact"]},
                "type": {
                    "type": "string",
                    "enum": ["channel", "dm"],
                    "description": "Restrict to channel messages or DMs when no conversation is given",
                },
                "hours": {"type": "number", "description": "Look back this many hours"},
                **_WHEN,
                "search": {"type": "string"},
                "include_outgoing": {"type": "boolean", "description": "Default true"},
                "limit": {"type": "integer", "description": "Default 300, max 2000"},
            }
        ),
        handler=_read_messages,
    ),
    Tool(
        name="send_channel_message",
        description=(
            "Transmit a message on a mesh channel over the radio. Everyone on the channel will "
            "see it. Keep it short: one mesh message carries about 140 characters; send several "
            "messages for longer text."
        ),
        input_schema=_schema(
            {
                "channel": {"type": "string", "description": "Channel name or key"},
                "text": {"type": "string"},
            },
            ["channel", "text"],
        ),
        handler=_send_channel_message,
        writes=True,
        summarize=lambda a: f"Send on {a.get('channel')}: “{a.get('text')}”",
    ),
    Tool(
        name="send_direct_message",
        description="Transmit a direct message to one contact over the radio (about 140 characters max).",
        input_schema=_schema(
            {
                "contact": {"type": "string", "description": "Contact name or public key prefix"},
                "text": {"type": "string"},
            },
            ["contact", "text"],
        ),
        handler=_send_direct_message,
        writes=True,
        summarize=lambda a: f"DM {a.get('contact')}: “{a.get('text')}”",
    ),
    Tool(
        name="get_statistics",
        description=(
            "Aggregated mesh statistics (message and packet counts, busiest nodes and channels, "
            "hop and path data, clock drift, region adoption, live-feed comparison). Pass "
            "`section` to get one top-level section only; call without it once to see them."
        ),
        input_schema=_schema({"section": {"type": "string"}}),
        handler=_get_statistics,
    ),
    Tool(
        name="list_scheduled_tasks",
        description="Assistant scheduled tasks (one-shot or recurring sends and prompts).",
        input_schema=_schema({}),
        handler=_list_tasks,
    ),
    Tool(
        name="create_scheduled_task",
        description=(
            "Schedule work for later. kind='message' sends fixed `text` to a `channel` or "
            "`contact` at the time (no AI needed then). kind='prompt' runs you, unattended, on "
            "`prompt` at the time — e.g. 'summarise the last 24h of Public and post the summary "
            "on #summary'. Give either `run_at` (one-shot, ISO 8601, no offset = operator's time "
            "zone) or `cron` (5 fields, minute hour day-of-month month day-of-week, where "
            "day-of-week 0 = Monday). Recurring tasks use `timezone` (default the operator's)."
        ),
        input_schema=_schema(
            {
                "name": {"type": "string"},
                "kind": {"type": "string", "enum": ["message", "prompt"]},
                "run_at": {"type": "string"},
                "cron": {"type": "string"},
                "timezone": {"type": "string", "description": "IANA zone, e.g. America/Toronto"},
                "channel": {"type": "string"},
                "contact": {"type": "string"},
                "text": {"type": "string"},
                "prompt": {"type": "string"},
            },
            ["name", "kind"],
        ),
        handler=_create_task,
        writes=True,
        summarize=lambda a: (
            f"Schedule “{a.get('name')}” ({a.get('cron') or a.get('run_at')}): "
            + (
                f"send to {a.get('channel') or a.get('contact')} “{a.get('text')}”"
                if a.get("kind") == "message"
                else f"run prompt “{_short(a.get('prompt') or '', 160)}”"
            )
        ),
    ),
    Tool(
        name="set_scheduled_task_enabled",
        description="Enable or disable a scheduled task by id.",
        input_schema=_schema(
            {"task_id": {"type": "string"}, "enabled": {"type": "boolean"}}, ["task_id", "enabled"]
        ),
        handler=_set_task_enabled,
        writes=True,
        summarize=lambda a: f"{'Enable' if a.get('enabled') else 'Disable'} task {a.get('task_id')}",
    ),
    Tool(
        name="delete_scheduled_task",
        description="Delete a scheduled task by id.",
        input_schema=_schema({"task_id": {"type": "string"}}, ["task_id"]),
        handler=_delete_task,
        writes=True,
        summarize=lambda a: f"Delete task {a.get('task_id')}",
    ),
    Tool(
        name="get_bot_authoring_guide",
        description="How to write a bot for this server (API, triggers, scope). Read before create_bot.",
        input_schema=_schema({}),
        handler=_bot_guide,
    ),
    Tool(
        name="list_bots",
        description=(
            "Bots installed on this server (built-in and custom): id, enabled state, runs in the "
            "last 24 hours, and what triggers each one (commands, every message, cron, events, "
            "webhooks)."
        ),
        input_schema=_schema({}),
        handler=_list_bots,
    ),
    Tool(
        name="get_bot",
        description=(
            "One bot in full: settings (secrets redacted), scope, cooldowns, triggers, errors "
            "and its 10 latest runs. `bot` is an id or name. Set include_code for the source."
        ),
        input_schema=_schema(
            {"bot": {"type": "string"}, "include_code": {"type": "boolean"}}, ["bot"]
        ),
        handler=_get_bot,
    ),
    Tool(
        name="get_bot_stats",
        description=(
            "How much each bot was used over a window: runs split into commands (someone "
            "invoked it), passive (it ran on every message), scheduled and other, with "
            "replies, errors, distinct users and top triggers, plus totals. Use it for any "
            "question about bot usage or reliability."
        ),
        input_schema=_schema(
            {
                "window": {
                    "type": "string",
                    "enum": list(_BOT_STATS_WINDOWS),
                    "description": "Default 24h",
                }
            }
        ),
        handler=_get_bot_stats,
    ),
    Tool(
        name="create_bot",
        description=(
            "Create a custom bot from Python source (see get_bot_authoring_guide). The code is "
            "validated on save. Starts disabled unless enabled=true."
        ),
        input_schema=_schema(
            {
                "name": {"type": "string"},
                "description": {"type": "string"},
                "code": {"type": "string"},
                "enabled": {"type": "boolean"},
            },
            ["name", "code"],
        ),
        handler=_create_bot,
        writes=True,
        summarize=lambda a: (
            f"Create bot “{a.get('name')}”{' (enabled)' if a.get('enabled') else ''}:\n{a.get('code')}"
        ),
    ),
    Tool(
        name="list_api_endpoints",
        description=(
            "List this server's REST endpoints (method, path, summary), grouped by area, to find "
            "one for a job no other tool covers: radio config, repeaters, rooms, telemetry, "
            "traces, contacts, channels, settings, bots, fanout integrations, packets, push, "
            "live feed, and more. Many areas have their own stats or history endpoints."
        ),
        input_schema=_schema(
            {
                "filter": {
                    "type": "string",
                    "description": "Area name or substring of the path or summary, e.g. 'bots'",
                }
            }
        ),
        handler=_list_api_endpoints,
    ),
    Tool(
        name="describe_api_endpoint",
        description="Full parameter and request-body schema of one endpoint before calling it.",
        input_schema=_schema(
            {"method": {"type": "string"}, "path": {"type": "string"}}, ["method", "path"]
        ),
        handler=_describe_api_endpoint,
    ),
    Tool(
        name="call_api",
        description=(
            "Call one of this server's REST endpoints in-process. GET only reads; any other "
            "method changes something (and may transmit over the radio), so be deliberate. "
            "Fill path parameters into `path` (e.g. /api/contacts/abcd.../repeater/status)."
        ),
        input_schema=_schema(
            {
                "method": {"type": "string", "enum": ["GET", "POST", "PATCH", "PUT", "DELETE"]},
                "path": {"type": "string"},
                "query": {"type": "object", "description": "Query string parameters"},
                "body": {"description": "JSON request body"},
            },
            ["method", "path"],
        ),
        handler=_call_api,
        writes=_call_api_writes,
        summarize=lambda a: (
            f"{(a.get('method') or 'GET').upper()} {a.get('path')}"
            + (f" {json.dumps(a.get('body'), ensure_ascii=False)[:500]}" if a.get("body") else "")
        ),
    ),
]

TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


def tool_definitions() -> list[dict[str, Any]]:
    return [tool.definition() for tool in TOOLS]


async def execute_tool(ctx: ToolContext, name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    """Run one tool. Returns (result text, is_error)."""
    tool = TOOLS_BY_NAME.get(name)
    if tool is None:
        return f"Unknown tool {name!r}", True
    try:
        text = await tool.handler(ctx, tool_input or {})
    except ToolError as exc:
        return str(exc), True
    except Exception as exc:  # a bug or an unexpected failure: tell the model, log it
        logger.exception("Assistant tool %s failed", name)
        return f"Tool failed unexpectedly: {type(exc).__name__}: {exc}", True
    if tool.changes_something(tool_input or {}):
        _announce_change(name)
    return text, False


def _announce_change(tool_name: str) -> None:
    """Tell open browsers that the assistant changed something, so they refetch.

    Many endpoints the assistant can reach (mark-all-read, favorites, mute,
    settings...) assume the browser that called them updates its own state and
    broadcast nothing. When the assistant is the caller, no browser knows.
    """
    from app.websocket import broadcast_event

    try:
        broadcast_event("data_changed", {"source": "assistant", "tool": tool_name}, realtime=False)
    except Exception:
        logger.debug("Could not announce assistant change", exc_info=True)
