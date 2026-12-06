"""The assistant's conversation loop.

A manual tool loop over the provider (see ``provider.py``): send the stored
history, store the model's turn verbatim, run the tools it asked for, store the
results, repeat until the model answers without tools.

**Approval.** When the settings require it and a turn asks for any tool that
changes something, the loop stops with that turn as the last stored message. Its
``tool_use`` blocks are then *pending*: derived from the history alone, so a
restart loses nothing. The operator approves (every call runs) or declines
(changing calls get an error result saying so; reads still run), and the loop
resumes. A new message typed while calls are pending declines them first, in the
same user turn, because the API requires every ``tool_use`` to be answered.

**Append-only.** Stored turns are never edited or removed, only appended to, so
the history replays exactly as the model produced it (current Claude models
bind thinking blocks to their conversation). Editing a sent message or
regenerating an answer *supersedes* the tail instead: those rows are stamped
``superseded_at`` and leave the replayed history, while the prefix the model
sees stays byte-identical.

**Stop.** ``stop`` cancels the provider call in flight and makes the loop end
at its next step; a tool that is already running (a radio send, say) finishes
first. Calls the model asked for but that never ran are answered "not run", and
a short assistant note (``provider = "stop"``) closes the turn so the history
keeps alternating and the next message just works. The operator's time zone and clock
ride in a ``<context>`` text block at the start of each user turn instead of the
system prompt, which keeps the system prompt and tool list byte-stable for
prompt caching.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.assistant.provider import (
    AssistantProviderError,
    ProviderConfig,
    config_from_settings,
    get_provider,
)
from app.assistant.tools import TOOLS_BY_NAME, ToolContext, execute_tool, tool_definitions
from app.models import (
    AssistantConversation,
    AssistantMessageRecord,
    AssistantPendingToolCall,
    AssistantTask,
)
from app.repository.assistant import AssistantConversationRepository, AssistantSettingsRepository

logger = logging.getLogger(__name__)

CONTEXT_PREFIX = "<context>"
DECLINED_RESULT = "The operator declined this action. Do not retry it unless they ask."
STOPPED_RESULT = "Not run: the operator stopped this answer."
STOPPED_NOTE = "_Stopped._"
STOP_PROVIDER = "stop"
SUPERSEDED_RESULT = (
    "Not run: the operator sent a new message instead of approving this action. "
    "Do not retry it unless they ask."
)

SYSTEM_PROMPT = """\
You are the assistant built into RemoteTerm, a self-hosted web interface for a MeshCore \
mesh radio node. MeshCore is a LoRa mesh network: companion nodes (people), repeaters, room \
servers and sensors relay short text messages over radio. This server is connected to one \
radio, stores every message and packet it hears, and exposes everything the web UI can do \
through your tools.

You help the operator of this node: summarising and searching conversations, answering \
questions about the mesh from stored data and statistics, sending messages, scheduling work \
for later, writing bots, and changing configuration.

How to work:
- Ground every answer in tool results. Read messages or statistics before summarising them; \
never invent messages, nodes or numbers. Say so when data is missing.
- Each user turn starts with a <context> block giving the operator's current time and time \
zone, and this node's name and key. Interpret times like "at 8pm" or "the past 24h" in that \
zone and show times in it. Messages marked (me) or sent under this node's name came from this \
node: the operator, you, or one of its bots, since bots reply as the node.
- Transmitting uses shared radio airtime and everyone on a channel sees it. Only send, change \
settings or create things when the operator asked for that outcome. One mesh message carries \
about 140 characters, so keep sends short and split longer text into a few messages.
- Some actions wait for the operator to approve them in the chat before they run. If an \
action is declined, accept it and do not try to achieve the same effect another way.
- Pick the tool whose output answers the question directly. When no dedicated tool covers \
it, go to list_api_endpoints straight away (filter by area, e.g. "bots", "telemetry", \
"statistics"): most areas have their own stats, history or detail endpoint. Check the schema \
with describe_api_endpoint, then use call_api. Do not reconstruct numbers from raw messages \
when an endpoint already aggregates them.
- Say what the numbers cover: the time window, the filters, and anything the tool reports as \
partial or truncated. Keep "ran" apart from "used": a bot or integration that reacts to every \
message runs often without anyone asking for it.
- Scheduled tasks: kind "message" for a fixed text at a time, kind "prompt" when work has to \
be done at that time (for example a summary of the day posted to a channel). Cron \
day-of-week numbering is 0 = Monday.
- Reply in concise Markdown. Message ids from read_messages are for your own tool calls; \
mention them only when useful.
"""


def _node_identity() -> str:
    """This node's name and key, so the model knows which messages are its own."""
    try:
        from app.services.radio_runtime import radio_runtime

        info = getattr(radio_runtime.meshcore, "self_info", None) or {}
    except Exception:
        info = {}
    name, key = info.get("name"), str(info.get("public_key") or "")
    if not name and not key:
        return "This node: radio not connected, identity unknown."
    return f"This node: {name or '(unnamed)'}, public key {key[:16] or 'unknown'}."


def _context_block(tz: ZoneInfo, *, extra: str = "") -> dict[str, Any]:
    now = datetime.now(tz)
    offset = now.strftime("%z")
    text = (
        f"{CONTEXT_PREFIX}Operator time: {now.strftime('%A %Y-%m-%d %H:%M')} "
        f"({tz}, UTC{offset[:3]}:{offset[3:]}); unix time {int(now.timestamp())}. "
        f"{_node_identity()}"
        f"{(' ' + extra) if extra else ''}</context>"
    )
    return {"type": "text", "text": text}


def resolve_zone(name: str | None) -> ZoneInfo:
    if name:
        try:
            return ZoneInfo(name)
        except Exception:
            logger.debug("Unknown time zone %r from client; using server zone", name)
    local = datetime.now().astimezone().tzinfo
    key = getattr(local, "key", None)
    if key:
        return ZoneInfo(key)
    return ZoneInfo("UTC")


def is_operator_turn(message: AssistantMessageRecord) -> bool:
    """A user turn carrying text the operator typed (not only tool results)."""
    return message.role == "user" and any(
        block.get("type") == "text" and not str(block.get("text", "")).startswith(CONTEXT_PREFIX)
        for block in message.content
    )


def can_continue(messages: list[AssistantMessageRecord]) -> bool:
    """The last turn is the operator's (or tool results) with no answer yet: a failed run."""
    return bool(messages) and messages[-1].role == "user"


def pending_tool_uses(messages: list[AssistantMessageRecord]) -> list[dict[str, Any]]:
    """``tool_use`` blocks of a trailing assistant turn: the calls still awaiting a result."""
    if not messages or messages[-1].role != "assistant":
        return []
    return [block for block in messages[-1].content if block.get("type") == "tool_use"]


def _final_text(content: list[dict[str, Any]]) -> str:
    return "\n".join(
        block.get("text", "") for block in content if block.get("type") == "text"
    ).strip()


def _portable(block: dict[str, Any]) -> dict[str, Any] | None:
    """A block in the plain form every provider accepts, or None to leave it out."""
    kind = block.get("type")
    if kind == "text":
        text = block.get("text") or ""
        return {"type": "text", "text": text} if text.strip() else None
    if kind == "tool_use":
        return {
            "type": "tool_use",
            "id": block.get("id"),
            "name": block.get("name"),
            "input": block.get("input") or {},
        }
    return None  # thinking, redacted_thinking, gemini_part: bound to their provider


def replay_messages(
    history: list[AssistantMessageRecord], provider_name: str
) -> list[dict[str, Any]]:
    """The stored history as request messages for ``provider_name``.

    Turns replay verbatim, with one exception: an assistant turn written by
    another provider (after the operator switched provider mid-conversation) is
    sent in a portable form: only its text and tool calls, without thinking
    blocks, signatures or provider-specific parts, which only the provider that
    wrote them accepts. Nothing stored changes.
    """
    messages: list[dict[str, Any]] = []
    for message in history:
        content = message.content
        if message.role == "assistant" and (message.provider or "claude") != provider_name:
            content = [p for p in (_portable(b) for b in content) if p is not None] or [
                {"type": "text", "text": "(no output)"}
            ]
        messages.append({"role": message.role, "content": content})
    return messages


class AssistantStopped(Exception):
    """Raised inside the loop when the operator pressed stop."""


class AssistantEngine:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._busy: set[str] = set()
        self._stop_requested: set[str] = set()
        self._inflight: dict[str, asyncio.Future[Any]] = {}

    def _lock(self, conversation_id: str) -> asyncio.Lock:
        lock = self._locks.get(conversation_id)
        if lock is None:
            lock = self._locks[conversation_id] = asyncio.Lock()
        return lock

    def is_busy(self, conversation_id: str) -> bool:
        return conversation_id in self._busy

    def stop(self, conversation_id: str) -> bool:
        """Ask the running answer to stop. False when nothing is running."""
        if conversation_id not in self._busy:
            return False
        self._stop_requested.add(conversation_id)
        call = self._inflight.get(conversation_id)
        if call is not None and not call.done():
            call.cancel()
        return True

    def _check_stop(self, conversation_id: str) -> None:
        if conversation_id in self._stop_requested:
            raise AssistantStopped

    async def get_conversation(self, conversation_id: str) -> AssistantConversation | None:
        summary = await AssistantConversationRepository.get(conversation_id)
        if summary is None:
            return None
        messages = await AssistantConversationRepository.get_messages(conversation_id)
        pending = []
        for block in pending_tool_uses(messages):
            tool = TOOLS_BY_NAME.get(block.get("name", ""))
            tool_input = block.get("input") or {}
            pending.append(
                AssistantPendingToolCall(
                    id=block.get("id", ""),
                    name=block.get("name", ""),
                    input=tool_input,
                    summary=tool.summary(tool_input) if tool else block.get("name", ""),
                    needs_approval=tool.changes_something(tool_input) if tool else False,
                )
            )
        return AssistantConversation(
            **summary.model_dump(),
            messages=messages,
            pending_tool_calls=pending,
            busy=self.is_busy(conversation_id),
            can_continue=not self.is_busy(conversation_id) and can_continue(messages),
        )

    async def _settings(self) -> tuple[str, ProviderConfig, bool, int, str]:
        raw = await AssistantSettingsRepository.get_raw()
        provider_name, config = config_from_settings(raw)
        return (
            provider_name,
            config,
            bool(raw.get("require_approval", True)),
            int(raw.get("max_tool_rounds") or 25),
            (raw.get("custom_instructions") or "").strip(),
        )

    async def _results_for(
        self,
        tool_uses: list[dict[str, Any]],
        ctx: ToolContext,
        *,
        approved: bool,
        declined_text: str = DECLINED_RESULT,
    ) -> list[dict[str, Any]]:
        results = []
        for block in tool_uses:
            name = block.get("name", "")
            tool_input = block.get("input") or {}
            tool = TOOLS_BY_NAME.get(name)
            if not approved and (tool is None or tool.changes_something(tool_input)):
                text, is_error = declined_text, True
            else:
                text, is_error = await execute_tool(ctx, name, tool_input)
            result: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": block.get("id"),
                "content": text or "(no output)",
            }
            if is_error:
                result["is_error"] = True
            results.append(result)
        return results

    async def _run_loop(
        self, conversation_id: str, ctx: ToolContext, *, require_approval: bool
    ) -> None:
        provider_name, config, _, max_rounds, custom = await self._settings()
        provider = get_provider(provider_name)
        system = SYSTEM_PROMPT
        if custom:
            system += f"\nOperator's standing instructions:\n{custom}\n"
        tools = tool_definitions()
        for _ in range(max_rounds):
            self._check_stop(conversation_id)
            history = await AssistantConversationRepository.get_messages(conversation_id)
            call = asyncio.ensure_future(
                provider.complete(
                    config=config,
                    system=system,
                    tools=tools,
                    messages=replay_messages(history, provider_name),
                )
            )
            self._inflight[conversation_id] = call
            try:
                turn = await call
            except asyncio.CancelledError:
                if conversation_id in self._stop_requested and call.cancelled():
                    raise AssistantStopped from None
                raise
            finally:
                self._inflight.pop(conversation_id, None)
            content = turn.content or [{"type": "text", "text": "(no response)"}]
            await AssistantConversationRepository.append_message(
                conversation_id, "assistant", content, provider=provider_name
            )
            tool_uses = [block for block in content if block.get("type") == "tool_use"]
            if turn.stop_reason != "tool_use" or not tool_uses:
                return
            self._check_stop(conversation_id)
            needs_approval = any(
                TOOLS_BY_NAME[b["name"]].changes_something(b.get("input") or {})
                for b in tool_uses
                if b.get("name") in TOOLS_BY_NAME
            )
            if require_approval and needs_approval and not ctx.unattended:
                return  # paused: the operator approves or declines from the chat
            results = await self._results_for(tool_uses, ctx, approved=True)
            await AssistantConversationRepository.append_message(conversation_id, "user", results)
        logger.info("Assistant conversation %s hit the tool-round limit", conversation_id)

    async def _close_stopped(self, conversation_id: str) -> None:
        """Leave a stopped conversation alternating: answer open calls, add a note."""
        history = await AssistantConversationRepository.get_messages(conversation_id)
        open_calls = pending_tool_uses(history)
        if open_calls:
            await AssistantConversationRepository.append_message(
                conversation_id,
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": block.get("id"),
                        "content": STOPPED_RESULT,
                        "is_error": True,
                    }
                    for block in open_calls
                ],
            )
        elif history and history[-1].role == "assistant":
            return  # the answer had already finished
        await AssistantConversationRepository.append_message(
            conversation_id,
            "assistant",
            [{"type": "text", "text": STOPPED_NOTE}],
            provider=STOP_PROVIDER,
        )

    async def _guarded(self, conversation_id: str, work) -> None:
        self._busy.add(conversation_id)
        self._stop_requested.discard(conversation_id)
        try:
            await work()
        except AssistantStopped:
            await self._close_stopped(conversation_id)
        finally:
            self._busy.discard(conversation_id)
            self._stop_requested.discard(conversation_id)

    async def send_user_message(
        self, conversation_id: str, text: str, timezone: str | None = None
    ) -> None:
        tz = resolve_zone(timezone)
        ctx = ToolContext(timezone=tz)
        async with self._lock(conversation_id):

            async def work() -> None:
                await self._append_operator_text(conversation_id, text, tz, ctx)
                _, _, require_approval, _, _ = await self._settings()
                await self._run_loop(conversation_id, ctx, require_approval=require_approval)

            await self._guarded(conversation_id, work)

    async def _append_operator_text(
        self, conversation_id: str, text: str, tz: ZoneInfo, ctx: ToolContext
    ) -> None:
        history = await AssistantConversationRepository.get_messages(conversation_id)
        content: list[dict[str, Any]] = []
        pending = pending_tool_uses(history)
        if pending:
            content.extend(
                await self._results_for(
                    pending, ctx, approved=False, declined_text=SUPERSEDED_RESULT
                )
            )
        content.append(_context_block(tz))
        content.append({"type": "text", "text": text})
        await AssistantConversationRepository.append_message(conversation_id, "user", content)
        summary = await AssistantConversationRepository.get(conversation_id)
        if summary is not None and not summary.title:
            await AssistantConversationRepository.rename(
                conversation_id, " ".join(text.split())[:80]
            )

    async def edit_message(
        self, conversation_id: str, message_id: int, text: str, timezone: str | None = None
    ) -> None:
        """Replace one of the operator's messages (and everything after it), then answer."""
        tz = resolve_zone(timezone)
        ctx = ToolContext(timezone=tz)
        async with self._lock(conversation_id):

            async def work() -> None:
                history = await AssistantConversationRepository.get_messages(conversation_id)
                target = next((m for m in history if m.id == message_id), None)
                if target is None or not is_operator_turn(target):
                    raise LookupError("That message cannot be edited")
                first = next((m for m in history if is_operator_turn(m)), None)
                await AssistantConversationRepository.supersede_from(conversation_id, message_id)
                if first is not None and first.id == message_id:
                    await AssistantConversationRepository.rename(conversation_id, "")
                await self._append_operator_text(conversation_id, text, tz, ctx)
                _, _, require_approval, _, _ = await self._settings()
                await self._run_loop(conversation_id, ctx, require_approval=require_approval)

            await self._guarded(conversation_id, work)

    async def retry(self, conversation_id: str, timezone: str | None = None) -> None:
        """Run the loop again after a failed or interrupted answer (nothing is replaced)."""
        tz = resolve_zone(timezone)
        ctx = ToolContext(timezone=tz)
        async with self._lock(conversation_id):

            async def work() -> None:
                history = await AssistantConversationRepository.get_messages(conversation_id)
                if not can_continue(history):
                    raise LookupError("There is no failed answer to retry")
                _, _, require_approval, _, _ = await self._settings()
                await self._run_loop(conversation_id, ctx, require_approval=require_approval)

            await self._guarded(conversation_id, work)

    async def regenerate(self, conversation_id: str, timezone: str | None = None) -> None:
        """Answer the operator's last message again, replacing the previous answer."""
        tz = resolve_zone(timezone)
        ctx = ToolContext(timezone=tz)
        async with self._lock(conversation_id):

            async def work() -> None:
                history = await AssistantConversationRepository.get_messages(conversation_id)
                last = next(
                    (i for i in range(len(history) - 1, -1, -1) if is_operator_turn(history[i])),
                    None,
                )
                if last is None:
                    raise LookupError("There is no message to answer again")
                if last + 1 < len(history):
                    await AssistantConversationRepository.supersede_from(
                        conversation_id, history[last + 1].id
                    )
                _, _, require_approval, _, _ = await self._settings()
                await self._run_loop(conversation_id, ctx, require_approval=require_approval)

            await self._guarded(conversation_id, work)

    async def resolve_pending(
        self, conversation_id: str, approve: bool, timezone: str | None = None
    ) -> None:
        tz = resolve_zone(timezone)
        ctx = ToolContext(timezone=tz)
        async with self._lock(conversation_id):

            async def work() -> None:
                history = await AssistantConversationRepository.get_messages(conversation_id)
                pending = pending_tool_uses(history)
                if not pending:
                    raise LookupError("Nothing is waiting for approval in this conversation")
                results = await self._results_for(pending, ctx, approved=approve)
                await AssistantConversationRepository.append_message(
                    conversation_id, "user", results
                )
                _, _, require_approval, _, _ = await self._settings()
                await self._run_loop(conversation_id, ctx, require_approval=require_approval)

            await self._guarded(conversation_id, work)

    async def run_prompt_task(self, task: AssistantTask) -> tuple[str, str]:
        """Run a scheduled prompt unattended in a new conversation. Returns (id, outcome)."""
        tz = resolve_zone(task.timezone)
        stamp = datetime.now(tz).strftime("%Y-%m-%d %H:%M")
        conversation = await AssistantConversationRepository.create(
            f"{task.name} · {stamp}", origin="task", task_id=task.id
        )
        ctx = ToolContext(timezone=tz, unattended=True)
        content = [
            _context_block(
                tz,
                extra=(
                    f"This is the scheduled task {task.name!r} running unattended: nobody is "
                    "watching and nothing waits for approval. Do the work with your tools, then "
                    "end with a short report of what you did."
                ),
            ),
            {"type": "text", "text": task.prompt or ""},
        ]
        await AssistantConversationRepository.append_message(conversation.id, "user", content)

        async def work() -> None:
            await self._run_loop(conversation.id, ctx, require_approval=False)

        async with self._lock(conversation.id):
            try:
                await self._guarded(conversation.id, work)
            except AssistantProviderError as exc:
                return conversation.id, f"Failed: {exc}"
        messages = await AssistantConversationRepository.get_messages(conversation.id)
        last = next((m for m in reversed(messages) if m.role == "assistant"), None)
        outcome = _final_text(last.content) if last else ""
        return conversation.id, ("Done: " + " ".join(outcome.split())[:300]) if outcome else "Done"


assistant_engine = AssistantEngine()
