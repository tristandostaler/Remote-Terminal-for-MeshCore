"""Extra MeshCore identities: receive and acknowledge DMs for more than one key.

The radio has exactly one identity. It decrypts, stores and acknowledges DMs for
that one and discards the rest -- but it reports every packet it hears, and
companion firmware v1.16.0+ transmits any finished packet it is handed
(``CMD_SEND_RAW_PACKET``). So this module does for extra keys what the firmware
does for its own: decrypt, store, and build the acknowledgement. Packet layouts
follow ``Mesh.cpp`` / ``BaseChatMesh.cpp`` (``createPathReturn``, ``sendAckTo``,
``createAdvert``).

Invariants:

- The radio's own identity always wins. If an identity's key becomes the radio's
  key, this module steps aside for it, or every DM would be acknowledged twice.
- Messages go to ``identity_messages``, never ``messages``. Bots, push, fanout and
  the virtual node all answer or forward as the radio's identity; a DM for another
  identity reaching them could tie the two together.
- Unlike the radio's key, these keys are stored in the database: there is no radio
  to export them from again. They are never returned by the API except through the
  same environment switch that guards the radio's key.

- A listen-only identity transmits nothing: another node holds the same key and is
  the one answering. Routes returned to that key start at the other node, so they
  must not be learned as ours either.

Limits that come from the 176-byte companion frame: the radio does not report
packets over 173 bytes, so the longest DMs (over 155 characters, or over 139 with
a long path) never reach us.
"""

import asyncio
import hashlib
import hmac
import logging
import os
import re
import time
from collections import OrderedDict
from dataclasses import dataclass

from Crypto.Cipher import AES
from meshcore import EventType

from app.compression import decode_and_describe
from app.decoder import (
    DecryptedDirectMessage,
    PacketInfo,
    PayloadType,
    RouteType,
    derive_public_key,
    derive_shared_secret,
    try_decrypt_dm,
)
from app.keystore import ed25519_sign_expanded, get_public_key
from app.models import CONTACT_TYPE_REPEATER, CONTACT_TYPE_ROOM, Contact, IdentityMessage
from app.region_resolver import compute_transport_code
from app.repository import AppSettingsRepository, ContactRepository, IdentityRepository
from app.services.radio_runtime import radio_runtime as radio_manager
from app.services.raw_media_text import is_tunnel_chunk
from app.websocket import broadcast_event

logger = logging.getLogger(__name__)

CMD_SEND_RAW_PACKET = 65
MAX_RAW_PACKET_BYTES = 176 - 2  # companion frame, less command and priority bytes
UNSUPPORTED_CMD_ERROR_CODE = 1

# Firmware waits this long before acknowledging, so repeaters finish re-sending
# the message first (TXT_ACK_DELAY).
ACK_DELAY_SECONDS = 0.2
# Past this the sender has retried or given up; a late ACK is only airtime.
ACK_DEADLINE_SECONDS = 30.0

MAX_NAME_BYTES = 31  # 32 bytes of advert data, less the flags byte
_ADVERT_FLAGS_CHAT_WITH_NAME = 0x81
_NAME_FORBIDDEN = re.compile(r"[\[\]\\:,?*\x00-\x1f\x7f]")


class RawPacketUnsupportedError(RuntimeError):
    """The radio's firmware cannot transmit a finished packet (older than v1.16.0)."""


@dataclass(frozen=True)
class IdentityKey:
    private_key: bytes
    public_key: bytes
    name: str
    listen_only: bool = False


_active: list[IdentityKey] = []
_all_keys: dict[str, IdentityKey] = {}

# Packets already acknowledged. One message is heard once per repeater; only the
# first copy is answered, as in firmware. A sender's retry is a different packet.
_answered: OrderedDict[str, None] = OrderedDict()
_ANSWERED_MAX = 512

_background: set[asyncio.Task] = set()


# --- Keys ---------------------------------------------------------------------


async def reload() -> None:
    """Refresh the in-memory keys from the database. Call after every change."""
    global _active, _all_keys
    keys: dict[str, IdentityKey] = {}
    active: list[IdentityKey] = []
    for private_hex, name, enabled, listen_only in await IdentityRepository.load_keys():
        private_key = bytes.fromhex(private_hex)
        key = IdentityKey(private_key, derive_public_key(private_key), name, listen_only)
        keys[key.public_key.hex()] = key
        if enabled:
            active.append(key)
    _all_keys, _active = keys, active


def get_key(public_key: str) -> IdentityKey | None:
    return _all_keys.get(public_key.lower())


def radio_public_key() -> bytes | None:
    """The radio's own public key, even when its firmware does not export the private one."""
    own = get_public_key()
    if own is not None:
        return own
    mc = radio_manager.meshcore
    info = getattr(mc, "self_info", None)
    try:
        return bytes.fromhex(info["public_key"]) if info else None
    except (KeyError, TypeError, ValueError):
        return None


def active_identities() -> list[IdentityKey]:
    if not _active:
        return []
    own = radio_public_key()
    return [key for key in _active if key.public_key != own]


def generate_private_key(avoid_first_bytes: set[int]) -> bytes:
    """A new key in MeshCore's expanded format.

    The first public-key byte is the address on the wire, so one this server
    already uses is avoided, as are 00 and FF, which the firmware reserves.
    """
    while True:
        expanded = bytearray(hashlib.sha512(os.urandom(32)).digest())
        expanded[0] &= 248
        expanded[31] &= 63
        expanded[31] |= 64
        key = bytes(expanded)
        first = derive_public_key(key)[0]
        if first not in (0x00, 0xFF) and first not in avoid_first_bytes:
            return key


def parse_private_key(value: str) -> bytes:
    try:
        key = bytes.fromhex(value.strip())
    except ValueError:
        raise ValueError("The private key must be hexadecimal") from None
    if len(key) != 64:
        raise ValueError("A MeshCore private key is 128 hexadecimal characters (64 bytes)")
    if key[0] & 7 or key[31] & 0xC0 != 0x40:
        raise ValueError("This is not a valid MeshCore private key")
    return key


def validate_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("The name cannot be empty")
    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        raise ValueError(f"The name is too long (at most {MAX_NAME_BYTES} bytes)")
    if _NAME_FORBIDDEN.search(name):
        raise ValueError("The name cannot contain [ ] \\ : , ? or *")
    return name


# --- Packets ------------------------------------------------------------------


def _header(payload_type: PayloadType, route_type: RouteType) -> int:
    return (int(payload_type) << 2) | int(route_type)


def _flood_packet(
    payload_type: PayloadType, payload: bytes, *, hash_mode: int, scope: str | None
) -> bytes:
    path_byte = bytes([(hash_mode & 0x03) << 6])  # no hops yet; repeaters append
    code = compute_transport_code(scope or "", int(payload_type), payload)
    if code is None:
        return bytes([_header(payload_type, RouteType.FLOOD)]) + path_byte + payload
    return (
        bytes([_header(payload_type, RouteType.TRANSPORT_FLOOD)])
        + code.to_bytes(2, "little")
        + b"\x00\x00"
        + path_byte
        + payload
    )


def _direct_packet(
    payload_type: PayloadType, payload: bytes, *, path: bytes, hops: int, hash_mode: int
) -> bytes:
    return (
        bytes([_header(payload_type, RouteType.DIRECT), (max(hash_mode, 0) << 6) | hops])
        + path
        + payload
    )


def _encrypt_then_mac(secret: bytes, plaintext: bytes) -> bytes:
    padded = plaintext + bytes(-len(plaintext) % 16)
    ciphertext = AES.new(secret[:16], AES.MODE_ECB).encrypt(padded)
    return hmac.new(secret, ciphertext, hashlib.sha256).digest()[:2] + ciphertext


def ack_code(decrypted: DecryptedDirectMessage, sender_public_key: bytes) -> bytes:
    """The 4 bytes the sender is waiting for: a hash of what it sent and its own key."""
    body = (
        decrypted.timestamp.to_bytes(4, "little")
        + bytes([decrypted.flags])
        + decrypted.message.encode("utf-8")
    )
    return hashlib.sha256(body + sender_public_key).digest()[:4]


def build_ack_packet(
    identity: IdentityKey,
    contact: Contact,
    decrypted: DecryptedDirectMessage,
    packet_info: PacketInfo,
    *,
    hash_mode: int,
    scope: str | None,
) -> tuple[bytes, int]:
    """The acknowledgement for one DM, and its transmit priority.

    A flooded DM is answered with the path it took, so the sender can go direct
    next time, with the ACK inside. A direct one gets a bare ACK along our route.
    """
    sender_key = bytes.fromhex(contact.public_key)
    # Senders match the first 4 bytes. The rest makes each reply a distinct
    # packet, or repeaters would drop the answer to a retry as already seen.
    ack = ack_code(decrypted, sender_key) + b"\x00" + os.urandom(1)

    if packet_info.route_type in (RouteType.FLOOD, RouteType.TRANSPORT_FLOOD):
        path_byte = ((packet_info.path_hash_size - 1) << 6) | packet_info.path_length
        plaintext = bytes([path_byte]) + packet_info.path + bytes([int(PayloadType.ACK)]) + ack
        secret = derive_shared_secret(identity.private_key, sender_key)
        payload = bytes([sender_key[0], identity.public_key[0]]) + _encrypt_then_mac(
            secret, plaintext
        )
        return _flood_packet(PayloadType.PATH, payload, hash_mode=hash_mode, scope=scope), 2

    path, hops, route_hash_mode = contact.effective_route_tuple()
    if hops < 0:
        return _flood_packet(PayloadType.ACK, ack, hash_mode=hash_mode, scope=scope), 1
    return (
        _direct_packet(
            PayloadType.ACK, ack, path=bytes.fromhex(path), hops=hops, hash_mode=route_hash_mode
        ),
        0,
    )


def build_advert_packet(
    identity: IdentityKey, *, timestamp: int, flood: bool, hash_mode: int, scope: str | None
) -> tuple[bytes, int]:
    app_data = bytes([_ADVERT_FLAGS_CHAT_WITH_NAME]) + identity.name.encode("utf-8")
    stamp = timestamp.to_bytes(4, "little")
    signature = ed25519_sign_expanded(
        identity.public_key + stamp + app_data,
        identity.private_key[:32],
        identity.private_key[32:],
        identity.public_key,
    )
    payload = identity.public_key + stamp + signature + app_data
    if flood:
        return _flood_packet(PayloadType.ADVERT, payload, hash_mode=hash_mode, scope=scope), 3
    return _direct_packet(PayloadType.ADVERT, payload, path=b"", hops=0, hash_mode=0), 0


async def _transmit(packet: bytes, priority: int, *, deadline: float | None = None) -> None:
    """Have the radio send a finished packet. Raises when it does not accept it."""
    if len(packet) > MAX_RAW_PACKET_BYTES:
        raise RuntimeError(f"packet of {len(packet)} bytes does not fit a companion frame")
    if radio_manager.raw_packet_unsupported:
        raise RawPacketUnsupportedError
    async with radio_manager.radio_operation("identity_send") as mc:
        if deadline is not None and time.monotonic() > deadline:
            raise RuntimeError("the radio was busy for too long")
        result = await mc.commands.send(
            bytes([CMD_SEND_RAW_PACKET, priority]) + packet, [EventType.OK, EventType.ERROR]
        )
    if result is not None and result.type == EventType.OK:
        return
    detail = result.payload if result is not None else "no radio response"
    if isinstance(detail, dict) and (
        detail.get("error_code") == UNSUPPORTED_CMD_ERROR_CODE
        or detail.get("code_string") == "ERR_CODE_UNSUPPORTED_CMD"
    ):
        radio_manager.raw_packet_unsupported = True
        raise RawPacketUnsupportedError
    raise RuntimeError(f"the radio refused the packet: {detail}")


async def _flood_scope() -> str | None:
    return (await AppSettingsRepository.get()).flood_scope


async def send_advert(identity: IdentityKey, *, flood: bool) -> int:
    """Announce an identity so others can add it as a contact. Returns the send time."""
    now = int(time.time())
    packet, priority = build_advert_packet(
        identity,
        timestamp=now,
        flood=flood,
        hash_mode=radio_manager.path_hash_mode,
        scope=await _flood_scope(),
    )
    await _transmit(packet, priority)
    await IdentityRepository.set_last_advert(identity.public_key.hex(), now)
    return now


# --- Receiving ----------------------------------------------------------------


def _broadcast(message: IdentityMessage, *, is_new: bool) -> None:
    broadcast_event("identity_message", {"message": message.model_dump(), "is_new": is_new})


async def _acknowledge(packet: bytes, priority: int, message_id: int | None) -> None:
    deadline = time.monotonic() + ACK_DEADLINE_SECONDS
    await asyncio.sleep(ACK_DELAY_SECONDS)
    try:
        await _transmit(packet, priority, deadline=deadline)
        state = "sent"
    except RawPacketUnsupportedError:
        state = "unsupported"
    except Exception as exc:
        logger.warning("Could not acknowledge a DM for an extra identity: %s", exc)
        state = "failed"
    if message_id is None:
        return
    updated = await IdentityRepository.set_ack_state(message_id, state)
    if updated is not None:
        _broadcast(updated, is_new=False)


def _first_sighting(packet_hash: str) -> bool:
    if packet_hash in _answered:
        return False
    _answered[packet_hash] = None
    while len(_answered) > _ANSWERED_MAX:
        _answered.popitem(last=False)
    return True


async def process_direct_message(
    raw_bytes: bytes,
    packet_info: PacketInfo,
    *,
    packet_hash: str,
    received_at: int,
    rssi: int | None,
    snr: float | None,
) -> bool:
    """Try a DM packet against the extra identities. True when it was for one of them."""
    if len(packet_info.payload) < 4:
        return False
    candidates = [k for k in active_identities() if k.public_key[0] == packet_info.payload[0]]
    if not candidates:
        return False

    contacts = await ContactRepository.get_by_pubkey_first_byte(f"{packet_info.payload[1]:02x}")
    for identity in candidates:
        for contact in contacts:
            if len(contact.public_key) != 64:
                continue
            decrypted = try_decrypt_dm(
                raw_bytes,
                identity.private_key,
                bytes.fromhex(contact.public_key),
                our_public_key=identity.public_key,
            )
            if decrypted is not None:
                await _receive(
                    identity,
                    contact,
                    decrypted,
                    packet_info,
                    packet_hash=packet_hash,
                    received_at=received_at,
                    rssi=rssi,
                    snr=snr,
                )
                return True
    return False


async def _receive(
    identity: IdentityKey,
    contact: Contact,
    decrypted: DecryptedDirectMessage,
    packet_info: PacketInfo,
    *,
    packet_hash: str,
    received_at: int,
    rssi: int | None,
    snr: float | None,
) -> None:
    # Only plain text from people: command replies and room posts need a login
    # made as this identity, which does not exist.
    if decrypted.txt_type != 0 or contact.type in (CONTACT_TYPE_REPEATER, CONTACT_TYPE_ROOM):
        return
    settings = await AppSettingsRepository.get()
    if contact.public_key.lower() in {k.lower() for k in settings.blocked_keys} or (
        contact.name and contact.name in settings.blocked_names
    ):
        return
    if not _first_sighting(packet_hash):
        return

    text, _ = decode_and_describe(decrypted.message)
    message_id: int | None = None
    # Image and voice fragments are transport, not conversation. They are still
    # acknowledged, or the sender would repeat each one.
    if not is_tunnel_chunk(text):
        message, is_new = await IdentityRepository.store_message(
            identity_key=identity.public_key.hex(),
            contact_key=contact.public_key.lower(),
            sender_name=contact.name,
            text=text,
            sender_timestamp=decrypted.timestamp,
            received_at=received_at,
            path=packet_info.path.hex(),
            path_len=packet_info.path_length,
            rssi=rssi,
            snr=snr,
        )
        message_id = message.id
        if identity.listen_only:
            message = await IdentityRepository.set_ack_state(message.id, "listen_only") or message
        if is_new:
            logger.info("Stored a direct message for identity %s", identity.name)
            _broadcast(message, is_new=True)
    await ContactRepository.touch_last_seen(contact.public_key.lower(), received_at)

    if identity.listen_only:
        return

    packet, priority = build_ack_packet(
        identity,
        contact,
        decrypted,
        packet_info,
        hash_mode=radio_manager.path_hash_mode,
        scope=settings.flood_scope,
    )
    task = asyncio.create_task(_acknowledge(packet, priority, message_id))
    _background.add(task)  # the loop only keeps a weak reference
    task.add_done_callback(_background.discard)
