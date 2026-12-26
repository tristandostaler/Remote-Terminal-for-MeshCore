"""Extra identities: receiving, acknowledging, advertising and sending for more than one key."""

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
    try_decrypt_dm,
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
    RawPacketRepository,
)
from app.services import historical_decrypt

OK = SimpleNamespace(type=EventType.OK, payload={})


class FakeRadio:
    def __init__(self):
        self.frames: list[bytes] = []
        self.reply = OK
        self.commands = self
        self.self_info = {}
        self.is_connected = True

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
    identities._awaited_acks.clear()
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


async def store_undecrypted(packet, at):
    await RawPacketRepository.create(packet, at)


async def sweep(client, env, path="", **body):
    response = await client.post(f"/api/packets/decrypt/historical{path}", json=body or None)
    await historical_decrypt.wait_until_idle(timeout=10)
    return response, historical_decrypt.get_status().last


async def test_retry_finds_stored_messages_without_answering(env, client):
    await receive(dm(env, "live")[0])
    env.radio.frames.clear()
    await store_undecrypted(dm(env, "old", ts=1000, path=b"\x11")[0], 1000)
    await store_undecrypted(dm(env, "old", ts=1000, attempt=1)[0], 1010)  # a sender's retry
    await store_undecrypted(dm(env, "for the radio", to=derive_public_key(env.own))[0], 1020)

    key = env.extra_pub.hex()
    response, last = await sweep(client, env, key_type="identity", identity_public_key=key)
    assert response.status_code == 202
    assert (last.kind, last.status, last.decrypted) == ("identity", "complete", 1)
    assert [(t.kind, t.key, t.decrypted) for t in last.targets] == [("identity", key, 1)]

    live, old = await inbox(env)  # by the time heard, although "old" was stored last
    assert (live.text, old.text, old.ack_state, old.received_at) == (
        "live",
        "old",
        "recovered",
        1000,
    )
    assert old.id > live.id and not old.read
    older = await IdentityRepository.list_messages(key, limit=5, before_id=live.id)
    assert [m.text for m in older] == ["old"]
    assert env.radio.frames == []
    assert await MessageRepository.get_all(limit=10) == []

    _, last = await sweep(client, env, key_type="identity", identity_public_key=key)
    assert last.decrypted == 0


async def test_retry_with_all_keys_includes_identities_that_are_on(env, client):
    await store_undecrypted(dm(env, "old")[0], 1000)
    base = f"/api/identities/{env.extra_pub.hex()}"
    await client.patch(base, json={"enabled": False})
    _, last = await sweep(client, env, "/all-channels")
    assert (last.label, last.decrypted) == ("All rooms (1 key)", 0)
    await client.patch(base, json={"enabled": True})
    _, last = await sweep(client, env, "/all-channels")
    assert (last.kind, last.label) == ("channels", "All rooms and identities (2 keys)")
    assert [(t.kind, t.decrypted) for t in last.targets] == [("identity", 1)]


async def test_retry_skips_blocked_senders_and_our_own_echoes(env, client):
    sent = await IdentityRepository.store_outgoing(
        identity_key=env.extra_pub.hex(),
        contact_key=env.sender_pub.hex(),
        contact_name="Ann",
        text="mine",
        now=2000,
    )
    # What our own packet looks like when both keys start with the same byte.
    await store_undecrypted(dm(env, "mine", ts=sent.sender_timestamp)[0], 2000)
    key = env.extra_pub.hex()
    _, last = await sweep(client, env, key_type="identity", identity_public_key=key)
    assert last.decrypted == 0
    await store_undecrypted(dm(env, "blocked")[0], 2001)
    await AppSettingsRepository.update(blocked_keys=[env.sender_pub.hex()])
    _, last = await sweep(client, env, key_type="identity", identity_public_key=key)
    assert last.decrypted == 0


async def test_retry_refuses_unknown_and_radio_identities(env, client):
    response, _ = await sweep(client, env, key_type="identity", identity_public_key="ab" * 32)
    assert response.status_code == 404
    keystore.set_private_key(env.extra)
    response, _ = await sweep(
        client, env, key_type="identity", identity_public_key=env.extra_pub.hex()
    )
    assert response.status_code == 400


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


async def test_listen_only_refuses_adverts_and_can_be_set_when_adding(env, client):
    created = await client.post("/api/identities", json={"name": "Home", "listen_only": True})
    assert created.json()["listen_only"] is True
    key = created.json()["public_key"]
    assert (await client.post(f"/api/identities/{key}/advertise", json={})).status_code == 409
    assert env.radio.frames == []


# --- Sending ---


class Recipient:
    """Decrypts what the radio transmits as Ann would, and answers the chosen attempts."""

    def __init__(self, env, *, answer_from=0, flood_reply=False):
        self.env, self.answer_from, self.flood_reply = env, answer_from, flood_reply
        self.heard = []
        env.radio.send = self.send

    async def send(self, frame, expected=None, timeout=None):
        env = self.env
        env.radio.frames.append(bytes(frame))
        packet = parse_packet(frame[2:])
        dm = try_decrypt_dm(frame[2:], env.sender, env.extra_pub, our_public_key=env.sender_pub)
        self.heard.append((frame[1], packet, dm))
        if len(self.heard) > self.answer_from:
            body = dm.timestamp.to_bytes(4, "little") + bytes([dm.flags]) + dm.message.encode()
            ack = hashlib.sha256(body + env.extra_pub).digest()[:4] + b"\x00\x07"
            if self.flood_reply:
                payload = bytes([env.extra_pub[0], env.sender_pub[0]])
                payload += identities._encrypt_then_mac(
                    derive_shared_secret(env.sender, env.extra_pub), b"\x01\x44\x03" + ack
                )
                reply = bytes([(8 << 2) | RouteType.FLOOD, 0]) + payload
            else:
                reply = bytes([(3 << 2) | RouteType.DIRECT, 0]) + ack
            # Before the radio even confirms the send: the earliest it can arrive.
            await packet_processor.process_raw_packet(reply, timestamp=int(time.time()))
        return env.radio.reply


async def post(client, env, text="hi", contact=None):
    return await client.post(
        f"/api/identities/{env.extra_pub.hex()}/messages",
        json={"contact_key": contact or env.sender_pub.hex(), "text": text},
    )


async def settle():
    while identities._background:
        await asyncio.gather(*list(identities._background))


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(identities, "_ack_wait_seconds", lambda packet: 0.02)


async def test_reply_is_flooded_without_a_route_and_confirmed_by_the_path_answer(env, client):
    ann = Recipient(env, flood_reply=True)
    sent = await post(client, env, " héllo ")
    assert sent.status_code == 200
    assert (sent.json()["outgoing"], sent.json()["ack_state"]) == (True, "pending")
    await settle()
    [(priority, packet, dm_)] = ann.heard
    assert (priority, packet.route_type) == (1, RouteType.FLOOD)
    assert (dm_.message, dm_.flags) == ("héllo", 0)
    [message] = await inbox(env)
    assert (message.ack_state, message.read, message.sender_name) == ("delivered", True, "Ann")
    # The answer taught us the way to Ann.
    assert (await ContactRepository.get_by_key(env.sender_pub.hex())).direct_path == "44"
    assert await MessageRepository.get_all(limit=10) == []
    assert "message" not in [kind for kind, _ in env.events]


async def test_reply_uses_the_known_route_then_floods_last(env, client, quick):
    await ContactRepository.update_direct_path(env.sender_pub.hex(), "aabb", 2, 0, updated_at=1)
    await AppSettingsRepository.update(max_message_retries=3)
    ann = Recipient(env, answer_from=99)
    await post(client, env)
    await settle()
    routes = [(priority, p.route_type, p.path) for priority, p, _ in ann.heard]
    direct = (0, RouteType.DIRECT, b"\xaa\xbb")
    assert routes == [direct, direct, (1, RouteType.FLOOD, b"")]
    # One message to Ann, but packets repeaters will not mistake for each other.
    assert len({d.timestamp for *_, d in ann.heard}) == 1
    assert [d.flags for *_, d in ann.heard] == [0, 1, 2]
    [message] = await inbox(env)
    assert message.ack_state == "undelivered"

    # An answer to the first attempt that arrives after giving up still counts.
    first = next(iter(identities._awaited_acks))
    assert await identities.apply_ack_code(first)
    assert (await inbox(env))[0].ack_state == "delivered"
    assert not identities._awaited_acks


async def test_retry_stops_once_acknowledged(env, client, quick):
    ann = Recipient(env, answer_from=1)
    await post(client, env)
    await settle()
    assert len(ann.heard) == 2
    assert (await inbox(env))[0].ack_state == "delivered"


async def test_turning_on_listen_only_stops_retries(env, client, quick):
    ann = Recipient(env, answer_from=99)
    original = ann.send

    async def send(*args, **kwargs):
        result = await original(*args, **kwargs)
        await IdentityRepository.update(env.extra_pub.hex(), listen_only=True)
        await identities.reload()
        return result

    env.radio.send = send
    await post(client, env)
    await settle()
    assert len(ann.heard) == 1
    assert (await inbox(env))[0].ack_state == "undelivered"


async def test_failed_and_unsupported_sends_are_reported(env, client):
    env.radio.reply = SimpleNamespace(type=EventType.ERROR, payload={"reason": "x"})
    await post(client, env, "one")
    await settle()
    env.radio.reply = SimpleNamespace(type=EventType.ERROR, payload={"error_code": 1})
    await post(client, env, "two")
    await settle()
    assert [m.ack_state for m in await inbox(env)] == ["unsupported", "failed"]
    assert (await post(client, env, "three")).status_code == 422


async def test_longest_text_fits_and_a_long_route_falls_back_to_flood(env, client):
    await AppSettingsRepository.update(flood_scope="#Quebec")
    route = "11" * 20
    await ContactRepository.update_direct_path(env.sender_pub.hex(), route, 20, 0, updated_at=1)
    ann = Recipient(env)
    assert (await post(client, env, "x" * 156)).status_code == 422
    await post(client, env, "x" * 155)
    await settle()
    await post(client, env, "x" * 100)
    await settle()
    assert [p.route_type for _, p, _ in ann.heard] == [RouteType.TRANSPORT_FLOOD, RouteType.DIRECT]
    assert [len(d.message) for *_, d in ann.heard] == [155, 100]


async def test_send_is_refused_when_it_cannot_or_must_not_go_out(env, client):
    async def status(**kwargs):
        return (await post(client, env, **kwargs)).status_code

    room = "0c" * 32
    await ContactRepository.upsert(ContactUpsert(public_key=room, name="Room", type=3))
    own = derive_public_key(env.own).hex()
    await ContactRepository.upsert(ContactUpsert(public_key=own, name="Me", type=1))
    assert await status(text="  ") == 422
    assert await status(contact="ee" * 32) == 404
    assert await status(contact=room) == 422
    assert await status(contact=own) == 422
    await set_listen_only(client, env, True)
    assert await status() == 409
    await client.patch(
        f"/api/identities/{env.extra_pub.hex()}", json={"listen_only": False, "enabled": False}
    )
    assert await status() == 409
    assert env.radio.frames == []
    assert await inbox(env) == []


async def test_echo_of_our_own_message_is_not_received(env, client):
    # Same first byte on both sides: the echo decrypts as if it were for us.
    while True:
        twin = identities.generate_private_key(set())
        if derive_public_key(twin)[0] == env.extra_pub[0]:
            break
    contact = derive_public_key(twin).hex()
    await ContactRepository.upsert(ContactUpsert(public_key=contact, name="Twin", type=1))
    env.radio.reply = SimpleNamespace(type=EventType.ERROR, payload={"reason": "x"})
    await post(client, env, contact=contact)
    await settle()
    await receive(env.radio.frames[0][2:])
    assert len(env.radio.frames) == 1
    assert [m.outgoing for m in await inbox(env)] == [True]


async def test_same_text_in_the_same_second_stays_separate(env, client):
    Recipient(env)
    now = int(time.time())
    for _ in range(2):
        await post(client, env, "ok")
    await settle()
    sent = await inbox(env)
    assert len({m.sender_timestamp for m in sent}) == 2
    await receive(dm(env, "ok", ts=sent[0].sender_timestamp)[0])
    messages = await inbox(env)
    assert [m.outgoing for m in messages] == [False, True, True]
    assert messages[1].received_at >= now


async def test_interrupted_sends_are_closed_at_startup(env):
    async def outgoing(state):
        message = await IdentityRepository.store_outgoing(
            identity_key=env.extra_pub.hex(), contact_key="aa", contact_name=None, text=state, now=1
        )
        await IdentityRepository.set_ack_state(message.id, state)

    for state in ("pending", "waiting", "delivered"):
        await outgoing(state)
    await IdentityRepository.close_interrupted_sends()
    assert [m.ack_state for m in await inbox(env)] == ["delivered", "undelivered", "failed"]


def test_ack_wait_follows_the_radio_settings(monkeypatch):
    def wait(packet, **info):
        monkeypatch.setattr(
            radio_manager, "_meshcore", SimpleNamespace(self_info=info, is_connected=True)
        )
        return identities._ack_wait_seconds(packet)

    flood = bytes([(2 << 2) | RouteType.FLOOD, 0]) + bytes(50)
    near = bytes([(2 << 2) | RouteType.DIRECT, 0]) + bytes(50)
    far = bytes([(2 << 2) | RouteType.DIRECT, 3]) + bytes(50)
    fast = {"radio_sf": 7, "radio_bw": 62.5, "radio_cr": 5}
    slow = {"radio_sf": 11, "radio_bw": 62.5, "radio_cr": 5}
    assert wait(flood) == identities.DEFAULT_ACK_WAIT_SECONDS
    assert wait(near, **fast) < wait(far, **fast)
    assert 1 < wait(flood, **fast) < wait(flood, **slow) < 90


async def test_migration_keeps_messages_and_ids(tmp_path):
    import importlib

    import aiosqlite

    async with aiosqlite.connect(tmp_path / "old.db") as conn:
        for name in ("_097_identities", "_098_identity_listen_only"):
            await importlib.import_module(f"app.migrations.{name}").migrate(conn)
        await conn.execute(
            "INSERT INTO identities (public_key, private_key, name, created_at) "
            "VALUES ('k', 'p', 'n', 1)"
        )
        await conn.execute(
            "INSERT INTO identity_messages (id, identity_key, contact_key, text, "
            "sender_timestamp, received_at, ack_state, read) VALUES (9, 'k', 'c', 't', 1, 2, 'sent', 1)"
        )
        await conn.commit()
        migration = importlib.import_module("app.migrations._099_identity_outgoing")
        await migration.migrate(conn)
        await migration.migrate(conn)
        cursor = await conn.execute(
            "SELECT id, text, ack_state, read, outgoing FROM identity_messages"
        )
        assert await cursor.fetchall() == [(9, "t", "sent", 1, 0)]
