"""The bot engine: loads DB bots, matches triggers, runs handlers, sends replies.

One singleton (``bot_engine``) is started from the app lifespan, fed decoded
messages and contact upserts from ``broadcast_event`` (the same tap the fanout
bus uses), and runs three periodic concerns on a single ticker: bot cron
triggers, standalone scheduled messages, and feed polling.

Ordering / limits (engine settings, Bots › Engine tab):

* keyword triggers pass through banned-sender, hop, scope, prefix/mention,
  admin, global-reply and per-user limiters, then per-bot cooldowns (with a
  short queue window) before running;
* catch-all ``on_message`` handlers and legacy ``def bot(...)`` bots only pass
  moderation/scope gates — they see every in-scope message, exactly like the
  historical fanout bots, and do their own filtering;
* ``on_unmatched`` fallbacks run only for a DM that no in-scope bot's keyword
  matched (a match blocked by a limiter still counts), only from the contacts
  the bot's own setting lists, and pass the same limiters as keywords — this is
  how tinyllm answers listed contacts without ``ask``;
* room-server posts are their own conversation kind (``msg.is_room``), gated by
  the bot's ``scope.rooms`` selection — the same shape as ``scope.channels``, so
  a bot can answer in one room and ignore another — and answered back into the
  room rather than to whoever posted; rooms are opt-in, so a bot answers in the
  rooms it names and in no other;
* every outgoing bot send is serialized behind a TX-spacing lock.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.bot_scope import no_rooms
from app.bots.api import BotContext, BotMessage, contact_listed
from app.bots.cron import CronSchedule, parse_cron
from app.bots.moderation import apply_profanity_mode, is_banned_sender
from app.bots.runtime import BotCodeError, LoadedCode, call_handler, call_legacy, load_bot_code
from app.bots.translate import Translator, detect_language
from app.compression import is_framed_payload
from app.models import Bot, BotEngineSettings, BotLogEntry, BotTestRequest, BotTestResponse

logger = logging.getLogger(__name__)

# How long one bot run may take: each bot's own timeout_seconds, kept in range.
BOT_EXECUTION_TIMEOUT = 10.0
BOT_TIMEOUT_MIN = 1.0
BOT_TIMEOUT_MAX = 120.0


def bot_time_limit(bot: Bot) -> float:
    try:
        value = float(bot.timeout_seconds)
    except (TypeError, ValueError):
        return BOT_EXECUTION_TIMEOUT
    return min(BOT_TIMEOUT_MAX, max(BOT_TIMEOUT_MIN, value))


SETTLE_DELAY_SECONDS = 2.0
TICK_SECONDS = 15.0
LOG_RING_SIZE = 500
MAX_TRACKED_USERS = 1000
# Run trigger for ``@bot.on_unmatched``: a DM no bot's keyword claimed, from a
# contact listed in the bot's settings.
UNMATCHED_TRIGGER = "unmatched"

# The #bots etiquette: every bot answers "!bots" and gives a way to reach its
# author, so "!bots" and "!author" match even when the node's command prefix is
# something else or empty, and whatever the mention mode says. Nothing else
# bypasses those gates.
UNIVERSAL_COMMAND_RE = re.compile(r"!(?:bots|author)(?:\s|$)", re.IGNORECASE)

_bot_executor = ThreadPoolExecutor(max_workers=32, thread_name_prefix="botws_")

# path_len the companion protocol reports for a direct-routed packet.
DIRECT_ROUTED_PATH_LEN = 0xFF


@dataclass
class _Route:
    """How a message reached us, as far as the stored copies can tell."""

    path: str | None = None
    hops: int | None = None
    bytes_per_hop: int | None = None
    direct_routed: bool = False


def _is_direct_routed_packet(raw: bytes) -> bool:
    from app.decoder import RouteType, parse_packet

    info = parse_packet(raw)
    return info is not None and info.route_type in (RouteType.DIRECT, RouteType.TRANSPORT_DIRECT)


def _resolve_route(paths: Any, raw_packets: list[bytes]) -> _Route:
    """Work out the route from a message's stored paths and raw packets.

    Three kinds of copy reach the store, and only the first carries the route:
    - the raw RX-log packet: path bytes for a flood, an empty path for a
      zero-hop neighbour *and* for a direct-routed packet (each repeater strips
      its own hash as it forwards), told apart only by the packet's route type;
    - the radio's own decrypted copy (CONTACT_MSG_RECV / CHANNEL_MSG_RECV):
      no path at all, so no paths entry;
    - a companion 0xFF path_len: direct-routed, hop count unknown.
    """
    entries = [p for p in paths or [] if isinstance(p, dict)]
    for entry in entries:
        hex_path = entry.get("path")
        if isinstance(hex_path, str) and hex_path:
            raw_len = entry.get("path_len")
            hops = raw_len if isinstance(raw_len, int) and raw_len > 0 else len(hex_path) // 2
            path_bytes = len(hex_path) // 2
            per_hop = path_bytes // hops if hops and path_bytes % hops == 0 else None
            return _Route(
                path=hex_path,
                hops=hops,
                bytes_per_hop=per_hop if per_hop in (1, 2, 3) else None,
            )
    if any(entry.get("path_len") == DIRECT_ROUTED_PATH_LEN for entry in entries):
        return _Route(path="", direct_routed=True)
    try:
        if any(_is_direct_routed_packet(raw) for raw in raw_packets):
            return _Route(path="", direct_routed=True)
    except Exception:
        logger.debug("Could not read a raw packet's route type", exc_info=True)
    if entries:
        # A heard copy with an empty path that was not direct-routed.
        raw_len = entries[0].get("path_len")
        return _Route(path="", hops=raw_len if isinstance(raw_len, int) else 0)
    # Only the radio's decrypted copy so far: the route is unknown, not direct.
    return _Route()


async def _refresh_route(msg: BotMessage) -> None:
    """Re-read the route once the other copies of the message have landed.

    The radio's decrypted copy often reaches the store before the raw RX-log
    packet; the bot event fires on that first copy, so it carries no path.
    By the time the settle delay ends the raw copy has been folded onto the
    stored message, adding its path and linking its raw packet.
    """
    if msg.message_id is None:
        return
    try:
        from app.repository import MessageRepository, RawPacketRepository

        stored = await MessageRepository.get_by_id(msg.message_id)
        if stored is None:
            return
        paths = [p.model_dump() for p in stored.paths or []]
        raw_packets = await RawPacketRepository.get_data_by_message_id(msg.message_id)
    except Exception:
        logger.debug("Could not refresh route of message %s", msg.message_id, exc_info=True)
        return
    route = _resolve_route(paths, raw_packets)
    if route.path is None and msg.path is not None:
        return  # nothing new; keep what the event carried
    msg.path = route.path
    msg.hops = route.hops
    msg.path_bytes_per_hop = route.bytes_per_hop
    msg.direct_routed = route.direct_routed


@dataclass
class LoadedBot:
    """A DB bot row plus its executed code, ready to dispatch."""

    record: Bot
    code: LoadedCode | None
    load_error: str | None = None
    cron_next: dict[str, datetime] = field(default_factory=dict)
    last_run_monotonic: float = 0.0
    user_cooldowns: OrderedDict[str, float] = field(default_factory=OrderedDict)
    queued_users: set[str] = field(default_factory=set)

    @property
    def keyword_map(self) -> list[tuple[tuple[str, ...], Any]]:
        """(keywords, handler) pairs — UI keywords route to generic handlers.

        A UI keyword the code already declares is dropped rather than mapped:
        dispatch stops at the first matching pair, and a bot's generic pair can
        sit ahead of a *later* handler's declared words, so mapping it would let
        an extra keyword hijack a sibling command (adding ``kp`` to solar would
        answer with the solar summary instead of the aurora handler's report).
        The code owns the words it declares.
        """
        if self.code is None:
            return []
        pairs: list[tuple[tuple[str, ...], Any]] = []
        declared = {kw for trig in self.code.collector.keywords for kw in trig.keywords}
        ui_keywords: list[str] = []
        for trig in self.record.ui_triggers:
            if trig.get("kind") != "keyword":
                continue
            spec = trig.get("spec", "").strip().lower()
            if spec and spec not in declared and spec not in ui_keywords:
                ui_keywords.append(spec)
        for trig in self.code.collector.keywords:
            if trig.keywords:
                pairs.append((trig.keywords, trig.handler))
            elif ui_keywords:
                pairs.append((tuple(ui_keywords), trig.handler))
        return pairs

    def cron_entries(self) -> list[tuple[str, str, Any]]:
        """(cache_key, expression, handler) for code + UI cron triggers."""
        if self.code is None:
            return []
        entries: list[tuple[str, str, Any]] = []
        generic_handlers = [t.handler for t in self.code.collector.crons if not t.expression]
        for idx, trig in enumerate(self.code.collector.crons):
            if trig.expression:
                entries.append((f"code:{idx}:{trig.expression}", trig.expression, trig.handler))
        if generic_handlers:
            for t_idx, trig in enumerate(self.record.ui_triggers):
                if trig.get("kind") == "cron" and trig.get("spec", "").strip():
                    expr = trig["spec"].strip()
                    for h_idx, handler in enumerate(generic_handlers):
                        entries.append((f"ui:{t_idx}:{h_idx}:{expr}", expr, handler))
        return entries


class BotEngine:
    """Singleton owning all loaded bots, limits, and the periodic ticker."""

    def __init__(self) -> None:
        self.bots: dict[str, LoadedBot] = {}
        self.settings = BotEngineSettings()
        self.disabled_until_restart = False
        self.log_ring: deque[BotLogEntry] = deque(maxlen=LOG_RING_SIZE)
        self._ticker_task: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()
        self._send_lock = asyncio.Lock()
        self._last_send_monotonic = 0.0
        self._last_global_accept = 0.0
        self._per_user_accepts: OrderedDict[str, float] = OrderedDict()
        self._known_contact_keys: set[str] = set()
        self._schedule_next: dict[str, datetime] = {}
        self._feed_locks: set[str] = set()
        self.translator = Translator()
        self._started = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> None:
        from app.config import settings as server_settings

        self.settings = await self._load_settings()
        self.translator = Translator(self.settings.default_language)
        if getattr(server_settings, "disable_bots", False):
            self.log("WARN", "engine", "Bots disabled by MESHCORE_DISABLE_BOTS — engine idle")
        await self.reload_all()
        await self._prime_known_contacts()
        self._warm_tinyllm_notes()
        self._ticker_task = asyncio.create_task(self._ticker())
        self._started = True
        self.log("INFO", "engine", f"Bot engine started with {len(self.bots)} bots")

    def _warm_tinyllm_notes(self) -> None:
        """Seed and index the tinyllm notes in the background at startup, so the
        first question does not wait for it (about a second on a Pi)."""
        if self.disabled or not any(
            b.record.enabled
            and b.record.builtin_key == "tinyllm"
            and b.record.settings.get("use_docs", True)
            for b in self.bots.values()
        ):
            return
        from app.bots.bots_utils.tinyllm.llm_docs import docs_index

        async def warm() -> None:
            index = await asyncio.to_thread(docs_index)
            await asyncio.to_thread(index.search, "warm", 1)

        # Fire-and-forget, like other background work: a failure is logged.
        asyncio.create_task(warm())

    async def stop(self) -> None:
        self._started = False
        if self._ticker_task:
            self._ticker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ticker_task
            self._ticker_task = None
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    @property
    def disabled(self) -> bool:
        from app.config import settings as server_settings

        return self.disabled_until_restart or getattr(server_settings, "disable_bots", False)

    async def _load_settings(self) -> BotEngineSettings:
        from app.repository.bots import BotEngineSettingsRepository

        return await BotEngineSettingsRepository.get()

    async def reload_settings(self) -> None:
        self.settings = await self._load_settings()
        self.translator = Translator(self.settings.default_language)

    async def reload_all(self) -> None:
        from app.repository.bots import BotRepository

        records = await BotRepository.get_all()
        loaded: dict[str, LoadedBot] = {}
        for record in records:
            loaded[record.id] = self._load_one(record)
        self.bots = loaded

    def _load_one(self, record: Bot) -> LoadedBot:
        if not record.code.strip():
            return LoadedBot(record=record, code=None, load_error="bot code is empty")
        try:
            code = load_bot_code(record.code)
            return LoadedBot(record=record, code=code)
        except BotCodeError as exc:
            self.log("ERROR", record.name, f"failed to load: {exc}")
            return LoadedBot(record=record, code=None, load_error=str(exc))

    async def reload_bot(self, bot_id: str) -> None:
        from app.repository.bots import BotRepository

        record = await BotRepository.get(bot_id)
        if record is None:
            self.bots.pop(bot_id, None)
            return
        self.bots[bot_id] = self._load_one(record)

    def remove_bot(self, bot_id: str) -> None:
        self.bots.pop(bot_id, None)

    async def _prime_known_contacts(self) -> None:
        from app.database import db

        try:
            async with db.readonly() as conn:
                async with conn.execute("SELECT public_key FROM contacts") as cursor:
                    rows = await cursor.fetchall()
            self._known_contact_keys = {row["public_key"] for row in rows}
        except Exception:
            logger.exception("Failed to prime known contacts for new-contact events")

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    def log(self, level: str, source: str, message: str) -> None:
        entry = BotLogEntry(timestamp=time.time(), level=level, source=source, message=message)
        self.log_ring.append(entry)
        try:
            from app.websocket import ws_manager

            asyncio.get_running_loop()
            asyncio.create_task(ws_manager.broadcast("bot_log", entry.model_dump()))
        except RuntimeError:
            pass  # no running loop (tests calling synchronously)

    # ------------------------------------------------------------------
    # Sending (shared TX spacing across all bots + schedules + feeds)
    # ------------------------------------------------------------------
    async def send_bot_message(
        self,
        *,
        is_dm: bool,
        destination: str | None,
        channel_key: str | None,
        text: str,
        flood_scope_override: str | None,
    ) -> Any:
        """Send one bot message. Returns the stored ``Message``, or None.

        The return value is what lets an image send find the message row it
        created: ``ctx.reply_image`` needs it to anchor the AEIC session, or the
        photo renders as raw ``aei1:`` text in the operator's own conversation
        while the recipient sees the picture. None means nothing was sent (no
        destination, moderation, or a failed send).
        """
        # A framed transport payload is not prose and must not be rewritten. The
        # profanity list is \b-anchored, and basE91 is full of non-word
        # characters, so a payload CAN contain a bare match: censoring it
        # substitutes bytes inside the stream and the receiver decodes a garbage
        # image, while dropping it removes one chunk of an image whose other
        # chunk already went out. Same invariant `encode_outbound` applies.
        if not is_framed_payload(text):
            filtered = apply_profanity_mode(text, self.settings.profanity_mode)
            if filtered is None:
                self.log("WARN", "moderation", "outgoing message dropped by profanity filter")
                return None
            text = filtered

        from fastapi import HTTPException

        from app.models import SendChannelMessageRequest, SendDirectMessageRequest
        from app.routers.messages import send_channel_message, send_direct_message

        async with self._send_lock:
            spacing = max(0.0, self.settings.tx_spacing_seconds)
            elapsed = time.monotonic() - self._last_send_monotonic
            if self._last_send_monotonic > 0 and elapsed < spacing:
                await asyncio.sleep(spacing - elapsed)
            try:
                if is_dm:
                    if not destination:
                        self.log("WARN", "engine", "DM send skipped: no destination key")
                        return None
                    sent = await send_direct_message(
                        SendDirectMessageRequest(destination=destination, text=text)
                    )
                elif channel_key:
                    sent = await send_channel_message(
                        SendChannelMessageRequest(
                            channel_key=channel_key,
                            text=text,
                            flood_scope_override=flood_scope_override,
                        )
                    )
                else:
                    self.log("WARN", "engine", "send skipped: no destination")
                    return None
            except HTTPException as exc:
                self.log("ERROR", "engine", f"send failed: {exc.detail}")
                return None
            except Exception as exc:
                self.log("ERROR", "engine", f"send failed: {exc}")
                return None
            self._last_send_monotonic = time.monotonic()
            return sent

    # ------------------------------------------------------------------
    # Message dispatch
    # ------------------------------------------------------------------
    def handle_message_event(self, data: dict) -> None:
        """Non-blocking entry from broadcast_event.

        A marker row never reaches a bot. Its body stands in for a picture that
        crossed the air as binary, so a bot matching on text would either see a
        command in ``aeib:...`` or -- worse, for a bot that relays what it hears
        -- put this server's own local convention on the mesh.
        """
        from app.imaging.aeic.channel_data_ingest import is_local_marker

        if self.disabled or not self._started:
            return
        if is_local_marker(data.get("text")):
            return
        task = asyncio.create_task(self._handle_message(data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def handle_contact_event(self, data: dict) -> None:
        if not self._started:
            return
        task = asyncio.create_task(self._handle_contact(data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _build_message(self, data: dict) -> tuple[BotMessage, int | None]:
        msg_type = data.get("type", "")
        is_dm = msg_type == "PRIV"
        conversation_key = data.get("conversation_key", "")
        sender_name = data.get("sender_name")
        text = data.get("text", "")
        is_outgoing = bool(data.get("outgoing", False))

        channel_key: str | None = None
        channel_name: str | None = None
        sender_key: str | None = None
        is_room = False
        room_key: str | None = None
        room_name: str | None = None
        if is_dm:
            from app.models import CONTACT_TYPE_ROOM
            from app.repository import ContactRepository

            contact = await ContactRepository.get_by_key(conversation_key)
            if contact is not None and contact.type == CONTACT_TYPE_ROOM:
                # A room-server post rides the DM path -- the conversation is the
                # room, and ``sender_key``/``sender_name`` are whoever posted,
                # resolved from the signed sender prefix at ingest. It is not a
                # DM: answering the poster privately would leave the room without
                # the answer it asked for.
                is_dm = False
                is_room = True
                room_key = conversation_key
                room_name = contact.name
                # Never fall back to the conversation key the way a DM does: an
                # unsigned post is attributed to the room itself at ingest, and
                # carrying that as the author would let a bot DM the room
                # believing it is the person who spoke.
                sender_key = data.get("sender_key")
                if is_outgoing:
                    sender_name = None
                    sender_key = None
            else:
                sender_key = data.get("sender_key") or conversation_key
                if is_outgoing:
                    sender_name = None
                elif sender_name is None:
                    sender_name = contact.name if contact else None
        else:
            channel_key = conversation_key
            sender_key = data.get("sender_key")
            channel_name = data.get("channel_name")
            if channel_name is None:
                from app.repository import ChannelRepository

                channel = await ChannelRepository.get_by_key(conversation_key)
                channel_name = channel.name if channel else None
            if sender_name and text.startswith(f"{sender_name}: "):
                text = text[len(f"{sender_name}: ") :]

        paths = data.get("paths")
        if data.get("path") and not paths:
            paths = [{"path": data.get("path"), "path_len": None}]
        raw_packets: list[bytes] = []
        packet_id = data.get("packet_id")
        if isinstance(packet_id, int) and not is_outgoing:
            from app.repository import RawPacketRepository

            row = await RawPacketRepository.get_by_id(packet_id)
            if row:
                raw_packets.append(row[1])
        route = _resolve_route(paths, raw_packets)
        message_id = data.get("id")

        message = BotMessage(
            text=text,
            sender_name=sender_name,
            sender_key=sender_key,
            is_dm=is_dm,
            channel_key=channel_key,
            channel_name=channel_name,
            is_room=is_room,
            room_key=room_key,
            room_name=room_name,
            sender_timestamp=data.get("sender_timestamp"),
            path=route.path,
            path_bytes_per_hop=route.bytes_per_hop,
            hops=route.hops,
            message_id=message_id if isinstance(message_id, int) else None,
            region=data.get("region"),
            scoped=data.get("transport_code") is not None,
            is_outgoing=is_outgoing,
            direct_routed=route.direct_routed,
        )
        return message, route.hops

    def _node_name(self) -> str | None:
        try:
            from app.services.radio_runtime import radio_runtime

            info = getattr(radio_runtime.meshcore, "self_info", None)
            if isinstance(info, dict):
                name = info.get("name")
                return str(name) if name else None
        except Exception:
            return None
        return None

    def _self_key(self) -> str | None:
        """This node's own public key, lower-cased — used to ignore our echoes."""
        try:
            from app.services.radio_runtime import radio_runtime

            info = getattr(radio_runtime.meshcore, "self_info", None)
            if isinstance(info, dict):
                key = info.get("public_key")
                return str(key).lower() if key else None
        except Exception:
            return None
        return None

    def _strip_mention(self, text: str) -> tuple[str, bool]:
        """Returns (text without a leading ``@[node]`` mention, had_mention)."""
        stripped = text.strip()
        node_name = self._node_name()
        if node_name:
            mention = f"@[{node_name}]"
            if stripped.lower().startswith(mention.lower()):
                return stripped[len(mention) :].strip(), True
        return stripped, False

    def _prefixes(self) -> list[str]:
        return [p.strip() for p in (self.settings.command_prefix or "").split(",") if p.strip()]

    def is_universal_command(self, text: str) -> bool:
        """Is this ``!bots`` / ``!author``, answered whatever the prefix and mention settings say?"""
        stripped, _ = self._strip_mention(text)
        return UNIVERSAL_COMMAND_RE.match(stripped) is not None

    def _strip_prefix_and_mention(self, text: str) -> tuple[str, bool, bool]:
        """Returns (text for keyword matching, had_prefix, had_mention)."""
        stripped, had_mention = self._strip_mention(text)

        prefixes = self._prefixes()
        had_prefix = False
        best = ""
        for prefix in prefixes:
            if stripped.startswith(prefix) and len(prefix) > len(best):
                best = prefix
        if not best and UNIVERSAL_COMMAND_RE.match(stripped):
            # "!bots" / "!author" are the #bots etiquette, so they are answered
            # whatever prefix this node set (or none) — the only exceptions.
            best = "!"
        if best:
            stripped = stripped[len(best) :].lstrip()
            had_prefix = True
        return stripped, had_prefix, had_mention

    @staticmethod
    def _selection_allows(selection: Any, key: str | None) -> bool:
        """Does an ``all`` / ``none`` / ``{only|except: [...]}`` selection admit ``key``?

        Shared by the channel and room scopes, which are the same shape over
        different key spaces (32-hex channel keys, 64-hex room contact keys).
        Matching is case-insensitive because the two spaces disagree on case.
        """
        if selection == "all":
            return True
        if selection == "none":
            return False
        if isinstance(selection, dict):
            wanted = (key or "").upper()
            only = selection.get("only")
            if isinstance(only, list):
                return wanted in {str(k).upper() for k in only}
            except_list = selection.get("except")
            if isinstance(except_list, list):
                return wanted not in {str(k).upper() for k in except_list}
        return True

    def _scope_allows(self, bot: Bot, msg: BotMessage) -> bool:
        scope = bot.scope if isinstance(bot.scope, dict) else {}
        if msg.is_room:
            # Rooms are opt-in: the operator picks them from a list the same way
            # as channels, and a scope that names none of them -- including one
            # written before rooms existed -- keeps the bot out of every room.
            return self._selection_allows(scope.get("rooms", no_rooms()), msg.room_key)
        if msg.is_dm:
            return bot.respond_to_dms
        return self._selection_allows(scope.get("channels", "all"), msg.channel_key)

    def _is_admin_sender(self, msg: BotMessage) -> bool:
        if not msg.sender_key:
            return False
        wanted = msg.sender_key.lower()
        return any(u.public_key.lower() == wanted for u in self.settings.admin_users)

    def _touch_user_accept(self, user: str) -> None:
        self._per_user_accepts[user] = time.monotonic()
        self._per_user_accepts.move_to_end(user)
        while len(self._per_user_accepts) > MAX_TRACKED_USERS:
            self._per_user_accepts.popitem(last=False)

    async def _handle_message(self, data: dict) -> None:
        try:
            msg, path_hops = await self._build_message(data)
        except Exception:
            logger.exception("Bot engine failed to parse message event")
            return

        if is_banned_sender(msg.sender_name, self.settings.banned_users):
            return
        if msg.is_room and msg.sender_key and msg.sender_key.lower() == self._self_key():
            # A room server relays every post to everyone logged in, us included,
            # so our own reply can come back as an inbound post. Reacting to it
            # would let two bots answer each other forever.
            return
        if (
            path_hops is not None
            and self.settings.max_response_hops > 0
            and path_hops > self.settings.max_response_hops
        ):
            return

        match_text, had_prefix, had_mention = self._strip_prefix_and_mention(msg.text)
        lowered = match_text.lower()

        keyword_allowed = True
        # "!bots" / "!author" skip the prefix and mention gates: the #bots
        # etiquette commands must answer however this node is configured. Scope, the
        # enabled flag and the rate limits below still apply.
        if not self.is_universal_command(msg.text):
            if self.settings.require_prefix and not (had_prefix or had_mention or msg.is_dm):
                keyword_allowed = False
            if self.settings.mention_mode == "only" and not (had_mention or msg.is_dm):
                keyword_allowed = False
            if self.settings.mention_mode == "off" and had_mention:
                keyword_allowed = False

        user_id = msg.sender_key or msg.sender_name or "unknown"
        # Did any in-scope bot's keyword match? A match counts even when a rate
        # limit, cooldown or Admin users check then stops the run, and so does
        # "!bots" / "!author": none of those may turn into a fallback answer.
        claimed = self.is_universal_command(msg.text)
        fallbacks: list[tuple[LoadedBot, Any]] = []

        for loaded in list(self.bots.values()):
            bot = loaded.record
            if not bot.enabled or loaded.code is None:
                continue
            if not self._scope_allows(bot, msg):
                continue

            # Catch-all + legacy bots: see everything in scope, filter themselves.
            if loaded.code.is_legacy:
                self._spawn_run(loaded, "message", msg, handler=None, legacy=True)
                continue
            for trig in loaded.code.collector.messages:
                self._spawn_run(loaded, "message", msg, handler=trig.handler)

            if not keyword_allowed or msg.is_outgoing:
                continue
            for unmatched in loaded.code.collector.unmatched:
                fallbacks.append((loaded, unmatched))

            matched_handler = None
            matched_keyword = None
            for keywords, handler in loaded.keyword_map:
                for keyword in keywords:
                    if lowered == keyword or lowered.startswith(keyword + " "):
                        matched_handler = handler
                        matched_keyword = keyword
                        break
                if matched_handler:
                    break
            if not matched_handler or matched_keyword is None:
                continue
            claimed = True
            if bot.admin_only and not self._is_admin_sender(msg):
                continue

            delay = self._admit(loaded, user_id)
            if delay is None:
                continue

            remainder = match_text[len(matched_keyword) :].strip()
            run_msg = BotMessage(
                **{**msg.__dict__, "keyword": matched_keyword, "args": remainder.split()}
            )
            self._spawn_run(
                loaded,
                f"kw {matched_keyword}",
                run_msg,
                handler=matched_handler,
                delay=delay,
                user_id=user_id,
            )

        if claimed or not msg.is_dm:
            return
        for loaded, unmatched in fallbacks:
            if loaded.record.admin_only and not self._is_admin_sender(msg):
                continue
            if not self._lists_contact(loaded.record, unmatched.contacts_setting, msg.sender_key):
                continue
            delay = self._admit(loaded, user_id)
            if delay is None:
                continue
            run_msg = BotMessage(**{**msg.__dict__, "keyword": None, "args": match_text.split()})
            self._spawn_run(
                loaded,
                UNMATCHED_TRIGGER,
                run_msg,
                handler=unmatched.handler,
                delay=delay,
                user_id=user_id,
            )

    @staticmethod
    def _lists_contact(bot: Bot, setting_key: str, sender_key: str | None) -> bool:
        """Is ``sender_key`` among the contacts the bot setting ``setting_key`` lists?"""
        settings = bot.settings if isinstance(bot.settings, dict) else {}
        return contact_listed(settings.get(setting_key), sender_key)

    def _admit(self, loaded: LoadedBot, user_id: str) -> float | None:
        """Pass a run through the global, per-user and per-bot limiters.

        Returns the delay to start after (0, or the rest of a cooldown short
        enough to queue behind), or None when the run is skipped. An admitted
        run is booked against every limiter.
        """
        bot = loaded.record
        now = time.monotonic()
        if (
            self.settings.global_reply_seconds > 0
            and now - self._last_global_accept < self.settings.global_reply_seconds
            and self._last_global_accept > 0
        ):
            self.log(
                "WARN",
                "rate-limit",
                f"global reply limit — skipped {bot.name} for {user_id[:16]}",
            )
            return None
        last_user = self._per_user_accepts.get(user_id, 0.0)
        if (
            self.settings.per_user_seconds > 0
            and last_user > 0
            and now - last_user < self.settings.per_user_seconds
        ):
            self.log(
                "WARN", "rate-limit", f"per-user limit — skipped {bot.name} for {user_id[:16]}"
            )
            return None

        delay = 0.0
        if bot.cooldown_seconds > 0 and loaded.last_run_monotonic > 0:
            remaining = bot.cooldown_seconds - (now - loaded.last_run_monotonic)
            if remaining > 0:
                if remaining <= bot.queue_threshold_seconds and user_id not in loaded.queued_users:
                    delay = remaining
                    loaded.queued_users.add(user_id)
                    self.log("INFO", bot.name, f"queued for {remaining:.1f}s cooldown")
                else:
                    return None
        if bot.per_user_cooldown_seconds > 0:
            last_bot_user = loaded.user_cooldowns.get(user_id, 0.0)
            if last_bot_user > 0 and now - last_bot_user < bot.per_user_cooldown_seconds:
                return None
            loaded.user_cooldowns[user_id] = now
            loaded.user_cooldowns.move_to_end(user_id)
            while len(loaded.user_cooldowns) > MAX_TRACKED_USERS:
                loaded.user_cooldowns.popitem(last=False)

        self._last_global_accept = now
        self._touch_user_accept(user_id)
        loaded.last_run_monotonic = now
        return delay

    async def _handle_contact(self, data: dict) -> None:
        public_key = data.get("public_key")
        if not public_key:
            return
        if public_key in self._known_contact_keys:
            return
        self._known_contact_keys.add(public_key)
        if self.disabled:
            return
        for loaded in list(self.bots.values()):
            if not loaded.record.enabled or loaded.code is None:
                continue
            for trig in loaded.code.collector.events:
                if trig.event == "new_contact":
                    self._spawn_event_run(loaded, "event new_contact", dict(data), trig.handler)

    # ------------------------------------------------------------------
    # Run plumbing
    # ------------------------------------------------------------------
    def _spawn_run(
        self,
        loaded: LoadedBot,
        trigger: str,
        msg: BotMessage,
        *,
        handler: Any,
        legacy: bool = False,
        delay: float = 0.0,
        user_id: str | None = None,
    ) -> None:
        task = asyncio.create_task(
            self._run_bot(
                loaded,
                trigger,
                msg=msg,
                handler=handler,
                legacy=legacy,
                delay=delay,
                user_id=user_id,
            )
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _spawn_event_run(self, loaded: LoadedBot, trigger: str, event: dict, handler: Any) -> None:
        task = asyncio.create_task(self._run_bot(loaded, trigger, event=event, handler=handler))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _make_context(
        self,
        loaded: LoadedBot,
        *,
        msg: BotMessage | None,
        is_test: bool = False,
    ) -> BotContext:
        from app.repository.bots import BotRepository

        bot = loaded.record
        state = await BotRepository.get_state(bot.id)
        locale = self.settings.default_language
        if msg is not None and self.settings.auto_detect_language and msg.text:
            locale = detect_language(msg.text, self.settings.default_language)

        def _log(level: str, message: str) -> None:
            self.log(level, bot.name, message)

        return BotContext(
            bot_id=bot.id,
            bot_name=bot.name,
            settings=dict(bot.settings),
            state=state,
            origin_is_dm=bool(msg.is_dm) if msg else False,
            origin_sender_key=msg.sender_key if msg else None,
            origin_channel_key=msg.channel_key if msg else None,
            origin_is_room=bool(msg.is_room) if msg else False,
            origin_room_key=msg.room_key if msg else None,
            locale=locale,
            is_test=is_test,
            log_fn=_log,
            send_fn=self.send_bot_message,
            translator=self.translator,
            command_prefix=next(iter(self._prefixes()), ""),
            author_contact=self.settings.author_contact,
            sender_is_admin=self._is_admin_sender(msg) if msg else False,
            time_limit_seconds=bot_time_limit(bot),
            loop=asyncio.get_running_loop(),
        )

    async def _run_bot(
        self,
        loaded: LoadedBot,
        trigger: str,
        *,
        msg: BotMessage | None = None,
        event: dict | None = None,
        handler: Any = None,
        legacy: bool = False,
        delay: float = 0.0,
        user_id: str | None = None,
    ) -> str:
        from app.repository.bots import BotRepository, BotRunRepository

        bot = loaded.record
        if delay > 0:
            await asyncio.sleep(delay)
            if user_id:
                loaded.queued_users.discard(user_id)
        elif (
            msg is not None
            and not legacy
            and (trigger.startswith("kw ") or trigger == UNMATCHED_TRIGGER)
        ):
            # Let retransmissions dedupe before reacting (parity with fanout bots).
            await asyncio.sleep(SETTLE_DELAY_SECONDS)
        elif legacy:
            await asyncio.sleep(SETTLE_DELAY_SECONDS)
        if msg is not None and not msg.is_outgoing:
            await _refresh_route(msg)

        started_at = int(time.time())
        start = time.monotonic()
        ctx = await self._make_context(loaded, msg=msg)
        state_before = json.dumps(ctx.state, sort_keys=True, default=str)
        result = "no_reply"
        error: str | None = None
        limit = bot_time_limit(bot)
        try:
            if legacy:
                assert loaded.code is not None and msg is not None
                await call_legacy(loaded.code, ctx, msg, limit, _bot_executor)
            else:
                await call_handler(handler, ctx, msg, event, limit, _bot_executor)
            if ctx.replies_sent > 0:
                result = "replied"
        except TimeoutError:
            result = "timeout"
            error = f"execution exceeded {limit:.0f}s timeout (the bot's Time limit, Limits)"
            self.log("ERROR", bot.name, error)
        except Exception as exc:  # noqa: BLE001 - operator code can raise anything
            result = "error"
            error = f"{type(exc).__name__}: {exc}"
            self.log("ERROR", bot.name, error)
            logger.warning("Bot %s failed", bot.name, exc_info=True)

        duration_ms = int((time.monotonic() - start) * 1000)

        # Persist state when it changed.
        try:
            state_after = json.dumps(ctx.state, sort_keys=True, default=str)
            if state_after != state_before:
                await BotRepository.set_state(bot.id, ctx.state)
        except Exception:
            logger.warning("Failed to persist state for bot %s", bot.name, exc_info=True)

        try:
            await BotRepository.set_last_error(bot.id, error)
            await BotRunRepository.record(
                bot_id=bot.id,
                started_at=started_at,
                duration_ms=duration_ms,
                trigger=trigger,
                sender_name=msg.sender_name if msg else None,
                sender_key=msg.sender_key if msg else None,
                channel_key=(msg.room_key or msg.channel_key) if msg else None,
                channel_name=(msg.room_name or msg.channel_name) if msg else None,
                is_dm=bool(msg.is_dm) if msg else False,
                result=result,
                replies=ctx.replies_sent,
                error=error,
            )
        except Exception:
            logger.warning("Failed to record bot run for %s", bot.name, exc_info=True)

        if result == "replied":
            if msg and msg.is_dm:
                where = "DM"
            elif msg and msg.is_room:
                where = f"room {msg.room_name or (msg.room_key or '')[:8]}"
            else:
                where = msg.channel_name if msg else trigger
            self.log(
                "INFO",
                bot.name,
                f"{trigger} → {ctx.replies_sent} repl{'y' if ctx.replies_sent == 1 else 'ies'} ({where}, {duration_ms / 1000:.1f}s)",
            )
        return result

    # ------------------------------------------------------------------
    # Webhooks
    # ------------------------------------------------------------------
    def find_webhook(self, slug: str) -> tuple[LoadedBot, Any] | None:
        for loaded in self.bots.values():
            if loaded.code is None or not loaded.record.enabled:
                continue
            for trig in loaded.code.collector.webhooks:
                if trig.slug == slug:
                    return loaded, trig.handler
        return None

    async def run_webhook(self, loaded: LoadedBot, handler: Any, slug: str, payload: dict) -> bool:
        result = await self._run_bot(loaded, f"webhook /{slug}", event=payload, handler=handler)
        return result not in {"error", "timeout"}

    # ------------------------------------------------------------------
    # Ticker: cron triggers, schedules, feeds
    # ------------------------------------------------------------------
    async def _ticker(self) -> None:
        while True:
            try:
                await asyncio.sleep(TICK_SECONDS)
                if self.disabled:
                    continue
                now = datetime.now()
                self._tick_bot_crons(now)
                await self._tick_schedules(now)
                await self._tick_feeds()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Bot engine ticker iteration failed")

    def _cron_next(self, expression: str, after: datetime) -> datetime | None:
        try:
            schedule: CronSchedule = parse_cron(expression)
        except Exception:
            return None
        return schedule.next_fire(after)

    def _tick_bot_crons(self, now: datetime) -> None:
        for loaded in list(self.bots.values()):
            if not loaded.record.enabled or loaded.code is None:
                continue
            for cache_key, expression, handler in loaded.cron_entries():
                nxt = loaded.cron_next.get(cache_key)
                if nxt is None:
                    nxt = self._cron_next(expression, now)
                    if nxt is None:
                        continue
                    loaded.cron_next[cache_key] = nxt
                    continue
                if now >= nxt:
                    loaded.cron_next[cache_key] = self._cron_next(expression, now) or nxt
                    self.log("INFO", loaded.record.name, f"cron {expression} fired")
                    task = asyncio.create_task(
                        self._run_bot(loaded, f"cron {expression}", handler=handler)
                    )
                    self._tasks.add(task)
                    task.add_done_callback(self._tasks.discard)

    async def _tick_schedules(self, now: datetime) -> None:
        from app.bots.placeholders import resolve_placeholders
        from app.repository.bots import BotScheduleRepository

        try:
            schedules = await BotScheduleRepository.get_all()
        except Exception:
            logger.exception("Failed to load schedules")
            return
        live_ids = set()
        for schedule in schedules:
            live_ids.add(schedule.id)
            if not schedule.enabled:
                self._schedule_next.pop(schedule.id, None)
                continue
            nxt = self._schedule_next.get(schedule.id)
            if nxt is None:
                computed = self._cron_next(schedule.cron, now)
                if computed is not None:
                    self._schedule_next[schedule.id] = computed
                continue
            if now < nxt:
                continue
            self._schedule_next[schedule.id] = self._cron_next(schedule.cron, now) or nxt
            text = await resolve_placeholders(schedule.message)
            self.log(
                "INFO",
                "scheduler",
                f"fired '{schedule.label}' → channel {schedule.channel_key[:8]}",
            )
            try:
                await self.send_bot_message(
                    is_dm=False,
                    destination=None,
                    channel_key=schedule.channel_key,
                    text=text,
                    flood_scope_override=schedule.flood_scope,
                )
                await BotScheduleRepository.record_run(schedule.id, "sent")
            except Exception as exc:
                await BotScheduleRepository.record_run(schedule.id, f"error: {exc}")
                self.log("ERROR", "scheduler", f"'{schedule.label}' failed: {exc}")
        for stale in set(self._schedule_next) - live_ids:
            self._schedule_next.pop(stale, None)

    async def _tick_feeds(self) -> None:
        from app.repository.bots import BotFeedRepository

        try:
            feeds = await BotFeedRepository.get_all()
        except Exception:
            logger.exception("Failed to load feeds")
            return
        now = int(time.time())
        for feed in feeds:
            if not feed.enabled or feed.id in self._feed_locks:
                continue
            due_at = (feed.last_check_at or 0) + max(60, feed.interval_seconds)
            if feed.last_check_at is not None and now < due_at:
                continue
            self._feed_locks.add(feed.id)
            task = asyncio.create_task(self._check_feed(feed.id))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _check_feed(self, feed_id: str) -> None:
        from app.bots.feeds import FeedError, fetch_feed_items, format_item, select_new_items
        from app.repository.bots import BotFeedRepository

        try:
            feed = await BotFeedRepository.get(feed_id)
            if feed is None or not feed.enabled:
                return
            try:
                items = await fetch_feed_items(
                    feed_type=feed.feed_type, url=feed.url, items_path=feed.items_path
                )
            except FeedError as exc:
                await BotFeedRepository.record_check(
                    feed.id, newest_id=None, posted=0, error=str(exc)
                )
                self.log("ERROR", "feeds", f"{feed.name}: {exc}")
                return
            result = select_new_items(items, feed.last_item_id, feed.max_posts_per_check)
            posted = 0
            for item in result.new_items:
                text = format_item(feed.format, item)
                if not text:
                    continue
                await self.send_bot_message(
                    is_dm=False,
                    destination=None,
                    channel_key=feed.channel_key,
                    text=text,
                    flood_scope_override=None,
                )
                posted += 1
            await BotFeedRepository.record_check(
                feed.id, newest_id=result.newest_id, posted=posted, error=None
            )
            if posted:
                self.log("INFO", "feeds", f"{feed.name}: posted {posted} new item(s)")
        except Exception as exc:
            logger.exception("Feed check failed for %s", feed_id)
            try:
                from app.repository.bots import BotFeedRepository as _repo

                await _repo.record_check(feed_id, newest_id=None, posted=0, error=str(exc))
            except Exception:
                pass
        finally:
            self._feed_locks.discard(feed_id)

    # ------------------------------------------------------------------
    # Test runs
    # ------------------------------------------------------------------
    async def test_run(self, record: Bot, request: BotTestRequest) -> BotTestResponse:
        """Run the bot against a simulated message; sends are captured."""
        try:
            code = load_bot_code(record.code)
        except BotCodeError as exc:
            return BotTestResponse(matched=False, error=f"code error: {exc}")

        # A room is its own conversation kind and wins over is_dm: the simulated
        # reply target has to match what a real room post would produce, or the
        # Test tab shows the bot answering somewhere it never would.
        is_room = request.is_room
        is_dm = request.is_dm and not is_room
        conversational = is_dm or is_room
        msg = BotMessage(
            text=request.text,
            sender_name=request.sender_name,
            sender_key=request.sender_key,
            is_dm=is_dm,
            channel_key=request.channel_key
            or ("" if conversational else "TESTCHANNEL000000000000000000000"),
            channel_name=request.channel_name or (None if conversational else "#test"),
            is_room=is_room,
            room_key=(
                request.room_key
                or "TESTROOM00000000000000000000000000000000000000000000000000000000"
            )
            if is_room
            else None,
            room_name=(request.room_name or "#test room") if is_room else None,
            hops=0,  # a test message is treated as heard from a neighbour
        )

        loaded = LoadedBot(record=record, code=code)
        match_text, _, _ = self._strip_prefix_and_mention(msg.text)
        lowered = match_text.lower()

        handler = None
        trigger = None
        matched_keyword = None
        for keywords, kw_handler in loaded.keyword_map:
            for keyword in keywords:
                if lowered == keyword or lowered.startswith(keyword + " "):
                    handler = kw_handler
                    matched_keyword = keyword
                    trigger = f"kw {keyword}"
                    break
            if handler:
                break
        legacy = False
        if handler is None and code.is_legacy:
            legacy = True
            trigger = "message (legacy)"
        if handler is None and not legacy and is_dm:
            # The Test tab runs this one bot, so "no other bot's keyword
            # matched" is taken as given; the contact list still applies.
            for unmatched in code.collector.unmatched:
                if self._lists_contact(record, unmatched.contacts_setting, msg.sender_key):
                    handler = unmatched.handler
                    trigger = UNMATCHED_TRIGGER
                    msg.args = match_text.split()
                    break
        if handler is None and not legacy and code.collector.messages:
            handler = code.collector.messages[0].handler
            trigger = "message"
        if handler is None and not legacy:
            return BotTestResponse(
                matched=False,
                error="no trigger matched this message — check the bot's keywords",
            )

        logs: list[str] = []
        ctx = await self._make_context(loaded, msg=msg, is_test=True)
        ctx.test_transcript = [m.model_dump() for m in request.transcript]
        original_log = ctx._log_fn

        def capture_log(level: str, message: str) -> None:
            logs.append(f"{level} {message}")
            if original_log:
                original_log(level, message)

        ctx._log_fn = capture_log

        if matched_keyword:
            remainder = match_text[len(matched_keyword) :].strip()
            msg.keyword = matched_keyword
            msg.args = remainder.split()

        start = time.monotonic()
        error: str | None = None
        limit = ctx.time_limit_seconds
        try:
            if legacy:
                await call_legacy(code, ctx, msg, limit, _bot_executor)
            else:
                await call_handler(handler, ctx, msg, None, limit, _bot_executor)
        except TimeoutError:
            error = f"execution exceeded {limit:.0f}s timeout (the bot's Time limit, Limits)"
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
        duration_ms = int((time.monotonic() - start) * 1000)

        from app.repository.bots import BotRunRepository

        try:
            await BotRunRepository.record(
                bot_id=record.id,
                started_at=int(time.time()),
                duration_ms=duration_ms,
                trigger=trigger or "test",
                sender_name=request.sender_name,
                sender_key=request.sender_key,
                channel_key=msg.room_key or msg.channel_key,
                channel_name=msg.room_name or msg.channel_name,
                is_dm=msg.is_dm,
                result="error" if error else ("replied" if ctx.captured_sends else "no_reply"),
                replies=len(ctx.captured_sends),
                error=error,
                test_run=True,
            )
        except Exception:
            logger.warning("Failed to record test run", exc_info=True)

        return BotTestResponse(
            matched=True,
            trigger=trigger,
            duration_ms=duration_ms,
            replies=ctx.captured_sends,
            error=error,
            logs=logs,
        )

    # ------------------------------------------------------------------
    # Introspection for the API layer
    # ------------------------------------------------------------------
    def decorate_record(self, record: Bot) -> Bot:
        """Fill a Bot model's derived fields from the loaded runtime state."""
        loaded = self.bots.get(record.id)
        if loaded is None:
            loaded = self._load_one(record)
        if loaded.code is not None:
            record.declared_keywords = loaded.code.declared_keywords
            record.declared_crons = loaded.code.declared_crons
            record.declared_events = [t.event for t in loaded.code.collector.events]
            record.declared_webhooks = [t.slug for t in loaded.code.collector.webhooks]
            record.is_legacy = loaded.code.is_legacy
            record.listens_to_all_messages = bool(
                loaded.code.collector.messages or loaded.code.is_legacy
            )
        record.load_error = loaded.load_error
        from app.bots.library import UNDELETABLE_BUILTINS

        record.deletable = record.builtin_key not in UNDELETABLE_BUILTINS
        return record


bot_engine = BotEngine()
