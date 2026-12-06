"""Scheduled assistant tasks: validation, next-run computation, the ticker, execution.

Two kinds:

- ``message`` — send a fixed text to a channel or contact. No AI call happens at
  fire time, so it costs nothing and works without an API key.
- ``prompt`` — run the assistant on a prompt in a fresh conversation (origin
  ``task``). It runs unattended, so actions that would normally wait for the
  operator's approval are allowed: creating the task is the approval, and the
  task (and its own creation by the assistant) was itself an approved action.

A task fires once (``run_at``) or on a cron expression (``app/bots/cron.py``
grammar, **day-of-week 0 = Monday**) evaluated in the task's own time zone.
``next_run_at`` is stored so the ticker only has to compare integers; a one-shot
task disables itself after it runs.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.bots.cron import CronParseError, parse_cron
from app.models import AssistantTask
from app.repository import ChannelRepository, ContactRepository
from app.repository.assistant import AssistantTaskRepository

logger = logging.getLogger(__name__)

TICK_SECONDS = 20
# A one-shot task whose time passed while the server was down still runs if it is
# at most this late; older ones are marked missed instead of firing out of context.
MAX_LATENESS_SECONDS = 6 * 3600


class TaskValidationError(ValueError):
    pass


def resolve_timezone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TaskValidationError(f"Unknown time zone {name!r}") from exc


def compute_next_run(
    task: AssistantTask | dict[str, Any], *, after: float | None = None
) -> int | None:
    """Next fire time (unix seconds) strictly after ``after``, or None when done."""
    data = task.model_dump() if isinstance(task, AssistantTask) else task
    now = time.time() if after is None else after
    cron = data.get("cron")
    if cron:
        tz = resolve_timezone(data.get("timezone"))
        nxt = parse_cron(cron).next_fire(datetime.fromtimestamp(now, tz))
        return int(nxt.timestamp()) if nxt else None
    run_at = data.get("run_at")
    if run_at and run_at > now - MAX_LATENESS_SECONDS and not data.get("last_run_at"):
        return int(run_at)
    return None


async def validate_task_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Check a full task definition; returns it normalised (target key resolved)."""
    kind = data.get("kind")
    if kind not in ("message", "prompt"):
        raise TaskValidationError("kind must be 'message' or 'prompt'")
    cron = (data.get("cron") or "").strip() or None
    run_at = data.get("run_at")
    if bool(cron) == bool(run_at):
        raise TaskValidationError("Give exactly one of cron (recurring) or run_at (one-shot)")
    if cron:
        try:
            parse_cron(cron)
        except CronParseError as exc:
            raise TaskValidationError(f"Invalid cron expression: {exc}") from exc
    resolve_timezone(data.get("timezone"))
    data["cron"] = cron
    if kind == "message":
        if not (data.get("text") or "").strip():
            raise TaskValidationError("A message task needs the text to send")
        target_type = data.get("target_type")
        target_key = (data.get("target_key") or "").strip()
        if target_type == "channel":
            channel = await ChannelRepository.get_by_key(target_key.upper())
            if channel is None:
                raise TaskValidationError(f"Unknown channel key {target_key!r}")
            data["target_key"] = channel.key
        elif target_type == "contact":
            contact = await ContactRepository.get_by_key_or_prefix(target_key.lower())
            if contact is None or len(contact.public_key) < 64:
                raise TaskValidationError(f"Unknown contact {target_key!r}")
            data["target_key"] = contact.public_key
        else:
            raise TaskValidationError("A message task needs target_type 'channel' or 'contact'")
    elif not (data.get("prompt") or "").strip():
        raise TaskValidationError("A prompt task needs the prompt to run")
    return data


async def create_task(**fields: Any) -> AssistantTask:
    data = await validate_task_fields(dict(fields))
    data["next_run_at"] = compute_next_run(data) if data.get("enabled", True) else None
    if data.get("run_at") and data["next_run_at"] is None and data.get("enabled", True):
        raise TaskValidationError("run_at is in the past")
    return await AssistantTaskRepository.create(**data)


async def update_task(task_id: str, **changes: Any) -> AssistantTask:
    task = await AssistantTaskRepository.get(task_id)
    if task is None:
        raise KeyError(task_id)
    data = task.model_dump()
    data.update({k: v for k, v in changes.items() if v is not None})
    # Switching schedule type: the newly given field wins.
    if changes.get("cron"):
        data["run_at"] = None
    elif changes.get("run_at"):
        data["cron"] = None
        data["last_run_at"] = None
    data = await validate_task_fields(data)
    data["next_run_at"] = compute_next_run(data) if data["enabled"] else None
    updated = await AssistantTaskRepository.update(
        task_id,
        **{
            key: data[key]
            for key in (
                "name",
                "cron",
                "run_at",
                "timezone",
                "target_type",
                "target_key",
                "text",
                "prompt",
                "enabled",
                "next_run_at",
                "last_run_at",
            )
        },
    )
    assert updated is not None
    return updated


async def describe_target(task: AssistantTask) -> str | None:
    if task.target_type == "channel" and task.target_key:
        channel = await ChannelRepository.get_by_key(task.target_key)
        return channel.name if channel else task.target_key
    if task.target_type == "contact" and task.target_key:
        contact = await ContactRepository.get_by_key(task.target_key)
        return (contact.name if contact else None) or task.target_key[:12]
    return None


async def with_target_name(task: AssistantTask) -> AssistantTask:
    return task.model_copy(update={"target_name": await describe_target(task)})


async def run_task(task: AssistantTask) -> str:
    """Execute one task now. Returns a short result line (also stored)."""
    from app.assistant.engine import assistant_engine
    from app.assistant.tools import send_channel_text, send_direct_text

    if task.kind == "message":
        if task.target_type == "channel":
            return await send_channel_text(task.target_key or "", task.text or "")
        return await send_direct_text(task.target_key or "", task.text or "")

    conversation_id, outcome = await assistant_engine.run_prompt_task(task)
    await AssistantTaskRepository.update(task.id, last_conversation_id=conversation_id)
    return outcome


class TaskScheduler:
    """One ticker for every assistant task (independent of the bot engine)."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running: set[str] = set()

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Assistant task tick failed")
            await asyncio.sleep(TICK_SECONDS)

    async def tick(self, now: float | None = None) -> None:
        current = time.time() if now is None else now
        for task in await AssistantTaskRepository.due(int(current)):
            if task.id in self._running:
                continue
            # Schedule the next run before firing so a slow prompt run never fires twice.
            next_run = compute_next_run(
                task.model_copy(update={"last_run_at": int(current)}), after=current
            )
            await AssistantTaskRepository.update(
                task.id,
                next_run_at=next_run,
                enabled=task.enabled if task.cron else False,
            )
            if not task.cron and task.run_at and task.run_at < current - MAX_LATENESS_SECONDS:
                await AssistantTaskRepository.update(
                    task.id, last_run_at=int(current), last_result="Missed (server was offline)"
                )
                continue
            self._running.add(task.id)
            asyncio.create_task(self._fire(task, int(current)))

    async def _fire(self, task: AssistantTask, fired_at: int) -> None:
        try:
            result = await run_task(task)
        except Exception as exc:
            logger.warning("Assistant task %s (%s) failed: %s", task.id, task.name, exc)
            result = f"Failed: {exc}"
        finally:
            self._running.discard(task.id)
        await AssistantTaskRepository.update(
            task.id, last_run_at=fired_at, last_result=result[:500]
        )
        logger.info("Assistant task %s (%s): %s", task.id, task.name, result[:200])


task_scheduler = TaskScheduler()
