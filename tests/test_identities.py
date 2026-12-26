"""Extra identities: receiving, acknowledging and advertising for more than one key."""

import asyncio
import hashlib
import time
from types import SimpleNamespace

import pytest
from meshcore import EventType

from app import identities, keystore, packet_processor
from app.decoder import (
    PayloadType,
    RouteType,
    derive_public_key,
    derive_shared_secret,
    parse_advertisement,
    parse_packet,
    try_decrypt_path,
    verify_advert_signature,
)
from app.models import ContactUpsert
from app.radio import radio_manager
from app.region_resolver import compute_transport_code
from app.repository import (
    AppSettingsRepository,
    ContactRepository,
    IdentityRepository,
    MessageRepository,
)

OK = SimpleNamespace(type=EventType.OK, payload={})


class FakeRadio:
    def __init__(self):
        self.frames: list[bytes] = []
        self.reply = OK
        self.commands = self
        self.self_info = {}

    async def send(self, frame, expected=None, timeout=None):
        self.frames.append(bytes(frame))
        return self.reply


@pytest.fixture
async def env(test_db, monkeypatch):
    """One radio identity, one extra identity, one known sender; all distinct first bytes."""
    used: set[int] = set()
    keys = []
    for _ in range(3):
        key = identities.generate_private_key(used)
        used.add(derive_public_key(key)[0])
        keys.append(key)
    own, extra, sender = keys

    radio = FakeRadio()
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(radio_manager, "_meshcore", radio)
    monkeypatch.setattr(radio_manager, "raw_packet_unsupported", False)
    monkeypatch.setattr(radio_manager, "path_hash_mode", 0)
    monkeypatch.setattr(identities, "ACK_DELAY_SECONDS", 0)
    monkeypatch.setattr(identities, "broadcast_event", lambda t, d, **_: events.append((t, d)))
    monkeypatch.setattr(
        packet_processor, "broadcast_event", lambda t, d, **_: events.append((t, d))
    )
    identities._answered.clear()
    keystore.set_private_key(own)
    await IdentityRepository.create(
        public_key=derive_public_key(extra).hex(), private_key=extra.hex(), name="Second", now=1
    )
    await identities.reload()
    sender_pub = derive_public_key(sender)
    await ContactRepository.upsert(ContactUpsert(public_key=sender_pub.hex(), name="Ann", type=1))
    yield SimpleNamespace(
        own=own,
        extra=extra,
        extra_pub=derive_public_key(extra),
        sender=sender,
        sender_pub=sender_pub,
        radio=radio,
        events=events,
    )
    keystore.clear_keys()
    identities._active, identities._all_keys = [], {}


def dm(env, text="hello", *, to=None, ts=1_700_000_000, attempt=0, route=RouteType.FLOOD, path=b""):
    to = to or env.extra_pub
    body = ts.to_bytes(4, "little") + bytes([attempt]) + text.encode()
    payload = bytes([to[0], env.sender_pub[0]]) + identities._encrypt_then_mac(
        derive_shared_secret(env.sender, to), body
    )
    packet = bytes([(2 << 2) | route, len(path)]) + path + payload
    return packet, hashlib.sha256(body + env.sender_pub).digest()[:4]


async def receive(packet):
    result = await packet_processor.process_raw_packet(packet, timestamp=int(time.time()))
    while identities._background:
        await asyncio.gather(*list(identities._background))
    return result


async def inbox(env):
    return await IdentityRepository.list_messages(env.extra_pub.hex(), limit=50)


async def test_flooded_dm_is_stored_and_answered_with_path_and_ack(env):
    packet, expected_ack = dm(env, "héllo", path=b"\x11\x22")
    result = await receive(packet)

    [message] = await inbox(env)
    assert (message.text, message.sender_name, message.ack_state) == ("héllo", "Ann", "sent")
    assert message.path_len == 2

    [frame] = env.radio.frames
    assert frame[:2] == bytes([65, 2])
    reply = parse_packet(frame[2:])
    assert (reply.route_type, reply.payload_type) == (RouteType.FLOOD, PayloadType.PATH)
    assert reply.path_length == 0
    decoded = try_decrypt_path(frame[2:], env.sender, env.extra_pub, env.sender_pub)
    assert decoded.returned_path == b"\x11\x22"
    assert decoded.extra_type == PayloadType.ACK
    assert decoded.extra[:4] == expected_ack

    # Kept away from everything that acts as the radio's identity.
    assert result["decrypted"] is False
    assert await MessageRepository.get_all(limit=10) == []
    kinds = [kind for kind, _ in env.events]
    assert "message" not in kinds
    assert kinds.count("identity_message") == 2  # arrival, then acknowledged


async def test_direct_dm_gets_a_bare_ack_along_the_known_route(env):
    await ContactRepository.update_direct_path(env.sender_pub.hex(), "aabbccdd", 2, 1, updated_at=1)
    packet, expected_ack = dm(env, route=RouteType.DIRECT)
    await receive(packet)
    [frame] = env.radio.frames
    reply = parse_packet(frame[2:])
    assert frame[1] == 0
    assert (reply.route_type, reply.payload_type) == (RouteType.DIRECT, PayloadType.ACK)
    assert (reply.path, reply.path_length, reply.path_hash_size) == (b"\xaa\xbb\xcc\xdd", 2, 2)
    assert reply.payload[:4] == expected_ack


async def test_direct_dm_without_a_known_route_floods_the_ack(env):
    packet, expected_ack = dm(env, route=RouteType.DIRECT)
    await receive(packet)
    reply = parse_packet(env.radio.frames[0][2:])
    assert (reply.route_type, reply.payload_type) == (RouteType.FLOOD, PayloadType.ACK)
    assert reply.payload[:4] == expected_ack


async def test_flood_replies_use_the_region_and_path_width_of_the_radio(env, monkeypatch):
    monkeypatch.setattr(radio_manager, "path_hash_mode", 1)
    await AppSettingsRepository.update(flood_scope="#Quebec")
    await receive(dm(env)[0])
    reply = parse_packet(env.radio.frames[0][2:])
    assert reply.route_type == RouteType.TRANSPORT_FLOOD
    assert reply.path_hash_size == 2
    assert reply.transport_codes == (
        compute_transport_code("Quebec", PayloadType.PATH, reply.payload),
        0,
    )


async def test_repeats_are_answered_once_and_retries_again_without_duplicating(env):
    await receive(dm(env)[0])
    await receive(dm(env, path=b"\x33")[0])  # same packet through a repeater
    assert len(env.radio.frames) == 1
    await receive(dm(env, attempt=1)[0])  # the sender did not hear us
    assert len(env.radio.frames) == 2
    assert len(await inbox(env)) == 1


async def test_failed_ack_is_reported_and_a_later_retry_fixes_it(env):
    env.radio.reply = SimpleNamespace(type=EventType.ERROR, payload={"reason": "timeout"})
    await receive(dm(env)[0])
    assert (await inbox(env))[0].ack_state == "failed"
    env.radio.reply = OK
    await receive(dm(env, attempt=1)[0])
    assert (await inbox(env))[0].ack_state == "sent"


async def test_old_firmware_still_receives_and_is_asked_only_once(env):
    env.radio.reply = SimpleNamespace(type=EventType.ERROR, payload={"error_code": 1})
    await receive(dm(env, "one")[0])
    await receive(dm(env, "two")[0])
    assert [m.ack_state for m in await inbox(env)] == ["unsupported", "unsupported"]
    assert len(env.radio.frames) == 1


async def test_dm_for_the_radio_identity_is_untouched(env):
    result = await receive(dm(env, to=derive_public_key(env.own))[0])
    assert result["decrypted"] is True
    assert env.radio.frames == []
    assert await inbox(env) == []


async def test_works_when_the_radio_does_not_export_its_key(env):
    keystore.clear_keys()
    await receive(dm(env)[0])
    assert len(await inbox(env)) == 1


async def test_steps_aside_when_the_key_becomes_the_radios(env):
    keystore.set_private_key(env.extra)
    await receive(dm(env)[0])
    assert await inbox(env) == []
    assert env.radio.frames == []


async def test_disabled_and_blocked_are_ignored(env):
    await AppSettingsRepository.update(blocked_keys=[env.sender_pub.hex()])
    await receive(dm(env, "blocked")[0])
    await AppSettingsRepository.update(blocked_keys=[])
    await IdentityRepository.update(env.extra_pub.hex(), name=None, enabled=False)
    await identities.reload()
    await receive(dm(env, "disabled")[0])
    assert await inbox(env) == []
    assert env.radio.frames == []


async def test_path_returned_to_an_extra_identity_teaches_the_route(env):
    payload = bytes([env.extra_pub[0], env.sender_pub[0]]) + identities._encrypt_then_mac(
        derive_shared_secret(env.sender, env.extra_pub), b"\x02\x44\x55\xff1234"
    )
    await receive(bytes([(8 << 2) | RouteType.DIRECT, 0]) + payload)
    contact = await ContactRepository.get_by_key(env.sender_pub.hex())
    assert (contact.direct_path, contact.direct_path_len) == ("4455", 2)


@pytest.mark.parametrize(
    ("flood", "route", "priority"), [(True, RouteType.FLOOD, 3), (False, RouteType.DIRECT, 0)]
)
async def test_advert_is_signed_by_the_identity(env, flood, route, priority):
    await identities.send_advert(identities.get_key(env.extra_pub.hex()), flood=flood)
    [frame] = env.radio.frames
    packet = parse_packet(frame[2:])
    assert (frame[1], packet.route_type, packet.path_length) == (priority, route, 0)
    assert verify_advert_signature(packet.payload)
    advert = parse_advertisement(packet.payload, raw_packet=frame[2:])
    assert (advert.public_key.lower(), advert.name) == (env.extra_pub.hex(), "Second")
    assert (await IdentityRepository.get(env.extra_pub.hex())).last_advert_at


async def test_api_lifecycle_never_returns_the_private_key(env, client):
    created = await client.post("/api/identities", json={"name": "Third"})
    assert created.status_code == 200
    key = created.json()["public_key"]
    secret = identities.get_key(key).private_key.hex()
    listing = await client.get("/api/identities")
    assert len(listing.json()["identities"]) == 2
    assert secret not in created.text + listing.text
    assert (await client.get(f"/api/identities/{key}/private-key")).status_code == 403

    renamed = await client.patch(f"/api/identities/{key}", json={"name": "Trois"})
    assert (renamed.json()["name"], renamed.json()["enabled"]) == ("Trois", True)
    assert (await client.delete(f"/api/identities/{key}")).status_code == 200
    assert identities.get_key(key) is None
    assert (await client.delete(f"/api/identities/{key}")).status_code == 404


async def test_api_rejects_bad_and_duplicate_keys(env, client):
    async def add(name="X", key=None):
        body = {"name": name, "private_key": key}
        return (await client.post("/api/identities", json=body)).status_code

    assert await add(key="zz") == 422
    assert await add(key="ff" * 64) == 422
    assert await add(name="a:b") == 422
    assert await add(name="é" * 16) == 422
    assert await add(key=env.own.hex()) == 409
    assert await add(key=env.extra.hex()) == 409


async def test_api_inbox_and_read_state(env, client):
    for text in ("one", "two"):
        await receive(dm(env, text)[0])
    base = f"/api/identities/{env.extra_pub.hex()}"
    newest, oldest = (await client.get(f"{base}/messages")).json()
    assert (newest["text"], oldest["text"]) == ("two", "one")
    older = await client.get(f"{base}/messages", params={"before_id": newest["id"]})
    assert [m["text"] for m in older.json()] == ["one"]
    await client.post(f"{base}/mark-read", json={"up_to_id": oldest["id"]})
    assert (await client.get("/api/identities")).json()["identities"][0]["unread_count"] == 1
    await client.delete(base)
    assert await inbox(env) == []


async def set_listen_only(client, env, value):
    return await client.patch(f"/api/identities/{env.extra_pub.hex()}", json={"listen_only": value})


async def test_listen_only_receives_but_transmits_nothing(env, client):
    assert (await set_listen_only(client, env, True)).json()["listen_only"] is True
    await receive(dm(env)[0])
    [message] = await inbox(env)
    assert (message.text, message.ack_state) == ("hello", "listen_only")
    arrivals = [data for kind, data in env.events if kind == "identity_message"]
    assert [a["message"]["ack_state"] for a in arrivals] == ["listen_only"]
    assert identities.get_key(env.extra_pub.hex()).listen_only
    assert env.radio.frames == []


async def test_leaving_listen_only_answers_again(env, client):
    await set_listen_only(client, env, True)
    await receive(dm(env)[0])
    await set_listen_only(client, env, False)
    await receive(dm(env, attempt=1)[0])
    assert [m.ack_state for m in await inbox(env)] == ["sent"]
    assert len(env.radio.frames) == 1


async def test_listen_only_ignores_routes_returned_to_the_other_node(env, client):
    await set_listen_only(client, env, True)
    payload = bytes([env.extra_pub[0], env.sender_pub[0]]) + identities._encrypt_then_mac(
        derive_shared_secret(env.sender, env.extra_pub), b"\x02\x44\x55\xff1234"
    )
    await receive(bytes([(8 << 2) | RouteType.DIRECT, 0]) + payload)
    contact = await ContactRepository.get_by_key(env.sender_pub.hex())
    assert contact.direct_path_len == -1


async def test_listen_only_refuses_adverts_and_can_be_set_when_adding(env, client, monkeypatch):
    monkeypatch.setattr(type(identities.radio_manager), "require_connected", lambda self: None)
    created = await client.post("/api/identities", json={"name": "Home", "listen_only": True})
    assert created.json()["listen_only"] is True
    key = created.json()["public_key"]
    assert (await client.post(f"/api/identities/{key}/advertise", json={})).status_code == 409
    assert env.radio.frames == []
