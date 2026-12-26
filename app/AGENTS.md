# Backend AGENTS.md

This document is the backend working guide for agents and developers.
Keep it aligned with `app/` source files and router behavior.

## Stack

- FastAPI
- aiosqlite
- Pydantic
- MeshCore Python library (`meshcore` from PyPI)
- PyCryptodome

## Code Ethos

- Prefer strong domain modules over layers of pass-through helpers.
- Split code when the new module owns real policy, not just a nicer name.
- Avoid wrapper services around globals unless they materially improve testability or reduce coupling.
- Keep workflows locally understandable; do not scatter one reasoning unit across several files without a clear contract.
- Typed write/read contracts are preferred over loose dict-shaped repository inputs.

## Backend Map

```text
app/
├── main.py              # App startup/lifespan, router registration, static frontend mounting
├── api_docs.py          # OpenAPI description/tag metadata and docs route registration
├── config.py            # Env-driven runtime settings
├── channel_constants.py # Public/default channel constants shared across sync/send logic
├── database.py          # SQLite connection + base schema + migration runner
├── migrations/          # Schema migrations (SQLite user_version, per-version modules)
├── models.py            # Pydantic request/response models and typed write contracts (for example ContactUpsert)
├── version_info.py      # Unified version/build metadata resolution for debug + startup surfaces
├── repository/          # Data access layer (contacts, channels, messages, raw_packets, settings, fanout, push_subscriptions, repeater_telemetry, contact_telemetry, noise_floor, live_feed)
├── services/            # Shared orchestration/domain services
│   ├── messages.py              # Shared message creation, dedup, ACK application
│   ├── message_send.py          # Direct send, channel send, resend workflows
│   ├── dm_ingest.py             # Shared direct-message ingest / dedup seam for packet + fallback paths
│   ├── dm_ack_apply.py          # Shared DM ACK application over pending/buffered ACK state
│   ├── dm_ack_tracker.py        # Pending DM ACK state
│   ├── send_tracker.py          # In-flight send tasks by message id, so a send can be cancelled
│   ├── contact_reconciliation.py # Prefix-claim, sender-key backfill, name-history wiring
│   ├── flood_scope.py           # Firmware-version-aware flood-scope set/clear command seam
│   ├── radio_lifecycle.py       # Post-connect setup and reconnect/setup helpers
│   ├── radio_commands.py        # Radio config/private-key command workflows
│   ├── radio_cli.py             # Companion CLI over the host link (CMD 66 / RESP 29), reply caught by a reader tap
│   ├── rx_watchdog.py           # RX silence watchdog: packet-counter probe, reconnect, reboot
│   ├── radio_stats.py           # Local radio stats sampling; persists the noise-floor series
│   ├── live_feed.py             # Mirrors a CoreScope (live.meshcore.ca) channel feed; node-vs-live comparison
│   ├── live_feed_trace.py       # Live Compare trace: a message's routes per observer and per this node, hops resolved
│   ├── historical_decrypt.py    # Decrypt sweeps over stored packets: serial queue, progress events, recovered_at
│   └── radio_runtime.py         # Router/dependency seam over the global RadioManager
├── radio.py             # RadioManager transport/session state + lock management
├── radio_sync.py        # Polling, sync, periodic advertisement loop
├── decoder.py           # Packet parsing/decryption
├── packet_processor.py  # Raw packet pipeline, dedup, path handling
├── event_handlers.py    # MeshCore event subscriptions and ACK tracking
├── events.py            # Typed WS event payload serialization
├── websocket.py         # WS manager + broadcast helpers
├── security.py          # Optional app-wide HTTP Basic auth middleware for HTTP + WS
├── push/                # Web Push notification subsystem
│   ├── vapid.py                 # VAPID key generation, storage, caching
│   ├── send.py                  # pywebpush wrapper (async via thread executor)
│   └── manager.py               # Push dispatch: filter, build payload, concurrent send
├── bots/                # Bots workspace engine: triggers, cron, feeds, i18n (see bots/AGENTS_bots.md)
├── fanout/              # Fanout bus: MQTT, bots, webhooks, Apprise, SQS (see fanout/AGENTS_fanout.md)
├── virtual_node/        # Virtual companion node: TCP proxy speaking the companion protocol for other apps (see virtual_node/AGENTS_virtual_node.md)
│   ├── protocol.py              # Frame codecs (pure functions; round-tripped through meshcore's reader in tests)
│   └── server.py                # VirtualNodeServer: sessions, command policy, cache, forwarding, frame tap
├── stats_windows.py     # Statistics time-window keys and chart bucket sizing
├── send_attempts.py     # Bounds + clamp for the configurable direct-message attempt cap
├── telemetry_interval.py # Shared telemetry interval math for tracked-repeater scheduler
├── path_utils.py        # Path hex rendering and hop-width helpers
├── region_scope.py      # Normalize/validate regional flood-scope values
├── region_resolver.py   # Recompute transport codes per known region to name a packet's region
├── keystore.py          # Ephemeral private/public key storage for DM decryption
├── frontend_static.py   # Mount/serve built frontend (production)
└── routers/
    ├── health.py
    ├── debug.py
    ├── radio.py
    ├── contacts.py
    ├── channels.py
    ├── messages.py
    ├── packets.py
    ├── read_state.py
    ├── rooms.py
    ├── server_control.py   # Shared helpers for repeater/room CLI flows (not an APIRouter)
    ├── settings.py
    ├── fanout.py
    ├── repeaters.py
    ├── statistics.py
    ├── live_feed.py        # Live feed comparison status/sync/regions/stats/messages
    ├── push.py
    ├── virtual_node.py     # Operator view/actions for the virtual companion node
    └── ws.py
```

## Core Runtime Flows

### Incoming data

1. Radio emits events.
2. `on_rx_log_data` stores raw packet and tries decrypt/pipeline handling.
3. Shared message-domain services create/update `messages` and shape WS payloads.
4. Direct-message storage is centralized in `services/dm_ingest.py`; packet-processor DMs and `CONTACT_MSG_RECV` fallback events both route through that seam.
5. Channel messages have the same two routes: the raw RX-log frame decrypted by `packet_processor._process_group_text` (primary, carries path/SNR/RSSI) and, for channels resident in a radio slot, the firmware-decrypted copy pulled from the radio's queue and stored by `event_handlers.on_channel_message` -> `radio_sync.store_pulled_channel_message` (fallback, no path). Both land through the `CHAN` dedup index, so the second arrival collapses onto the first. The drain/poll loops store what they pull themselves and hold `radio_sync.inline_message_pull()` while doing so; the handler checks `is_inline_pull_active()` before its first `await` and stands down. The handler runs outside any radio operation, so when a pulled message names a non-resident (scratch) slot its `get_channel` lookup takes the operation lock first: meshcore-py neither serializes commands nor tags replies, and a concurrent slot scan would otherwise steal its `CHANNEL_INFO`. Resident slots are answered from memory. The periodic full sync suspends auto-fetch for the same reason.

### Outgoing messages

1. Send endpoints in `routers/messages.py` validate requests and delegate to `services/message_send.py`.
2. Service-layer send workflows call MeshCore commands, persist outgoing messages, and wire ACK tracking.
3. Endpoint broadcasts WS `message` event so all live clients update.
4. ACK/repeat updates arrive later as `message_acked` events.
5. Channel resend (`POST /messages/channel/{id}/resend`) strips the sender name prefix by exact match against the current radio name. This assumes the radio name hasn't changed between the original send and the resend. Name changes require an explicit radio config update and are rare, but the `new_timestamp=true` resend path has no time window, so a mismatch is possible if the name was changed between the original send and a later resend.

### Connection lifecycle

- `RadioManager.start_connection_monitor()` checks health every 5s.
- `RadioManager.post_connect_setup()` delegates to `services/radio_lifecycle.py`.
- Routers, startup/lifespan code, fanout helpers, and `radio_sync.py` should reach radio state through `services/radio_runtime.py`, not by importing `app.radio.radio_manager` directly.
- Shared reconnect/setup helpers in `services/radio_lifecycle.py` are used by startup, the monitor, and manual reconnect/reboot flows before broadcasting healthy state.
- `services/rx_watchdog.py` runs alongside the monitor. The link has no signal for "connected but the radio stopped pushing RX-log frames" (commands still answer, the socket stays open), and in the field that failure looked exactly like a quiet mesh: DMs kept arriving through the firmware queue while every Public message was lost. The watchdog measures silence from `RadioManager.note_rx_log_frame()` (fed by `on_rx_log_data`) or from `mark_rx_baseline()` at setup completion, and after `MESHCORE_RX_SILENCE_TIMEOUT_SECONDS` probes `STATS_PACKETS`. Only a `recv` counter that grew across a window with no frame proves the push path is wedged; then it reconnects, and on the next confirmed window sends `reboot` (at most once per 30 min). A firmware without packet stats gets probes and a warning, never an escalation. The probe itself is a command exchange, which is what un-wedged the link when this was observed.
- The watchdog never toasts. Lulls, recoveries, the reconnect and the reboot are all log lines only; the connection indicator the UI already shows reflects the reconnect, and a toast would duplicate it.
- `GET /radio/channel-slots` reads every slot from the radio under the operation lock and annotates each with residency, send-cache membership and whether RemoteTerm has the key (`known_name`); it is a button in the radio settings, not a poll. `POST /radio/cli` runs one firmware CLI command through `services/radio_cli.py`: the pinned meshcore-py (2.3.7) predates `CMD_RUN_CLI_COMMAND` (66) and `RESP_CODE_CLI_REPLY` (29), so the frame is built by hand and the reply is caught by a `reader.handle_rx` wrap installed with the other adapters in `register_event_handlers`. One command in flight at a time -- the reply carries no correlation id -- which the operation lock guarantees. **Most radios cannot do this at all**: the MeshCore CLI belongs to repeater and room-server firmware, and released companion firmware implements commands only up to 65, so it answers 66 with `ERR_CODE_UNSUPPORTED_CMD` (error code 1, in its `handleCmdFrame` final else). That error code is the authoritative signal and maps to `CliUnsupportedError` -> 501; it is latched on `radio_manager.cli_unsupported` for the connection (cleared in `_reset_connected_runtime_state`, same pattern as `raw_data_unsupported`), so a second attempt is refused without a radio round trip and `GET /radio/config` reports it as `cli_unsupported` for the settings panel to disable its input. The companion-protocol-14 check is only a pre-check that spares a round trip -- passing it does not mean the command exists. Any other error code is a genuinely failed command (502); silence is 504.
- `RadioManager.apply_tcp_keepalive()` sets `SO_KEEPALIVE` (idle `MESHCORE_TCP_KEEPALIVE_IDLE_SECONDS`, 3 probes at a third of that) on the socket meshcore-py opened. It runs at connect and again at every post-connect setup, because the library replaces the transport when it reconnects on its own.
- Setup still includes handler registration, key export, time sync, contact/channel sync, and advertisement tasks. The message-poll task always starts: by default it runs as a low-frequency hourly audit, and `MESHCORE_ENABLE_MESSAGE_POLL_FALLBACK=true` switches it to aggressive 10-second polling. That audit checks both missed-radio-message drift and channel-slot cache drift; cache mismatches are logged, toasted, and the send-slot cache is reset.
- Post-connect setup is timeout-bounded. If initial radio offload/setup hangs too long, the backend logs the failure and broadcasts an `error` toast telling the operator to reboot the radio and restart the server.
- `register_event_handlers` also installs the virtual node's frame tap (`app/virtual_node/server.py` `install_frame_tap`), so every inbound radio frame is seen by the virtual companion node before the library parses it.

### Virtual companion node

`app/virtual_node/` is an optional TCP server (`MESHCORE_VIRTUAL_NODE_ENABLED`, default port 5000) that speaks the MeshCore companion protocol so other apps use this server as their radio. It answers identity, contacts, channels, clock, battery and the inbound message queue from server state, caches read-only device queries for 30 s, and forwards everything else to the radio under `radio_operation`. App sends go through `services/message_send.py` like web sends, so they are stored, broadcast and ACK-tracked. `CMD_SEND_CHANNEL_DATA` (62) — every picture MCO Advanced sends, and every compressed channel message while its binary setting is on — is handled locally so the app's virtual slot is translated to the radio's, and GRP_DATA blobs are relayed to apps in both directions (`mirror_channel_data`). `websocket.broadcast_event` mirrors realtime `message`/`contact`/`channel` events into it. Returning apps (identified by APP_START name + peer address, cursor in `virtual_node_clients`, migration 084) are replayed the incoming messages they missed up to `MESHCORE_VIRTUAL_NODE_REPLAY_LIMIT`. Read `app/virtual_node/AGENTS_virtual_node.md` before changing the command policy.

## Important Behaviors

### Companion repeat mode

- Companion firmware (protocol version 9+) can relay mesh packets for other nodes. The flag is reported in the `DEVICE_INFO` frame (byte 80, parsed as `repeat`) and written through the `SET_RADIO_PARAMS` command's trailing repeat byte, so toggling it always re-sends the full radio parameter set (`app/services/repeat_mode.py`).
- Every `set_radio(...)` call carries the current repeat flag when firmware supports it, so a plain frequency change never clears repeat by omission.
- Firmware only relays on the shared off-grid frequencies. Devices that implement `GET_ALLOWED_REPEAT_FREQ` report the permitted ranges (units vary between Hz/kHz/MHz across builds and are normalized by magnitude); older ones fall back to 433/869/918 MHz, matching the official apps.
- `app/services/device_query.py` is the shared device-query seam: it returns the parsed payload *and* the raw frame, because stale `.pyc` copies of the meshcore reader silently drop the newest fields (`repeat`, `path_hash_mode`) from an otherwise healthy response.

### Multibyte routing

- Packet `path_len` values are hop counts, not byte counts.
- Hop width comes from the packet or radio `path_hash_mode`: `0` = 1-byte, `1` = 2-byte, `2` = 3-byte.
- Channel slot count comes from firmware-reported `DEVICE_INFO.max_channels`; do not hardcode `40` when scanning/offloading channel slots.
- Resident channels (`MESHCORE_RESIDENT_CHANNELS_ENABLED`, default on): `radio_sync.sync_and_offload_channels` still imports every slot into the DB, but then writes the resident set back -- `select_resident_channels`: Public, then favorites, then most recent `received_at`, then name, capped at `max_channels - 1` so one scratch slot stays free -- and clears only the rest. A slot already holding the right channel is not rewritten. `RadioManager` tracks them separately from the send cache (`set_resident_channels`, `get_resident_channel_slot`, `channel_key_for_slot` consults residents first); `channels.on_radio` mirrors the set. Joining a channel pins it into a free slot best-effort (`add_resident_channel_to_radio`, from the router, in a background task that waits for the radio lock, never blocking the response); deleting one drops the in-memory mapping synchronously (so a queued message can no longer resolve to it) and clears the slot in the background. A queued message whose resident slot maps to a channel no longer in the DB is dropped, never used to re-create the channel. The poll-loop audit (`audit_resident_channels`) re-pins any resident slot another client overwrote and clears the slot of a channel deleted while the radio was unreachable; it checks every slot on the hourly tick and one slot per tick (round-robin) in aggressive 10-second poll mode, so it never hogs the link. `routers/debug.py`'s channel audit counts resident slots as expected. Off, the original wipe-everything behaviour applies.
- Channel sends: a resident channel always sends from its pinned slot (no `set_channel` on reuse transports; on TCP the same key is rewritten into the same slot). Non-resident channels use a session-local LRU cache over the remaining scratch slots: repeated sends reuse the loaded slot, new channels fill free scratch slots, then evict the least recently used cached channel -- never a resident one.
- TCP radios do not reuse cached slot contents. For TCP, channel sends still force `set_channel(...)` before every send because this backend does not have exclusive device access.
- `MESHCORE_FORCE_CHANNEL_SLOT_RECONFIGURE=true` disables slot reuse on all transports and forces the old always-`set_channel(...)` behavior before every channel send.
- Contacts persist canonical direct-route fields (`direct_path`, `direct_path_len`, `direct_path_hash_mode`) so contact sync and outbound DM routing reuse the exact stored hop width instead of inferring from path bytes.
- Direct-route sources are limited to radio contact sync (`out_path`) and PATH/path-discovery updates. This mirrors firmware `onContactPathRecv(...)`, which replaces `ContactInfo.out_path` when a new returned path is heard.
- `route_override_path`, `route_override_len`, and `route_override_hash_mode` take precedence over the learned direct route for radio-bound sends.
- Advertisement paths are stored only in `contact_advert_paths` for analytics/visualization. They are not part of `Contact.to_radio_dict()` or DM route selection.
- `contact_advert_paths` identity is `(public_key, path_hex, path_len)` because the same hex bytes can represent different routes at different hop widths.

### Historical decryption

`app/services/historical_decrypt.py` owns every re-try of stored packets. Before it, the scan loop existed twice (packets router, channels router) and the DM one a third time in `packet_processor`.

- A sweep walks `raw_packets WHERE message_id IS NULL` and tries its keys per packet. **All keys are tried against each packet in one pass**, so an all-rooms sweep costs one scan, not one per room.
- **Sweeps are serialized.** Every sweep reads the same table, so concurrent ones only multiply disk reads; `submit_channel_sweep` / `submit_contact_sweep` queue behind the running one. `run_channel_sweep` / `run_contact_sweep` scan inline and return the final snapshot — that is what the worker calls, and what tests await.
- Recovered messages are stored with the packet's original `received_at` plus `recovered_at = now`. `received_at` is when it was *heard*; `recovered_at` is when it became readable. Everything downstream (the unread queries, the UI badge) keys off the second one. They are stored `realtime=False`, so no fanout, bots or push.
- Progress is a throttled `decrypt_progress` WS event: at most one per `PROGRESS_MIN_SECONDS`, and then only after `PROGRESS_PACKET_INTERVAL` more packets or a new find. The start and finish always emit. That tick is also the sweep's only yield point across a run of non-matching packets — the scan is synchronous CPU work between database batches.
- The snapshot lists only keys that found something. A sweep across every room would otherwise ship a row of zeroes per room on every tick.
- `GET /packets/decrypt/status` replays the same shape, so a client that loads mid-sweep is not blind to it.
- Extra identities are swept in the same pass as channels (`identity_targets`), or one at a time (`submit_identity_sweep`, `kind: "identity"`). `identities.StoredMessageRecovery` stores the finds in `identity_messages` with `ack_state` `recovered`; nothing is acknowledged and no `identity_message` event is sent, so clients refetch when the sweep ends. Those packets keep `message_id` NULL, so later sweeps meet them again and drop them as duplicates.
- The DM sweep takes the private key from `keystore`, never from the request (an explicit `private_key` still wins, for keys this node never exported).
- A sweep must never outlive the database it is reading: `stop_sweeps()` is called from the lifespan shutdown (before `db.disconnect()`) and from `tests/conftest.py` between cases.

### Read/unread state

- Server is source of truth (`contacts.last_read_at`, `channels.last_read_at`).
- `GET /api/read-state/unreads` returns counts, mention flags, `last_message_times`, `last_read_ats`, and `first_unread_ids`.
- `first_unread_ids` maps stateKey -> id of the oldest unread message, so the client can anchor the unread divider (and jump to it) without paging back through history. It is computed with `ROW_NUMBER() OVER (PARTITION BY type, conversation_key ORDER BY received_at, id)` — deliberately not `MIN(received_at)` with a bare id, because sender timestamps are whole seconds and same-second ties are routine, and not `MIN(id)`, because historical decryption inserts old messages with new ids.
- Unread is measured against `MAX(received_at, COALESCE(recovered_at, 0))`, not `received_at` alone. A message a sweep recovered was heard before the last read mark but only became readable now, so it has to count as unread or it is filed into the past unseen. Ordering stays on `received_at`, so the divider still anchors where the message belongs in the conversation, and `last_message_times` also stays on `received_at` — recovering old traffic must not reorder the sidebar.

### DM ingest + ACKs

- `services/dm_ingest.py` is the one place that should decide fallback-context resolution, DM dedup/reconciliation, and packet-linked vs. content-based storage behavior.
- `CONTACT_MSG_RECV` is a fallback path, not a parallel source of truth. If you change DM storage behavior, trace both `event_handlers.py` and `packet_processor.py`.
- DM ACK tracking is an in-memory pending/buffered map in `services/dm_ack_tracker.py`, with periodic expiry from `radio_sync.py`.
- Outgoing DMs send once inline, store/broadcast immediately after the first successful `MSG_SENT`, then may retry up to 2 more times in the background only when the initial `MSG_SENT` result includes an expected ACK code and the message remains unacked.
- DM retry timing follows the firmware-provided `suggested_timeout` from `PACKET_MSG_SENT`; do not replace it with a fixed app timeout unless you intentionally want more aggressive duplicate-prone retries.
- Direct-message send behavior is intended to emulate `meshcore_py.commands.send_msg_with_retry(...)` when the radio provides an expected ACK code: stage the effective contact route on the radio, send, wait for ACK, and on the final retry force flood via `reset_path(...)`.
- Non-final DM attempts use the contact's effective route (`override > direct > flood`). The final retry is intentionally sent as flood even when a routing override exists.
- DM ACK state is terminal on first ACK. Retry attempts may register multiple expected ACK codes for the same message, but sibling pending codes are cleared once one ACK wins so a DM should not accrue multiple delivery confirmations from retries.
- ACKs are delivery state, not routing state. Bundled ACKs inside PATH packets still satisfy pending DM sends, but ACK history does not feed contact route learning.
- DM ACKs are matched from two independent radio emissions, so confirmation does not depend on the radio surfacing a host control frame: (1) the `EventType.ACK`/`SEND_CONFIRMED` host frame via `event_handlers.on_ack`, and (2) the raw RF packet itself via `packet_processor.process_raw_packet`. The packet processor extracts ACK codes both from PATH-return packets (flood replies, ACK embedded in `extra`) and from standalone `PayloadType.ACK` packets (direct replies, 4-byte cleartext payload), feeding both into `apply_dm_ack_code`. This matters for companion firmwares (e.g. pyMC over TCP) that do not reliably emit a separate host ACK frame for direct-routed replies.

### Extra identities

`app/identities.py` receives and sends DMs for keys other than the radio's own. Read its module docstring for the invariants before changing it.

- Hooked in after the radio's identity: `process_raw_packet` offers a TEXT_MESSAGE to the extra identities only when the radio's key did not decrypt it. PATH packets are tried against every key, since a learned route belongs to the radio, not to a key.
- Storage is `identity_messages`, never `messages`, and such a packet is not reported as decrypted. Bots, push, fanout and the virtual node act as the radio's identity, so a DM for another identity must not reach them.
- The server builds the acknowledgement, as firmware would: a flooded DM gets a PATH return with the ACK inside, a direct one a bare ACK along `effective_route`. It goes out through `CMD_SEND_RAW_PACKET` (65, companion firmware v1.16.0+; not in `meshcore_py`, so sent as a raw frame). Repeats of one packet are answered once, a sender's retry again.
- Older firmware answers `ERR_CODE_UNSUPPORTED_CMD`: `radio_manager.raw_packet_unsupported` is set for the connection and messages are marked `unsupported`. Receiving still works.
- The radio does not report packets over 173 bytes (companion frame size), so the longest DMs never arrive.
- `listen_only` (per identity) keeps decrypting and storing but transmits nothing, for when another node holding the same key is on. PATH packets for it are ignored too: those routes start at the other node.
- Private keys are persisted in `identities`. The API returns one only with `MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT=true`, and the assistant's generic API tool is blocked from `/api/identities`.
- Sending (`send_message` → `_deliver`) is separate from `services/message_send.py`, which always sends as the radio's identity. The server composes each attempt, registers its ACK code *before* transmitting, waits as long as firmware would (`_ack_wait_seconds`, from the radio's settings) and floods the last attempt. `max_message_retries` applies, capped at 4 because the attempt number has two bits. `may_transmit` is checked again under the radio lock, so turning on `listen_only` stops retries.
- `packet_processor` offers every received ACK code to `identities.apply_ack_code` first, then to the radio's own DM tracking. Codes are kept after giving up, so a late answer still marks the message delivered. A restart closes unfinished sends (`close_interrupted_sends`).
- `identity_messages.ack_state` means our acknowledgement on incoming rows and delivery on `outgoing` rows; see the field description on `IdentityMessage`.

### Repeater settings editor

`app/services/repeater_settings.py` is the single catalog of everything the dashboard can configure on a repeater: the firmware key, the value type and its bounds, and whether the value can be read back. The routers do the CLI round trips; the module itself is pure (validation, formatting, reply parsing) and stays that way.

- The catalog is deliberately a **superset** of any one firmware build. An unknown key is answered by the generic config handler with `"??: <key>"` on `get` and `"unknown config: <key>"` on `set`, never with silence; a key the build knows but the board cannot honour (FEM gain, nRF52 power management, the battery ADC multiplier) answers `"Error: unsupported"` / `"... not supported"`. `is_unsupported_reply` treats all of those as `unsupported` so the UI locks the field. Do not add firmware-version gates per key — a key that stops existing degrades on its own. The catalog mirrors `handleGetCmd`/`handleSetCmd` in the firmware's `src/helpers/CommonCLI.cpp`; when adding a key, copy its bounds and its spelling quirks from there (`rxdelay` but `direct.txdelay`; `bridge.source` reads back `logRx`/`logTx` but is written `rx`/`tx`, hence `reply_aliases`).
- **Not every key is `set <key> <value>` with `on`/`off`.** The admin password is a bare top-level `password <new>` command (`set_verb=None`; `set password` is answered "unknown config"), and `multi.acks` is parsed with `atoi`, so it must be written `1`/`0` (`bool_style="digit"`) — the word `on` reads as zero and turns the feature off. `command_hint` is what the UI shows beside the field, so a key with an odd command shape still reads correctly there. `prv.key` and `set freq` are deliberately absent: the firmware only honours them from the serial console.
- **`no_reply` is not `unsupported`.** The firmware routes no CLI text at all for a guest or read-only client, so a session that is not admin reads every setting as `no_reply`; that is what `cli_responsive` on the read response tells the UI. Because each of those costs a full 10-second timeout, a read passes `abort_after_silent` to `batch_cli_fetch` and abandons the rest of the batch after three unanswered commands in a row — half a minute to learn nothing is listening, rather than several minutes. A single answer resets the streak, so a lossy link does not truncate a read that is working.
- **Values are validated before anything is sent.** A batch is prepared in full (unknown key → 400, bad value → 422, duplicate key → 400) so a typo in one field cannot half-apply the rest. String values reject control characters and newlines outright: everything is sent as the tail of a one-line CLI command, so a newline would be a second command smuggled onto the repeater.
- Password values (`password`, `guest.password`, `bridge.secret`) are `sensitive`: they go out on the wire but are redacted out of the apply response and the server log, and the admin password is `readable=False` because the firmware cannot return it. The firmware echoes a new admin password back in its reply (`password now: ...`), so the apply route redacts the value out of a sensitive setting's reply too.
- **A value is read off the air once.** The node-info pane reads `name`/`lat`/`lon` and owner-info reads the owner note (binary request) and `guest.password`; those endpoints build their commands from the catalog and answer the same replies a second time as `settings` entries (`_setting_value`), so the dashboard fills the editor from the pane fetch. The settings read takes `exclude_keys` for exactly this: "load all" passes the keys the panes already covered. Keep the two in step — a pane that starts reading another catalog key should emit it as an entry, and the frontend's `PANE_SETTING_FIELDS` should list it.

### Server login route escalation

`prepare_authenticated_contact_connection` (`routers/server_control.py`, shared by repeater and room login) sends one login over the contact's effective route. If that draws **no reply at all**, it calls `reset_path(...)` and retries exactly once as flood.

This is intentionally *more* than the reference implementations do — do not "correct" it back to single-shot:
- Firmware `BaseChatMesh::sendLogin` picks flood only when `out_path_len == OUT_PATH_UNKNOWN` and never retries; `CMD_SEND_LOGIN` calls it once.
- `meshcore_py` has `send_msg_with_retry` (with `flood_after` + `reset_path`) but no login equivalent — `send_login`/`send_login_sync` are single-shot.
- Firmware only clears a stale path when the *host* asks (`CMD_RESET_PATH`); client-side path learning is otherwise passive via `onContactPathRecv`.

Escalating is still correct because the **server** side treats an inbound flood as its cue to relearn the return path (`simple_repeater`/`simple_room_server`: `if (is_flood) client->out_path_len = OUT_PATH_UNKNOWN`). A flood login is therefore what repairs a broken route in both directions, and login gates the whole repeater dashboard.

Escalation is bounded to one extra attempt and only fires when:
- the first attempt **timed out**. `LOGIN_FAILED` means the server heard us and refused, so the route is fine and retrying only hammers it with bad credentials; a send error is a local radio problem a different route will not fix.
- the contact was **not already on flood** (`effective_route_source != "flood"`), since the retry would otherwise be byte-identical.

The retry deliberately does not re-run `_ensure_on_radio` — re-adding the contact would restore the route just cleared. `reset_path` clears the route on the radio only; the stored contact route is untouched, so the next `add_contact` re-stages it. That mirrors the DM retry and keeps one bad login from discarding a route that may be fine.

### Echo/repeat dedup

- Channel message uniqueness (`idx_messages_dedup_null_safe`): `(type, conversation_key, text, COALESCE(sender_timestamp, 0))` where `type = 'CHAN'`.
- Incoming PRIV message uniqueness (`idx_messages_incoming_priv_dedup`): `(type, conversation_key, text, COALESCE(sender_timestamp, 0), COALESCE(sender_key, ''))` where `type = 'PRIV' AND outgoing = 0` — `sender_key` was added in migration 056 to distinguish room-server posts from different senders in the same second.
- Duplicate insert is treated as an echo/repeat: the new path (if any) is appended, and the ACK count is incremented only for outgoing channel messages. Incoming direct messages with the same dedup identity also collapse onto one stored row, with later observations merging path data instead of creating a second DM.

### MCMP text compression

- MCMP (`app/compression/`) is a Python port of meshcore-open's arithmetic text compressor (n-gram model in `models/model-en-ru.json`), wire-compatible with it and dimapanov/mesh-compressor. Compressed bodies ride as ordinary message text behind an `mcmp2:` (v2) or `mcmp3:` (v3 metadata container) prefix.
- **Decode on ingest:** `decode_incoming_body()` is called at every message ingest route — `create_message_from_decrypted` and `create_fallback_channel_message` (channels, raw-RF + get_msg) and `_store_direct_message` (DMs) — so the DB/search/bots see plaintext and content dedup stays consistent across routes. It never raises; a non-MCMP or malformed body is stored unchanged.
- **Encode on send:** opt-in per conversation via `contacts.mcmp_enabled` / `channels.mcmp_enabled` (migration 066); the transport is selectable via `mcmp_version` (2 or 3; migration 067, default 2). `message_send.py` compresses only the transmitted body — v2 uses "only if smaller", v3 always wraps its container (carrying the message timestamp). The stored/broadcast text stays plaintext. `encode_outbound(text, version=, timestamp=)` is deterministic (v3 uses the sender timestamp) so DM retries and channel resends send identical bytes.
- **Bots:** MCMP is transparent to bots. Incoming handlers see decoded plaintext (decode runs at ingest, before the broadcast the bot engine consumes), and `ctx.reply`/`send`/`send_dm` go through the same send path, so bot replies compress per the target conversation's `mcmp_enabled`/`mcmp_version`. `ctx.reply_split` sizes parts by their *compressed* wire length when the conversation has MCMP enabled (`split_text_compressed`), so it packs more text per message. Its budget comes from `resolve_message_budget` (156 bytes for a DM, 156 minus the radio's `"<name>: "` framing for a channel) -- the same number the image transport and the compose counter use; a flat budget let channel parts overrun the frame, and a truncated MCMP part just decodes short with no error.
- **Over GRP_DATA, not only as text:** MCO Advanced's `channelsSendAsBinary` setting is **on by default**, so a compressed *channel* message from a current build arrives as a binary GRP_DATA blob rather than as `mcmp2:`/`mcmp3:` text — legacy type `0xFFF1` (v2 body) or app type `0x0120` subtype 2 (the v3 container). `app/imaging/aeic/channel_data_text.py` unwraps the envelope and hands the body to the same codec; `channel_data_ingest.handle_channel_data` then stores it through `create_fallback_channel_message`, so both delivery paths (frame 27 and raw RF) and both wire forms produce one ordinary channel message. The decoder is not self-checking — fed anything it returns *something* — so a decoded body that is not plausible prose (empty, control characters, or the decoder's 4096-char hard limit) is refused and the blob is treated as unsupported media, as before.
- **Not implemented:** v3 Ed25519 signing (needs firmware) — v3 is sent unsigned and signed v3 from peers is decoded with the signature skipped, never verified. Decode is lenient (no re-encode verify) to tolerate cross-libm float drift.
- **Per-message facts:** `app/compression/metadata.py` turns a (plaintext, wire payload) pair into the codec + byte counts the chat meta line renders. One symmetric entry point serves both directions — `describe_compression()` on send, `decode_and_describe()` on ingest — so a sent and a received copy of the same message report identical numbers. Persisted on the row (see below), never recomputed at render time.
  - The **ratio** is measured over `payload_bytes`, the compressed-text segment, which for v3 *excludes* the container header. That matches meshcore-open (`lib/models/message_compression.dart`) so both clients quote the same percentage for one message. `wire_bytes` separately records what actually went on air, because a v3 container can be *larger* on air than v2 for the same text — quoting only the ratio would misrepresent the airtime, so the UI puts `wire_bytes` in the tooltip.
  - The ratio is measured against the message **body**, not the stored text: the firmware prepends `"<name>: "` to channel messages outside the compressed payload, so counting the prefix would understate the saving.

### MCOtxt text compression

- MCOtxt (`app/compression/mcotxt.py`) is a Python port of MeshCore Open Advanced's MCOtxt v1 codec (HDDen/meshcore-open, MIT; wire spec `docs/MCOTXT_V1_PROTOCOL.md` there). Instead of MCMP's arithmetic coder it predicts each next letter from a frozen TOP-4 table per language and spends a 2-9 bit token per character (~5.2-5.5 bits/char), with case, language-switch and raw-UTF-8 escapes. Seven tables ship in `models/mcotxt-v1.json` (EN RU FR DE IT UK BE, generation 0), exported from the Dart registry; each is checked against upstream's frozen SHA-256 wire hash on load and refuses to load on a mismatch. Over the `mct:` text transport it saves ~15% on English and ~50% on Russian chat, against MCMP's 55-75%, so its point is interop with MCO Advanced users who chose it (and node-side decoding by South Edition / Luchik firmware), not size. Text it would normalise (CR, decomposed accents) is sent plain so the stored row, the peer's copy and our own channel echo stay identical -- exact-text echo dedup depends on it. Bot `reply_split` sizes MCOtxt parts on a worker thread (async handlers share the event loop).
- **Wire:** `mct:` + basE91(`0x31` + container); the container (flags, optional timestamp / sender name / reply anchor, text string) holds a length-prefixed frame of the bitstream. Channel and DM sends set flag `0x04` (timestamp inherited from the packet) and carry no name, exactly as MCO Advanced sends chat, so the encoding is deterministic without a timestamp.
- **Selection:** stored in the same `mcmp_version` column as MCMP, value `4` (`TRANSPORT_MCOTXT`); the schemes are mutually exclusive, as in MCO Advanced's one picker. `encode_outbound(version=4)` applies MCO Advanced's default "send plain when it is smaller" gate (plain wins a tie). Decode is automatic in `try_decode_incoming` regardless of the conversation's setting, and over GRP_DATA (`0x0120` subtype 3 revision 1, where the container carries the sender name and its own timestamp) in `channel_data_text.py`.
- **Language pair:** a stream declares languages A and B and may switch to any of the seven mid-message. The reference encoder searches all 49 pairs, which is ~0.5 s per message in Python; MCO Advanced itself never does that and declares its UI language + EN. RemoteTerm has no UI language, so `_default_pair` picks A as the table that knows most of the text's letters and B as EN (RU when A is EN). `encode_stream(search_all_pairs=True)` keeps the reference search for conformance tests. The compose-counter estimate runs MCOtxt on a worker thread so a maximal draft cannot stall the event loop.
- **Conformance:** `tests/fixtures/mcotxt_reference_vectors.json` was produced by the Dart reference itself (default-pair and full-search streams, `mct:` transport, a room container with sender + reply); `tests/test_mcotxt.py` requires byte-identical output and decodes every vector. Unlike MCMP the decoder is strict: a malformed stream, unknown generation or unsupported container revision is rejected, and the body is stored as received.
- **Not implemented:** sending reply anchors (none of RemoteTerm's senders produce one) and the "update the app" placeholder for a newer revision — such a body is kept as its raw `mct:` text instead.

### Emoji reactions (MCO Advanced compatible)

- `app/reactions.py` owns the whole feature: the wire format, the hash, the emoji table, and target matching. A reaction rides the mesh as an ordinary text message `r:HHHH:II` — `HHHH` is a 4-hex hash of the target message, `II` a 2-hex index into a fixed 184-emoji table (order is the wire contract; `frontend/src/utils/meshcoreOpenPayloads.ts` mirrors it). All of it is ported from meshcore-open branch `rename-mco-advanced` (`lib/helpers/reaction_helper.dart`, `lib/widgets/emoji_picker.dart`, connector matching rules).
- **The hash is Dart-specific:** low 16 bits of Dart VM `String.hashCode` over `"{senderTimestampSecs}{senderName}{first5}"` (channels/rooms) or without the sender (1:1 DMs), where `first5` is the first 5 **UTF-16 code units** of the body. The Python port is validated against `tests/fixtures/reaction_hash_vectors.json`, generated from a C transcription of the Dart SDK reference (`runtime/vm/hash.h`, finalized to 30 bits, 0→1). Do not "fix" the odd bits (UTF-16 slicing that can split a surrogate pair, the 30-bit mask) — they are the interop contract.
- **Hash inputs come from MCO Advanced's view of the message**, not ours: channel bodies are re-split with its `_splitSenderText` port (`split_channel_sender_text`; sender falls back to `"Unknown"`, and a bare `r:...` on a channel splits as sender `"r"` — a nameless node cannot emit channel reactions, same blind spot upstream) and reply mentions/exact-quote lines are stripped first (`clean_channel_body_for_hash`). Room posts hash with the author's contact name (ours: `sender_name`; outgoing: the radio name); 1:1 DMs hash with no sender.
- **Ingest:** every message-creation seam (`create_message_from_decrypted`, `create_fallback_channel_message`, `_store_direct_message`, and the outgoing creators) detects reaction payloads. The row is stored like any message so echo/repeat dedup keeps working, but flagged `is_reaction` (migration 082) and hidden from every conversation surface — list/around/search, unread counts, last-message times, `message` broadcasts (so fanout/bots/push never see it). Its effect lands on the target row's `reactions` JSON (`{emoji: count}`), applied newest-first over the last 500 messages with MCO Advanced's direction rules (1:1: incoming reactions match only our outgoing messages and vice versa), then broadcast as `message_reaction`. New identical rows count again (two reactors = 2); duplicate inserts (flood echoes, retries) reconcile as echoes and never re-apply.
- **An unmatched reaction stays visible.** When the scan finds no target the row is unhidden (`unhide_unmatched_reaction`) and broadcast as an ordinary message, so the chat renders it generically ("👍 reacted") instead of showing nothing at all. MCO Advanced drops such a reaction because it only has an in-memory window to match against; we have the row, and losing the fact that a peer reacted is worse than an unattributed bubble. That broadcast is deliberately **non-realtime**, so fanout, bots and push never see a raw `r:HHHH:II` payload. Rows the migration backfilled stay hidden -- they were never applied and re-showing months of history would be its own regression.
- **Diagnosing a miss.** The hash is one-way, so "matched nothing" alone says nothing about *why* two clients disagree. `_log_unmatched_reaction` logs the reaction hash at WARNING and, at INFO, what we hashed for the newest few eligible messages (id, timestamp, sender, first 5 code units). A right body under a different timestamp is a clock/echo problem; a matching timestamp under a different body is a text-normalisation one; zero eligible candidates means the direction rule or the conversation key excluded the target before hashing.
- **Sending:** `POST /api/messages/{id}/react` validates the emoji against the table, computes the hash from the stored target, and pushes `r:HHHH:II` through the normal channel/DM send orchestration (slots, scope overrides, retries). Reactions are never MCMP-wrapped (`is_framed_payload` counts them as protocol, matching MCO Advanced sending them plain). The reaction is applied locally only after the radio accepts the send; the scan-first/fallback-target logic in `apply_reaction` keeps hash collisions landing on the same (newest) message every client picks.
- In 1:1 DMs you cannot react to your own messages — the peer matches incoming reactions against **their outgoing** rows only, so such a reaction could never land. The endpoint enforces this (400).

### Message send progress

- `messages` carries `send_attempts` / `send_max_attempts` / `send_state` (migration 074) so the chat can show "attempt 2 of 3" and distinguish a send still being retried from one that gave up or was cancelled. **Delivery is not a state** — it stays derived from `acked > 0`, so a late ACK on a `failed` message still displays as delivered, and there is one source of truth for delivery.
- `send_max_attempts` is written per message from the cap in force at send time (`resolve_max_send_attempts`), not read from settings at render time, so the displayed "N of M" stays truthful after the user moves the dial. A manual retry starts a **fresh run** (attempts reset to 1 under the current cap) rather than accumulating, which would eventually display "attempt 7 of 3".
- The cap is `app_settings.max_message_retries`, bounded 1–10 by `app/send_attempts.py` and clamped on both read and write. It applies to **direct messages only** — channel messages have no ACK to wait for and keep their one-shot echo watchdog (`auto_resend_channel`). Every transmission counts, including that watchdog resend and a byte-perfect channel resend, or the meta line would claim one send for a message that went out twice.
- `app/services/send_tracker.py` maps message id → the background task still working on it, which is what makes cancelling possible. Cancelling is best-effort by nature: only attempts *not yet made* can be stopped. The **canceller** records and broadcasts the `canceled` state, not the unwinding task — an `await` inside a `CancelledError` handler can be interrupted again before it completes.
- Progress is broadcast as `message_status` (separate from `message_acked`: progress and delivery are different facts). Deleting broadcasts `message_deleted`; it cancels first, since "delete" has to mean we stop transmitting it. Delete is local only — the mesh has no unsend.

### Raw media transport (shared by images and voice)

- `app/services/raw_media.py` owns the `CMD_SEND_RAW_DATA` send that both the `IE4:` image and `VE3:` voice formats use to move fragments. It used to live in `app/services/voice.py` because voice landed first, which meant image fixes appeared as changes to the voice module and a failure while opening a picture reported itself as `raw voice send failed`. **Nothing in that module may say "voice" or "image"** — its errors surface verbatim in the UI, so shared wording is "raw media".
- Route bounds come from the packet header and nothing tighter: the 6-bit path-length field (63) and `MAX_PATH_SIZE` (64 bytes), whichever binds first at the route's path hash width — 63 hops for 1-byte hashes, 32 for 2-byte, 21 for 3-byte, matching the reference client's `_isPathLenValidForMode`. An earlier hardcoded 3-hop cap was not a protocol limit and made media unfetchable from anything further away. Path hash mode 3 stays refused, consistent with `app/path_utils.py`, which documents it as reserved.
- Firmware without `CMD_SEND_RAW_DATA` raises `RawDataUnsupportedError` (→ HTTP 501) only when the text transport below is unavailable. **MCO Advanced never sends raw data at all**, so this transport has no reference implementation to interoperate with.
- **What actually uses the command.** Sending a picture does not: `POST /images/send` stores the fragments locally and puts only the `IE4:` envelope on the air as an ordinary message. Opening your *own* picture does not either — `fetch_image` skips the radio when the fragments are already local. Nor does AEIC, which is text end to end. The command is used in exactly one case: **opening a received `IE4:`/`VE3:` message**, for the fetch request out and the fragments back. Worth knowing before debugging "images sometimes work".

### Text transport for raw media (`rmt1:`)

- `app/services/raw_media_text.py` carries the *same payload bytes* the raw transport would have, basE91-encoded in ordinary direct messages, and hands them to the same `dispatch_raw_media_payload`. Nothing above or below knows which transport ran. Same trick as `app/imaging/aeic/text_transport.py`, same reason: a text message is the one transport every route already handles.
- Wire format is a fixed-width header, `rmt1:<sid:2><idx:1><tot:1>` then payload — no delimiter parsing, because the basE91 alphabet contains `:`. 9 characters of header, 147 of payload per message, 36 chunks max (~4.3 KB, far above the largest real payload).
- **It costs ~2.5x the airtime.** A 158-byte image fragment becomes 195 basE91 characters, which does not fit one 156-byte message — so every fragment is *two* messages, and a 20-fragment picture is 40 messages and minutes of airtime. `test_a_full_image_fragment_costs_two_messages` pins that arithmetic. It is the default anyway: a node that *can* send raw data loses only airtime by tunnelling, a node that cannot gets a picture it could not otherwise open, and there is no way to tell which kind a peer is before asking.
- **DMs only, never stored.** The raw transport is contact-directed even for a picture announced on a channel (both fetch handlers resolve a contact), so the tunnel matches it — which also keeps a 40-message transfer off a shared channel. Chunks are sent below the message layer (no row, no bubble, no ACK tracking) and dropped in `_store_direct_message` before storage, dedup and broadcast. Our own echoed chunks are dropped *without* being processed, or we would answer our own fetch request.
- **Two rules pick the transport, and only two** (`_resolve_transport`). What we *initiate* follows the switch, with no raw attempt first — on the firmware this exists for, a first attempt is both doomed and the only way to find out. What we *reply* mirrors the transport its request arrived on, threaded down as `MediaTransport` from `dispatch_raw_media_payload`. Mirroring is not a preference: a raw request answered over text is unreadable to the SAR client that sent it, and a text request answered raw leaves our radio and arrives nowhere. It is also what keeps MCO Advanced working with the switch on.
- The arriving packet states its own transport, so nothing is remembered. An earlier version kept a TTL map of "peers seen speaking the tunnel" (`note_text_tunnel_peer`) to decide the same thing — a second source of truth for a fact the request already carries, and one that guessed where mirroring knows.
- `radio_manager.raw_data_unsupported` (per connection, cleared in `_reset_connected_runtime_state`) stops each of 40 fragments spending a doomed round trip rediscovering the firmware limit. Now only reachable while mirroring raw requests, since a request we start never tries raw with the switch on.
- Voice fragment ACKs are **skipped** when the fragment arrived over text: nothing consumes a received ACK here, and a text peer is necessarily RemoteTerm, so it would be one extra message per fragment for no reader.
- The switch is `contacts.raw_media_text_transport` (migration 077 added it as `..._fallback`, 078 renamed it when it stopped being one; default on), surfaced in the conversation features modal. **Contacts only, no channels column** — a channel one would never be read, and dead UI is worse than an absent toggle.
- **Recovery lives one layer up, and only there.** The tunnel carries and reassembles bytes; it has no parity, checksum or chunk retransmission. A lost chunk loses its payload, which is one *fragment* — exactly what `missing_indices` already re-requests, over the tunnel, at the granularity that matters. A chunk-level NACK would be a second retry loop under a working one. The price is that a lost chunk wastes its sibling: two messages re-sent to replace either one. The gap it leaves is a lost fetch *request*, which no fragment count can detect — the person taps again.
- Both session payloads report `transport`, so the client can pace its polling. It is what *we* would use to ask (and replies mirror us), so it is right for every fetch this app starts and says nothing about an inbound request.
- A peer without this feature sees the raw `rmt1:` lines as chat. Ugly, harmless, and the honest signal that it cannot join in. It does not lock such a peer out of *its own* fetches, which arrive raw and are answered raw.

### Media session retention (images, voice)

- `image_sessions` and `voice_sessions` hold the fragments behind an `IE4:`/`VE3:` envelope. A session is kept for as long as **any** message still references it (migration 075, `media_session_messages`); only sessions nothing references fall back to the old 24 h TTL plus newest-N sweep. Before that, media older than the TTL vanished while its message stayed in the conversation — a 404 on `/content` for your own messages, and a fetch request silently ignored for everyone else's.
- References live in their own table because the relationship is genuinely many-to-one: re-sending or pasting an envelope, and sending media to yourself, all produce several messages for one session. The single `message_id` on the session row cannot express that, so pinning on it would drop media the moment its *first* message was deleted while later copies still showed it.
- `ON DELETE CASCADE` from `messages` is the whole mechanism: deleting a message removes its reference, and a session nobody references becomes sweepable again with no bookkeeping at the call sites. `record_session_message` is therefore called on **every** `create_session` / `upsert_session` that has a message id, including the existing-row branch.
- The newest-N cap counts only unreferenced sessions. Capping referenced ones would put a hard ceiling on how far back a conversation can be read, which is what this removes. Growth is bounded by media messages instead: ≤38 KB per image, ≤1.6 KB per 10 s recording. **AEIC sessions are not covered** — they keep their own `MAX_CACHED_SESSIONS`, and a decoded AEIC PNG is ~600 KB, so pinning those needs its own decision about disk.
- A session id may be referenced by several messages, so `create_session` guards **envelope metadata** (format, dimensions, size, fragment count; mode, duration, packet count for voice) and not the message id. Disagreeing metadata is the only real collision — two different pictures on one id, which would corrupt both.

### Region scope decoding (transport codes)

- `ROUTE_TYPE_TRANSPORT_FLOOD`/`ROUTE_TYPE_TRANSPORT_DIRECT` packets carry a 4-byte transport-code block; `parse_packet_envelope` exposes it as `transport_codes = (code_1, code_2)` (little-endian uint16s; `code_2` is reserved/0).
- `code_1` is a keyed MAC over the payload, not a stable per-region id: `code = HMAC-SHA256(SHA256("#" + region_name)[:16], payload_type || payload)[:2]` (firmware `TransportKeyStore.cpp`; reserved values `0x0000`/`0xFFFF` are nudged to `0x0001`/`0xFFFE`). There is **no** reverse lookup table — to name a packet's region you recompute the code per candidate region and check for a match (`app/region_resolver.py`).
- Candidate region names come from `app_settings.known_regions` (user-editable, seeded by migration 063 from `flood_scope` + channel `flood_scope_override`).
- Channel messages persist `messages.transport_code` (uint16, NULL = unscoped plain flood) and `messages.region` (resolved name, NULL = scoped but no list match) at ingest, so the chat region badge survives raw-packet purge. The packet inspector (`GET /packets/{id}` and the `raw_packet` WS broadcast) resolves region on the fly against the current list since it still holds the raw payload.

### Live feed comparison (`app/services/live_feed.py`, `app/repository/live_feed.py`)

live.meshcore.ca now runs [MeshCore Beacon](https://github.com/MeshCore-Beacon/beacon-server) (API under `/api/v1`); other instances may still run [CoreScope](https://github.com/Kpa-clawbot/CoreScope). `LiveFeedClient.flavor()` probes `GET {url}/api/v1/channels?limit=1` once per instance (cached 1 h): a `{"items": [...]}` page means Beacon, anything else (404) means CoreScope. A pasted API URL (`…/api/v1`, `…/api`) is trimmed to the instance root by `instance_base_url`.

**Beacon** (`LiveFeedState.source = "beacon"`, `_sync_beacon`):

- `GET /api/v1/channels?hash=XX` (paged with the opaque `nextPageCursor` → `pageCursor`; default page 50, max 200) lists the channels behind each compared channel's hash byte. A `keyKnown` channel is matched (`_beacon_channel_matches`) by `keyFingerprint` (first 8 bytes of SHA256(key), hashtag channels only, from `GET /api/v1/channels/{id}`), by hashtag name, or — Public and other keyed non-hashtag channels — by name.
- Matched channels are read from `GET /api/v1/channels/{id}/messages?since=<ms>&iatas=&cursor=<id>` (newest first, `nextCursor` paging): `senderName`, `content`, `sentAt` (ms), `observationCount`, `packetHash`, `scope`. **`since` filters on the sender's timestamp**, so incremental syncs reach `BEACON_SENT_AT_SLACK_SECONDS` (1 h) further back; there is no reception time, so `first_seen`/`last_seen` are the sender time clamped to now.
- Channels with no keyed Beacon twin (private ones) walk `GET /api/v1/packets?payloadType=5&since=&until=&iatas=&cursor=` — summaries **without ciphertext** — and fetch `GET /api/v1/packets/{hash}` for `rawPayload` (header/path stripped) to decrypt locally. At most `MAX_DETAIL_FETCHES_PER_SYNC` (300) details per sync, `DETAIL_CONCURRENCY` at once; every inspected hash is remembered in `_inspected` (bounded, cleared on a scope change) so later syncs refresh counts from the summary alone. Running out of budget sets `private_backlog`, so the next sync walks the whole week again and keeps draining.
- Regions: `GET /api/v1/iatas` (`iata`, `displayName`); the configured codes go out as `iatas=`.
- Trace: `GET /api/v1/packets/{hash}` observations carry `pathBytes` + `pathLength.hashSize` and a per-hop `resolvedPath` (`confidence`, `nodes` with name/lat/lon), so no hop lookup is made. Observers are UUIDs without coordinates, and no `live_url` is built (Beacon's web routes are not part of its API).

**CoreScope** (unchanged). Three endpoints are used:

- `GET {url}/api/packets?type=5&since=&limit=&offset=&order=desc&region=` — every GRP_TXT transmission the observers heard (`raw_hex`, `hash`, `first_seen`, `timestamp`, `observation_count`, `observer_name`, `snr`, `path_json`, `decoded_json`). **Primary path**: the payload (from `raw_hex`, or rebuilt from `decoded_json`'s `channelHash`/`mac`/`encryptedData`) is decrypted locally with `decrypt_group_text` and the keys this node holds, so any channel the node knows compares — Public, hashtag and private alike. Packets for channels without a local key are skipped. One walk per configured region code; the feed is bounded by `since = now - LOOKBACK_SECONDS`.
- `GET {url}/api/channels/{name}/messages?limit=&offset=&region=` — the instance's own decryption of one channel (`sender`, `text`, `sender_timestamp`, `timestamp`, `packetHash`, `repeats`, `observers`, `hops`, `snr`). **Fallback** when the packet feed is missing (404/403) or serves packets stripped of ciphertext; only channels the instance can name (Public, `#hashtag`) are walked. `LiveFeedState.source` reports which path ran.
- `GET {url}/api/config/regions` — the observer regions (IATA airport codes) the instance aggregates.

- **Settings** live in `app_settings`: `live_feed_enabled` (default off), `live_feed_url`, `live_feed_region` (comma-separated IATA codes, `''` = all — passed through as CoreScope's `region=` query param and **unrelated to MeshCore flood-scope regions**), `live_feed_channels` (JSON list, default `["*"]` = every channel this node knows; entries may also be 32-hex channel keys, `Public`, `#hashtag` names or local channel names — see `resolve_compared_channels`), `live_feed_poll_interval`. The PATCH handler normalizes them and wakes the loop via `notify_settings_changed()`.
- **Mirror table** `live_feed_messages` (migration 088): one row per remote packet hash, with `text` re-keyed to the local form (`"Sender: body"`, MCMP-decoded) and `channel_key` set from the key that decrypted it. Entries that match no key are reported as `unresolved_channels`.
- **Scope**: both sides of the merge are restricted to the compared channels (a deselected channel's rows stay mirrored but never show as live-only). Rows do not record the region they were fetched under, so a change of instance URL or region clears the mirror and walks again; a change of channel selection only forces a full walk. `LiveFeedState.recent_log` keeps the last 40 timestamped sync events (start, slice failures, fallbacks, summary, errors) and is exposed as `recent_log` on the status for the settings page's activity view.
- **Matching** is the channel-echo dedup identity — `(conversation_key, text, COALESCE(sender_timestamp, 0))` — via a LEFT JOIN in `LiveFeedRepository._merged_cte`. Channel encryption is deterministic, so identical plaintext + sender clock is the same packet on the air. Verdicts: `both`, `node` (node only), `live` (live only). The join is evaluated at read time, so a late historical decrypt flips a row from live-only to both without a re-sync.
- **Sync loop** starts in `main.py` lifespan and idles while disabled (default poll: 15 min). The first sync, and any sync after the URL, region or channel selection changed (`_sync_scope`), walks the packet feed back to `LOOKBACK_SECONDS` (7 days); every later sync asks only for packets observed since the previous sync started minus `CURSOR_OVERLAP_SECONDS` (10 min). The cursor is in memory, so a restart costs one full walk. `LiveFeedRepository.upsert_many` pre-reads the batch and rewrites only rows whose last-seen time or repeat count moved (or that gained a channel key), so a quiet poll is one indexed SELECT per batch and no writes; `LiveFeedState.last_fetched` / `last_changed` / `last_sync_full` report this. Rows older than `RETENTION_SECONDS` (90 days) are pruned after each sync. Requests carry a `Mozilla/5.0 (compatible; RemoteTerm-LiveCompare/<version>; +repo)` User-Agent and are retried up to 3 times on transport errors and 502/503/504 with a fresh connection pool. The packet feed is walked in `PACKET_SLICE_SECONDS` (6 h) `since`/`until` slices, newest first; a slice that still fails is skipped and reported in `LiveFeedState.last_warning` (every slice failing triggers the channel-messages fallback with a warning). Hard failures are recorded in `last_error` and back off to at least 2 minutes. `_transport` is the httpx test seam.
- **Read side**: `GET /live-feed/stats?window=` (also embedded as `live_compare` in `GET /statistics`, `null` until enabled or something is mirrored), `GET /live-feed/messages?window=&channel_key=&source=&q=&limit=&offset=` (merged list ordered by `seen_at`, the earliest time either side saw the message; `counts` ignore `source` so filter chips can show numbers), `GET /live-feed/status`, `POST /live-feed/sync`, `GET /live-feed/regions` (502 when the instance is unreachable).
- **Trace** (`app/services/live_feed_trace.py`, `GET /live-feed/trace`): the diagnosis behind a row. Fetches the packet's detail from the instance (`/api/packets/{hash}`: one observation per observer with its `path_json` relay hashes and, when the instance managed it, a `resolved_path` of full keys), the observer list for coordinates (cached 10 min) and `/api/resolve-hops` for hops this radio cannot name (at most `MAX_REMOTE_RESOLUTIONS` distinct paths, the rest share one lookup). Node-side routes come from `messages.paths`. `resolve_hop` precedence: the instance's per-packet `resolved_path` → a unique match among this node's repeater/room contacts (`ContactRepository.get_relays`) → the instance's best guess (flagged `ambiguous` with `candidates`) → unknown. A failed packet fetch is `live_error` (the node side still renders); failed observer/hop lookups only set `live_warning`. Each observer route carries its own `live_url` (`#/packets/<hash>?obs=<observation id>`, which CoreScope opens on that observation); node routes carry `null`. Synthetic (`syn:`) hashes and node-only rows never contact the instance.

### Statistics time windows

`GET /statistics?window=` drives every time-bounded metric from one key (`app/stats_windows.py`): `1h`, `1d` (default), `1w`, `1M`, `3M`, `1y`, `all`. `all` means no lower bound — `window_cutoff` returns `None` and each query drops its `WHERE ... >= ?` clause rather than substituting a very old timestamp, so it reaches whatever the database still holds. An unknown key is a 422 from the router; `window_seconds()` falls back to the default for internal callers so a typo cannot take down the snapshot.

Untouched by the window: entity counts, message totals, the packet decrypted/undecrypted split, and `multibyte_rollout` — all all-time by nature. The activity table keeps its fixed 1h/24h/7d columns and adds a `window` count alongside them.

- **Chart bucketing.** `bucket_seconds_for_span` picks a round bucket width (1 min … 30 days) targeting ~200 points, so a year returns a readable series instead of 8,760 hourly rows. Width is derived from the *nominal* window, not from how much data landed in it, so the x-axis granularity depends only on what the user picked; `all` has no nominal span and uses the real one. Both `packets_over_time` and the noise-floor series bucket in SQL.
- **Scan caps.** `_packet_shape` and `_region_scope_senders` parse every row in Python, which a wide window makes unbounded. Both fetch at most `MAX_SCAN_ROWS` (250k) most-recent rows and set `truncated` when they hit it. **Never drop the flag** — a partial total presented as a whole one is worse than no number, and the UI leans on it to say the figures are a sample.
- **Noise floor.** Samples live in `noise_floor_samples` (migration 073), written once a minute by the radio-stats loop and pruned to a year. `timestamp` is the INTEGER PRIMARY KEY, so a re-sample in the same second updates in place and window scans stay index-ordered. Buckets carry `min_dbm`/`max_dbm` next to the mean because averaging a wide window flattens a noisy hour and a quiet one into the same line.

### Clock drift measurement

Advert timestamps are recorded in `contact_clock_drift` (migration 076) by `ContactClockDriftRepository.record`, called from `_process_advertisement` **after** the contact upsert — the table has a foreign key onto `contacts` and enforcement is on for application queries. The math, thresholds, and sign convention all live in `app/clock_drift.py`; do not duplicate a threshold anywhere else.

- **Hourly buckets, keyed `(public_key, bucket_start)`**, and a bucket keeps its **largest** drift. Propagation delay only ever pushes a reading negative, so the maximum within an hour is the arrival that suffered least of it. `sample_count` still counts every arrival, so one flood heard over six paths is six samples in one row rather than six rows. A `WITHOUT ROWID` table on that composite key means per-contact window scans are covered by the primary key alone.
- **Nothing is ever deleted.** `ContactClockDriftRepository.compact` folds buckets older than `DRIFT_FULL_RESOLUTION_SECONDS` (90 days) down to one row per day, keeping the day's largest drift and the sum of every arrival counted across the hours it replaced. Hourly resolution is what shows a clock *jumping*, which only matters while it is recent; a years-old trend reads the same from daily points at a twenty-fourth of the rows (~60 kB per node per year instead of 1.4 MB). That is what makes "keep everything" affordable, so **do not reintroduce a retention cut** — the long view is the most valuable thing this table holds.
  - No schema marker separates daily rows from hourly ones, and none is needed: a day-aligned `bucket_start` *is* the marker, and every read path already re-buckets with integer division. A group that is already a single day-aligned row is skipped, so the steady-state call costs one query and the job is safe on a timer forever. A lone reading off midnight is still moved onto its day, or one straggler per day would never fold.
  - Runs on the 6-hourly tick in `app/services/radio_stats.py` — the only periodic maintenance loop the backend has. It runs only while the radio is connected, which is also the only time adverts arrive to grow the table.
- **Backfill.** Migration 076 replays stored advert packets so the feature starts with whatever history the database already holds — no lower time bound, since history is kept forever. Adverts are prefiltered in SQL by header byte (`header & 0x3C == 0x10`, enumerated), the public key is checked against known contacts *before* the Ed25519 verify (the expensive step, and the key filter already removes the corrupt captures that would fail it), and buckets are folded in memory before a single `executemany`. Capped at 500k packets, newest first, so hitting the cap costs the oldest history rather than the recent detail. The migration then applies the same daily fold inline, rather than leaving years of hourly rows in place until the first maintenance tick.
- **`ContactClockDriftRepository.get_for_contact`** returns a 30-day summary plus a chart-sized series re-bucketed in SQL, taking `MAX(drift)` per bucket with `path_len` as a bare column beside it (SQLite guarantees a bare column comes from the row that produced the `MAX`).
- **`StatisticsRepository._repeater_clock_drift`** builds the repeater aggregate: one row per repeater (its newest reading), a per-repeater series for the trend fit, and a mesh-wide series.

Two poisons are handled explicitly, and **both must stay handled** — each one was observed wrecking a surface before it was fixed:

- **Clocks that were never set** report time from boot, so they read as decades behind. They are excluded from the mean, from every ranking, and from the mesh-wide series (which shares one axis, and where one of them flattens every real repeater into the baseline). They are still counted in the severity bands and the histogram — a magnitude bin absorbs them harmlessly — and listed separately as `unset_clocks`.
- **Our own clock.** Every figure is relative to this server. `median_drift_seconds` is reported *signed* precisely so a mesh-wide offset is distinguishable from a mesh-wide problem: independent nodes do not drift together, so a large signed median indicts this server.

`fastest_rates` is filtered to `|rate| >= NOTABLE_RATE_SECONDS_PER_DAY`. A steady offset is a one-resync fix and already appears in the magnitude ranking; padding the trend list with steady clocks buries the ones that need the node looked at.

### Node stats page

`GET /contacts/{public_key}/stats?window=` is the whole page in one request. The response (`NodeStatsResponse`) is deliberately **a bag of independent optional sections**, not a fixed shape: a section with nothing to say is `None` and the page omits it, so adding a stat means adding a field and never touching the sections already there. Every section honours the same `window`, so one selector drives the page and nothing on it can disagree with anything else. It defaults to `1M` (`NODE_STATS_DEFAULT_WINDOW`) rather than the mesh snapshot's `1d` — these sections describe one node over time, and a day of drift says almost nothing.

`ContactClockDriftRepository.get_detail` builds the drift section, fetching the window's stored readings **once** and deriving four shapes from them in Python rather than making four passes over the table. Beyond the pane's summary it adds:

- **A series with the spread inside each bucket** (`ClockDriftBand`), so a jittery clock is distinguishable from a steadily drifting one at a glance.
- **Step changes** (`ClockDriftStep`) — the moments a clock was *set* rather than drifted. Each carries `gap_seconds`, because the same jump across an hour and across three weeks are not the same finding and only the reader can judge which they have.
- **A hop breakdown** (`ClockDriftHopBucket`), which makes the propagation bias visible instead of asserted: a mean that falls away as hops rise *is* airtime, and it confirms the zero-hop readings are the trustworthy ones.
- **This node's own distribution**, reusing the statistics histogram bins.

**Step detection and the trend are resolved together** (`clock_drift.drift_trend`), and this is the subtle part. A least-squares fit across a clock that keeps being reset describes nothing — the sawtooth averages out, and a node losing ten minutes an hour between weekly resets reports as nearly steady. That was not a rounding error; it made the pane say "holding steady" over a visible sawtooth. So steps are found first and the trend is fitted only over the readings **after the last one**, with `rate_since_last_step` telling the UI to say so. Do not replace this with a plain `drift_rate_per_day` over the whole window.

`find_clock_steps` takes its baseline from the **median consecutive change**, not from the fitted trend. On a reset-happy clock the fitted trend is near zero, so using it marked every ordinary reading as a step — the exact opposite of the intent. A median cannot be inflated by the jumps it is judging.

### Owner info and outreach

`contact_owner` (migration 091, `app/repository/contact_owner.py`) keeps who runs a node. Two kinds of data share the row and never overwrite each other:

- **What the node reported**: `firmware_owner_info` / `firmware_version` from the guest-accessible owner-info binary request. Written by `POST /contacts/{key}/repeater/owner-info` and by the background sweep. Only an answered request (`attempt_status = ok`) replaces the fields, and an empty answer clears them. A miss only moves `attempted_at`, so a node out of range this week keeps what it said last week.
- **What the operator typed**: `notes` and `notified_at` (the "contacted" mark), written only by `PATCH /contacts/{key}/owner`.

The table has **no foreign key** onto `contacts`, on purpose: notes are typed by hand and must survive a contact being deleted and heard again.

`hints` are not stored. `extract_contact_hints` derives them on read from the name, `owner.info` and notes: upper-case ITU-shaped callsigns, emails, URLs, `@handles` and `discord:`-style labelled handles. The patterns are deliberately conservative; a false callsign is worse than a missed one.

**Sweep** (`app/services/owner_info_sweep.py`, setting `owner_info_refresh_days`, default 7, options 0/1/3/7/14/30): every 5 minutes it refreshes the **one** most overdue node, which means login plus request under a non-blocking `radio_operation`. Never-attempted nodes go first. Only nodes heard within the interval qualify. Repeaters get a guest login. Rooms qualify **only with a stored room-poll credential**: a login is what makes a room push posts since the radio's per-contact `sync_since`, which is zero for a room we never joined, so a guest login to every room would dump their history into new conversations. `request_repeater_owner_info(mc, contact)` is the lock-free half of `fetch_repeater_owner_info_binary`; use it when the caller already holds the radio.

**Outreach** (`GET /contacts/owner-outreach`, `ContactOwnerRepository.list_outreach`) flags a node when its newest `OUTREACH_RECENT_READINGS` (3) hourly drift buckets within `OUTREACH_LOOKBACK_SECONDS` (7 d) are all beyond `OUTREACH_THRESHOLD_SECONDS` (`MINOR_SECONDS`, i.e. major or severe) or unset. It needs at least 2 readings, so one odd advert never lists a node. `server_clock_suspect` is set when the signed median of every node's newest reading is itself past the threshold, since independent clocks do not drift together. Sort order: not recently notified first, then real drift before never-set clocks, then worst offset. Nothing is ever sent from here; contacting an owner stays manual.

### Region-scope adoption stats (`region_scope`)

`GET /statistics` reports regional flood-scope uptake as two views with different denominators that intentionally will not agree:

- **Traffic** (`bucket_region_scope` in `path_utils.py`) counts flood-routed (`route_type` 0/1) GroupText packets across all channels, including undecryptable ones. Zero-hop/direct sends are excluded because firmware reaches them through the non-transport `sendZeroHop`/`sendDirect` overloads and they can never carry transport codes.
- **Senders** (`StatisticsRepository._region_scope_senders`) counts distinct senders with at least one scoped message. Attribution requires decryption, so it only covers channels we hold keys for — narrower, but self-validating (a decrypted packet is provably not a corrupt capture) and immune to one chatty node skewing the result. Identity is `sender_key` falling back to `sender_name`; scoping reads `messages.transport_code`, falling back to the linked raw packet for rows stored before region tagging existed.

`false_positive_floor` exists because corrupt RF captures land in `raw_packets` with effectively random headers and a share of them claim `TRANSPORT_FLOOD`. That garbage spreads near-uniformly across payload-type buckets, so it is measured directly from payload types the protocol does not define (`0x0C`/`0x0D`/`0x0E`) and averaged per bucket. **A `scoped_messages` count at or below the floor is not evidence of adoption**; surface the two together and never show the percentage alone. Do not "fix" the floor by removing it — without it the metric reads several times higher than reality.

Both traffic buckets come from one raw-packet scan (`_packet_shape`) shared with `path_hash_width`, so adding region stats costs no extra query or parse pass.

### Raw packet dedup policy

- Raw packet storage deduplicates by payload hash (`RawPacketRepository.create`), excluding routing/path bytes.
- Stored packet `id` is therefore a payload identity, not a per-arrival identity.
- Realtime raw-packet WS broadcasts include `observation_id` (unique per RF arrival) in addition to `id`.
- Frontend packet-feed features should key/dedupe by `observation_id`; use `id` only as the storage reference.
- Message-layer repeat handling (`_handle_duplicate_message` + `MessageRepository.add_path`) is separate from raw-packet storage dedup.

### Contact sync throttle

- `sync_recent_contacts_to_radio()` sets `_last_contact_sync = now` before the sync completes.
- This is intentional: if sync fails, the next attempt is still throttled to prevent a retry-storm against a flaky radio. Contacts will resync on the next scheduled cycle or on reconnect.

### Periodic advertisement

- Controlled by `app_settings.advert_interval` (seconds).
- `0` means disabled.
- Last send time tracked in `app_settings.last_advert_time`.

### Fanout bus

- All external integrations (MQTT, bots, webhooks, Apprise, SQS) are managed through the fanout bus (`app/fanout/`).
- Configs stored in `fanout_configs` table, managed via `GET/POST/PATCH/DELETE /api/fanout`.
- `broadcast_event()` in `websocket.py` dispatches to the fanout manager for `message`, `raw_packet`, and `contact` events.
- `on_message` and `on_raw` are scope-gated. `on_contact`, `on_telemetry`, and `on_health` are dispatched to all modules unconditionally (modules filter internally).
- Repeater telemetry broadcasts are emitted after `RepeaterTelemetryRepository.record()` in both `radio_sync.py` (auto-collect) and `routers/repeaters.py` (manual fetch). Contact LPP telemetry is similarly recorded to `ContactTelemetryRepository` and dispatched to fanout.
- The telemetry collection loop in `radio_sync.py` is unified: it iterates over both `tracked_telemetry_repeaters` and `tracked_telemetry_contacts`, dispatching to `_collect_repeater_telemetry` (type 2) or `_collect_contact_telemetry` (others). The daily check ceiling uses the combined count.
- A tracked repeater may also opt into `app_settings.clock_sync_repeaters`. When set, each telemetry cycle that reaches the repeater also sends the CLI `time <epoch>` command (same as the manual "Sync Clock" action) via `_sync_repeater_clock`, which awaits and parses the CLI reply (`fetch_contact_cli_response`). The firmware only ever moves a repeater clock *forward*: a repeater already ahead of the server answers `(ERR: clock cannot go backwards)`, so the helper then fetches the repeater's `clock` (parsed by `clock_drift.parse_firmware_clock`) and logs the offset at WARNING instead of claiming success — only a reboot resets a volatile clock, and a server whose own clock was wrong when a sync ran will have pushed that wrong time permanently. Everything is best-effort — no reply (radio not logged in as admin), send errors, or exceptions are logged and never fail telemetry collection or recording. This list is a subset of `tracked_telemetry_repeaters`; removing a repeater from telemetry tracking cascade-clears its clock-sync flag too (`routers/settings.py`).
- A clock-synced repeater may further opt into `app_settings.clock_autofix_repeaters` (migration 087). When its sync is refused because it is ahead by at least `AUTOFIX_MIN_AHEAD_SECONDS` (120 s), `_maybe_autofix_clock` runs `fix_forward_clock` at most once per `AUTOFIX_COOLDOWN_SECONDS` (24 h) per repeater: CLI `clkreboot` (the firmware sets its clock to 15 May 2024 and reboots), a `FIX_CLOCK_REBOOT_WAIT_SECONDS` wait, then `_sync_repeater_clock` again. The repeater persists its admin ACL across reboots, so no re-login is normally needed; the manual endpoint can pass the dashboard's last password for one re-login if the repeater does not answer. `fix_forward_clock` refuses to reboot a repeater that does not read ahead (`not_ahead`, plain sync instead). The list is a subset of `clock_sync_repeaters` and is cascade-cleared with it.
- **Every clock push is gated on `app/host_clock.py`.** The firmware ratchet makes a push from a wrong server clock permanent, so `check_host_clock()` (cached 10 min) first asks an external reference -- SNTP against `MESHCORE_HOST_CLOCK_NTP_SERVER`, then the `Date` header of `MESHCORE_HOST_CLOCK_HTTP_REFERENCE` -- and reports `trusted=False` when the host is more than `MESHCORE_HOST_CLOCK_MAX_OFFSET_SECONDS` off. With no reference reachable the clock is *unverified* and pushes proceed, except after the wall clock visibly steps against the monotonic clock (a VM clock jump seen from inside), which holds pushes for `STEP_QUARANTINE_SECONDS`. The telemetry cycle checks once per cycle and skips all syncs/auto-fixes when untrusted; `POST /contacts/{key}/repeater/sync-clock` and `.../fix-clock` return `server_clock_untrusted`; `GET /settings/host-clock` exposes the verdict.
- The 60-second radio stats sampling loop in `radio_stats.py` dispatches an enriched health snapshot (radio identity + full stats) to all fanout modules after each sample.
- Community MQTT publishes raw packets only, but its derived `path` field for direct packets is emitted as comma-separated hop identifiers, not flat path bytes.
- See `app/fanout/AGENTS_fanout.md` for full architecture details and event payload shapes.

### Web Push notifications

Web Push is a standalone subsystem in `app/push/`, separate from the fanout module system. It sends browser push notifications for incoming messages even when the tab is closed.

- **Not a fanout module** — Web Push manages per-browser subscriptions (N browsers, each with its own endpoint and delivery state), unlike fanout which is one-config-to-one-destination.
- **VAPID keys**: auto-generated P-256 key pair on first startup, stored in `app_settings.vapid_private_key` / `vapid_public_key`. Cached in-module by `app/push/vapid.py`.
- **VAPID subject**: the JWT `sub` claim comes from `get_vapid_claims()` in `app/push/vapid.py`, configurable via `MESHCORE_VAPID_SUBJECT` (default `mailto:noreply@meshcore.local`). Apple's APNs rejects `.local` subjects with `403 BadJwtToken`, so iOS/Safari deployments must set a real `mailto:`/`https:` contact.
- **Dispatch**: `broadcast_event()` in `websocket.py` fires `push_manager.dispatch_message(data)` alongside fanout for `message` events. The manager checks the global `app_settings.push_conversations` list, then sends to all currently registered subscriptions via `pywebpush` (run in a thread executor).
- **Stale cleanup**: HTTP 404/410 from the push service triggers immediate subscription deletion.
- **Subscriptions stored** in `push_subscriptions` table with `UNIQUE(endpoint)` for upsert semantics.
- Requires HTTPS (self-signed OK) and outbound internet to reach browser push services.

## API Surface (all under `/api`)

### Health
- `GET /health`

### Debug
- `GET /debug` — support snapshot with recent logs, live radio probe, slot/contact audits, and version/git info

### Radio
- `GET /radio/config` — includes `path_hash_mode`, `path_hash_mode_supported`, advert-location on/off, `multi_acks_enabled`, and companion repeat state (`repeat_enabled`, `repeat_supported`, `allowed_repeat_freqs`)
- `PATCH /radio/config` — may update `path_hash_mode` (`0..2`) when firmware supports it, `multi_acks_enabled`, and `repeat_enabled` (400 when firmware lacks repeat support, 422 when the frequency is not one the radio repeats on)
- `GET /radio/private-key` — export in-memory private key as hex (requires `MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT=true`)
- `PUT /radio/private-key`
- `POST /radio/advertise` — manual advert send; request body may set `mode` to `flood` or `zero_hop` (defaults to `flood`)
- `POST /radio/discover` — short mesh discovery sweep for nearby repeaters/sensors
- `POST /radio/discover-regions` — sweep nearby repeaters via the guest anon regions request; aggregates flood-allowed region names into a deduped union for merging into `known_regions` (direct-routed, so only in-range repeaters answer; optional `public_keys`, else recent repeaters)
- `POST /radio/trace` — send a multi-hop trace loop through known repeaters and back to the local radio
- `POST /radio/disconnect`
- `POST /radio/reboot`
- `POST /radio/reconnect`

### Contacts
- `GET /contacts`
- `GET /contacts/analytics` — unified keyed-or-name analytics payload, including `clock_drift` (30-day advert-timestamp drift summary + series; null when never measured)
- `GET /contacts/repeaters/advert-paths` — recent advert paths for all contacts
- `POST /contacts`
- `POST /contacts/bulk-delete`
- `DELETE /contacts/{public_key}`
- `POST /contacts/{public_key}/mark-read`
- `POST /contacts/{public_key}/command`
- `POST /contacts/{public_key}/routing-override`
- `POST /contacts/{public_key}/trace`
- `POST /contacts/{public_key}/path-discovery` — discover forward/return paths, persist the learned direct route, and sync it back to the radio best-effort
- `POST /contacts/{public_key}/repeater/login` — one attempt on the effective route, then one flood retry on timeout
- `POST /contacts/{public_key}/repeater/status`
- `POST /contacts/{public_key}/repeater/lpp-telemetry`
- `POST /contacts/{public_key}/repeater/neighbors`
- `POST /contacts/{public_key}/repeater/acl`
- `POST /contacts/{public_key}/repeater/node-info` — name, position and clock; also carries name/lat/lon as settings-editor entries (`settings`) so the dashboard need not read them twice
- `POST /contacts/{public_key}/repeater/radio-settings` — kept for API consumers; the dashboard shows and edits these values through the settings endpoints below instead
- `POST /contacts/{public_key}/repeater/regions` — CLI region hierarchy, falling back to the guest anon flood-allowed names (`source`: `cli` or `anon`)
- `POST /contacts/{public_key}/repeater/advert-intervals`
- `POST /contacts/{public_key}/repeater/owner-info` — owner note, firmware and name from the guest-accessible binary request plus the admin-only guest password over CLI; owner note and guest password also come back as settings-editor entries (`settings`)
- `GET /contacts/repeater/settings-schema` — the static catalog of editable repeater settings (`app/services/repeater_settings.py`); no radio access, so the frontend caches it once
- `POST /contacts/{public_key}/repeater/settings` — read current values via `get <key>`, optionally narrowed to one `group` or an explicit `keys` list, minus any `exclude_keys` another pane already read (one CLI round trip per setting; gives up after `SETTINGS_READ_SILENT_LIMIT` unanswered commands in a row; `cli_responsive` is False when nothing answered, which is what a guest session looks like)
- `POST /contacts/{public_key}/repeater/settings/apply` — write values via `set <key> <value>`; the whole batch is validated against the catalog before anything is sent, and each reply is classified `ok`/`unsupported`/`error`/`no_reply`
- `GET /contacts/{public_key}/repeater/telemetry-history` — stored telemetry history for a repeater (read-only, no radio access)
- `POST /contacts/{public_key}/telemetry` — on-demand CayenneLPP telemetry from any contact (persists in `contact_telemetry_history`)
- `GET /contacts/{public_key}/telemetry-history` — stored LPP telemetry history for a contact (read-only)
- `GET /contacts/{public_key}/stats` — the node stats page in one request; `?window=` (default `1M`) drives every section, and sections are independent optional fields. `owner` is always present (the section edits it)
- `GET /contacts/{public_key}/owner` / `PATCH /contacts/{public_key}/owner` — saved owner info; PATCH takes `{notes?, notified?}` (see "Owner info and outreach")
- `POST /contacts/{public_key}/owner/refresh` — fetch owner info now through the sweep's own `refresh_owner_info(..., blocking=True)`: it waits for the radio instead of skipping. 400 for non-server nodes; 409 for a room with no stored room-poll credential. A node that doesn't answer is still a 200, with `attempt_status` `no_reply` or `login_failed`
- `GET /contacts/owner-outreach` — nodes whose clock has stayed clearly wrong, with owner info
- `POST /contacts/{public_key}/room/login` — one attempt on the effective route, then one flood retry on timeout. Body `{password?, use_stored_credential?, resync_history?}`: `password` is three-state (`null`/absent = guest unless `use_stored_credential`, `""` = guest, else the password); `use_stored_credential=true` logs in with the room's server-side stored credential and never returns it. `resync_history=true` removes the room contact from the radio before the login re-adds it, zeroing the firmware's per-contact `sync_since` cursor so the room re-pushes its whole retained post history (see "Room message sync cursor" below).
- `POST /contacts/{public_key}/room/status`
- `POST /contacts/{public_key}/room/lpp-telemetry`
- `POST /contacts/{public_key}/room/acl`
- `GET /contacts/{public_key}/room/poll` — room poll/credential status; booleans only, never the stored credential
- `PUT /contacts/{public_key}/room/poll` — set stored credential (`credential_action` keep/set/clear; `credential=""` stores a guest login) and/or the background poll schedule; enabling polling requires a stored credential
- `DELETE /contacts/{public_key}/room/poll` — remove the stored credential and disable polling

The background room poller (`app/radio_sync.py` `_room_poll_loop`, started post-connect) periodically logs in to each subscribed room with its stored credential so the server enqueues its message delta; the existing drain/dedup pipeline captures it. Reliability rests on the incoming-message dedup (re-pulling an overlapping delta is a no-op), a durable per-room subscription (`room_poll_subscriptions`), the shared radio lock (`radio_operation(blocking=False, suspend_auto_fetch=True)` — busy = skip), and exponential backoff; an explicit `LOGIN_FAILED` disables the subscription. The host has no message cursor to fetch by, so this is "keep the session current + drain," never "fetch since N" — but the *radio* does keep a cursor, below.

#### Room message sync cursor (firmware behavior this app depends on)

Verified against the meshcore firmware (`examples/simple_room_server/MyMesh.cpp`, `examples/companion_radio/MyMesh.cpp`, `src/helpers/BaseChatMesh.cpp`):

- The companion radio keeps a per-contact `sync_since` (room-clock domain) and puts it in every room login packet. The room server sets its per-client cursor from that value **on every login** and pushes only posts with `post_timestamp > sync_since`, oldest first, one at a time, each gated on an RF ACK; the retained history is a 32-post ring (`MAX_UNSYNCED_POSTS`).
- The radio ACKs a pushed post and advances its own `sync_since` **the moment it receives the RF packet** — before the host ever drains the message. `CMD_ADD_UPDATE_CONTACT` cannot write `sync_since`; only a *fresh* contact add zeroes it.
- Permanent-loss windows follow directly: the companion's host-bound offline queue is 16 frames and, when full of non-channel frames, **drops new DM/room frames after they were already ACKed**; a radio power-cycle loses the RAM queue the same way. A room-server clock jump backward strands every client cursor in the future (new posts compare below `sync_since`, so nothing pushes, and re-login doesn't help because our radio supplies the stale cursor). None of these are recoverable by another login alone — the room believes we are synced.
- The room also stops pushing to a client after **3 consecutive ACK timeouts** until that client's next login — e.g. while the room contact is offloaded from our radio (the radio can't decrypt, so it never ACKs). Posts are *not* lost in that case (the cursor didn't advance), but they only arrive after the next login (background poll or manual open), and only if still inside the 32-post ring.

`resync_history` on the login endpoint is the recovery lever: remove + re-add the room contact on the radio (fresh add → `sync_since = 0`), then log in, so the room re-pushes everything it still holds. Ingest dedup makes the replay a no-op for posts already stored. It costs the airtime of up to 32 pushed posts, which is why it is a manual action and the periodic poller never does it.

### Channels
- `GET /channels`
- `GET /channels/{key}/detail`
- `POST /channels`
- `POST /channels/bulk-hashtag`
- `DELETE /channels/{key}`
- `POST /channels/{key}/flood-scope-override`
- `POST /channels/{key}/path-hash-mode-override`
- `POST /channels/{key}/mark-read`

### Messages
- `GET /messages` — list with filters; supports `q` (full-text search), `after`/`after_id` (forward cursor)
- `GET /messages/around/{message_id}` — context messages around a target (for jump-to-message navigation)
- `POST /messages/direct`
- `POST /messages/channel`
- `POST /messages/channel/{message_id}/resend`
- `POST /messages/{message_id}/retry` — retransmit an outgoing message. DMs reuse the original timestamp (byte-identical, so the recipient dedups it as a retry) and restart their retry run under the current cap; channel messages route to the resend machinery, where `?new_timestamp=true` creates a new row
- `POST /messages/{message_id}/cancel` — stop the attempts not yet made; `stopped_pending_sends` says whether anything was still scheduled (either way the message ends up `canceled`)
- `DELETE /messages/{message_id}` — cancel then drop our copy, broadcasting `message_deleted`. Local only
- `POST /messages/mcmp-estimate` — compressed wire size of a draft (`{text, version}` → `{wire_bytes, compressed}`; `version` 2/3 = MCMP, 4 = MCOtxt) for the live compose counter; pure computation, `text` capped at 4096 chars

### Packets
- `GET /packets/undecrypted/count`
- `POST /packets/region-backfill` — re-resolve region scope for stored channel messages that still have a retained raw packet (region is otherwise only tagged at ingest); returns `{scanned, scoped, named}`
- `GET /packets/decrypt/status` — active sweep, last finished sweep, queue depth. **Declared before `GET /{packet_id}`**, which would otherwise claim the path and fail to parse "decrypt" as a row ID
- `GET /packets/{packet_id}` — fetch one stored raw packet by row ID for on-demand inspection
- `POST /packets/decrypt/historical` — one key. `key_type: "channel"` with `channel_key` or `channel_name`; `key_type: "contact"` with `contact_public_key`, where `private_key` is optional and the keystore's exported key is used when it is omitted (the browser never holds it); `key_type: "identity"` with `identity_public_key` finds DMs to that extra identity from any known contact
- `POST /packets/decrypt/historical/all-channels` — every known channel key and every extra identity that is on, in one pass
- `POST /packets/maintenance`

### Read state
- `GET /read-state/unreads` — counts, mention flags, `last_message_times`, `last_read_ats`, and `first_unread_ids`
- `POST /read-state/mark-all-read`

### Settings
- `GET /settings`
- `PATCH /settings`
- `POST /settings/favorites/toggle`
- `POST /settings/blocked-keys/toggle`
- `POST /settings/blocked-names/toggle`
- `POST /settings/tracked-telemetry/toggle`
- `GET /settings/tracked-telemetry/schedule` — current telemetry scheduling derivation, interval options, and next-run-at timestamp
- `POST /settings/clock-sync-repeaters/toggle` — toggle automatic clock sync (CLI `time <epoch>`) for a repeater during its telemetry collection cycle; requires the repeater to already be in `tracked_telemetry_repeaters`, and is cascade-cleared when telemetry tracking is removed
- `POST /settings/clock-autofix-repeaters/toggle` — toggle automatic forward-clock fixing (`clkreboot` then re-sync, see `radio_sync.fix_forward_clock`) for a repeater; requires `clock_sync_repeaters` membership, cascade-cleared with it
- `GET /settings/host-clock` — `HostClockStatus`: whether this server's own clock is trusted to be pushed to repeaters (`app/host_clock.py`); `?force=true` bypasses the 10-minute cache
- `POST /contacts/{key}/repeater/sync-clock` — push the *server's* clock to a repeater and return the firmware's verdict (`set`/`ahead`/`no_reply`/...); `server_clock_untrusted` when the host-clock check fails
- `POST /contacts/{key}/repeater/fix-clock` — `clkreboot` + wait + re-sync for a repeater whose clock is ahead (`not_ahead` refuses to reboot a healthy one); optional `password` for one re-login; holds the radio ~30 s
- `POST /settings/tracked-telemetry-contacts/toggle` — toggle tracked LPP telemetry for any contact (max 8)
- `GET /settings/tracked-telemetry-contacts/schedule` — contact telemetry scheduling (shared ceiling with repeaters)
- `POST /settings/muted-channels/toggle`
- `POST /settings/mcmp/set` — configure MCMP for a conversation (`{type: "contact"|"channel", id, enabled, version?}`; `version` 2 or 3 for MCMP, 4 for MCOtxt, omit to leave unchanged); broadcasts a `contact`/`channel` event

### Fanout
- `GET /fanout` — list all fanout configs
- `POST /fanout` — create new fanout config
- `PATCH /fanout/{id}` — update fanout config (triggers module reload)
- `DELETE /fanout/{id}` — delete fanout config (stops module)
- `POST /fanout/bots/disable-until-restart` — stop bot modules and keep bots disabled until restart

### Statistics
- `GET /statistics?window=1h|1d|1w|1M|3M|1y|all` — aggregated mesh network stats for one time window (entity counts, message/packet splits, activity windows, busiest channels, packet activity series, `region_scope` regional adoption, noise-floor series, `live_compare`). Defaults to `1d`; unknown windows are 422

### Live feed comparison
- `GET /live-feed/status` — config in effect + sync state
- `POST /live-feed/sync` — run one sync now (works while disabled)
- `GET /live-feed/regions` — regions the configured CoreScope instance knows (502 if unreachable)
- `GET /live-feed/stats?window=` — both / node-only / live-only counts, per channel and over time; `null` when nothing is mirrored
- `GET /live-feed/messages?window=&channel_key=&source=both|node|live&q=&limit=&offset=` — merged, de-duplicated message list
- `GET /live-feed/trace?packet_hash=&message_id=` — one row's routes: this node's paths and every observer's, relay hashes resolved (422 without an identifier, 404 for an unknown row)

### Push
- `GET /push/vapid-public-key` — VAPID public key for browser `PushManager.subscribe()`
- `POST /push/subscribe` — register/upsert push subscription (keyed by endpoint URL)
- `GET /push/subscriptions` — list all push subscriptions
- `PATCH /push/subscriptions/{id}` — update label or filter preferences
- `DELETE /push/subscriptions/{id}` — delete subscription
- `POST /push/subscriptions/{id}/test` — send test notification
- `GET /push/conversations` — global list of push-enabled conversation state keys
- `POST /push/conversations/toggle` — add or remove a conversation from the global push list

### Virtual node
- `GET /virtual-node` — listener state, counters, `admin_commands_allowed`, connected apps, remembered apps with `connected` flag
- `DELETE /virtual-node/clients/{client_id}` — forget a remembered app (history cursor)
- `POST /virtual-node/connections/{peer}/disconnect` — close one connected app's socket

The admin switch is `PATCH /settings` `virtual_node_allow_admin_commands` (default off; read per command by the node; read-only mode overrides it).

### Identities
- `GET /identities`, `POST /identities`, `PATCH /identities/{public_key}`, `DELETE /identities/{public_key}`
- `GET /identities/{public_key}/private-key` — env-gated export
- `POST /identities/{public_key}/advertise` — `flood` true/false
- `GET`/`POST /identities/{public_key}/messages`, `POST /identities/{public_key}/mark-read`

### WebSocket
- `WS /ws`

## WebSocket Events

- `health` — radio connection status (broadcast on change, personal on connect)
- `contact` — single contact upsert (from advertisements and radio sync)
- `contact_resolved` — prefix contact reconciled to a full contact row (payload: `{ previous_public_key, contact }`)
- `message` — new message (channel or DM, from packet processor or send endpoints)
- `message_acked` — ACK/echo update for existing message (ack count + paths)
- `raw_packet` — every incoming RF packet (for real-time packet feed UI)
- `contact_deleted` — contact removed from database (payload: `{ public_key }`)
- `channel` — single channel upsert/update (payload: full `Channel`)
- `channel_deleted` — channel removed from database (payload: `{ key }`)
- `error` — toast notification (reconnect failure, missing private key, stuck radio startup, etc.)
- `success` — toast notification (historical decrypt complete, etc.)
- `data_changed` — state changed in a way no specific event describes (payload: `{ source, tool? }`); sent after an AI assistant tool changes something. Clients refetch unreads, contacts, channels, settings, radio config and the open conversation

Backend WS sends go through typed serialization in `events.py`. Initial WS connect sends `health` only. Contacts/channels are loaded by REST.
Client sends `"ping"` text; server replies `{"type":"pong"}`.

## Data Model Notes

Main tables:
- `contacts` (includes `first_seen` for contact age tracking and `direct_path_hash_mode` / `route_override_*` for DM routing)
- `channels`
  Includes optional `flood_scope_override` for channel-specific regional sends and optional `path_hash_mode_override` for per-channel path hop width.
- `messages` (includes `sender_name`, `sender_key` for per-contact channel message attribution)
- `raw_packets`
- `contact_advert_paths` (recent unique advertisement paths per contact, keyed by contact + path bytes + hop count)
- `contact_name_history` (tracks name changes over time)
- `repeater_telemetry_history` (time-series telemetry snapshots for tracked repeaters)
- `contact_telemetry_history` (time-series LPP telemetry snapshots for tracked contacts; same schema as repeater table)
- `fanout_configs` (MQTT, bot, webhook, Apprise, SQS integration configs)
- `virtual_node_clients` (history cursor per app connected to the virtual companion node, keyed by APP_START name + peer address)
- `push_subscriptions` (Web Push browser subscriptions with delivery metadata; UNIQUE on endpoint)
- `app_settings` (includes `vapid_private_key` and `vapid_public_key` for Web Push VAPID signing)

Contact route state is canonicalized on the backend:
- stored route inputs: `direct_path`, `direct_path_len`, `direct_path_hash_mode`, `direct_path_updated_at`, plus optional `route_override_*`
- computed route surface: `effective_route`, `effective_route_source`, `direct_route`, `route_override`
- removed legacy names: `last_path`, `last_path_len`, `out_path_hash_mode`

Frontend and send paths should consume the canonical route surface rather than reconstructing precedence from raw fields.

Repository writes should prefer typed models such as `ContactUpsert` over ad hoc dict payloads when adding or updating schema-coupled data.

`max_radio_contacts` is the configured radio contact capacity baseline. Favorites reload first, the app refills non-favorite working-set contacts to about 80% of that capacity, and periodic offload triggers once occupancy reaches about 95%.

`app_settings` fields in active model:
- `max_radio_contacts`
- `auto_decrypt_dm_on_advert`
- `last_message_times`
- `advert_interval`
- `last_advert_time`
- `flood_scope`
- `known_regions`
- `blocked_keys`, `blocked_names`, `discovery_blocked_types`
- `tracked_telemetry_repeaters`, `tracked_telemetry_contacts`
- `auto_resend_channel`
- `telemetry_interval_hours`

Note: MQTT, community MQTT, and bot configs were migrated to the `fanout_configs` table (migrations 36-38).

## Security Posture (intentional)

- No per-user authn/authz model; optionally, operators may enable app-wide HTTP Basic auth for both HTTP and WS entrypoints.
- No CORS restriction (`*`).
- Bot code executes user-provided Python via `exec()`.

These are product decisions for trusted-network deployments; do not flag as accidental vulnerabilities.

## Testing

Run backend tests:

```bash
PYTHONPATH=. uv run pytest tests/ -v
```

Test suites:

```text
tests/
├── conftest.py                 # Shared fixtures
├── test_ack_tracking_wiring.py # DM ACK tracking extraction and wiring
├── test_api.py                 # REST endpoint integration tests
├── test_block_lists.py         # Blocked keys/names filtering across list/search surfaces
├── test_bot.py                 # Bot execution and sandboxing
├── test_channel_sender_backfill.py # Sender-key backfill uniqueness rules for channel messages
├── test_channels_router.py     # Channels router endpoints
├── test_community_mqtt.py      # Community MQTT publisher (JWT, packet format, hash, broadcast)
├── test_config.py              # Configuration validation
├── test_contact_reconciliation_service.py # Prefix/contact reconciliation service helpers
├── test_contacts_router.py     # Contacts router endpoints
├── test_decoder.py             # Packet parsing/decryption
├── test_disable_bots.py        # MESHCORE_DISABLE_BOTS=true feature
├── test_echo_dedup.py          # Echo/repeat deduplication (incl. concurrent)
├── test_fanout.py              # Fanout bus CRUD, scope matching, manager dispatch
├── test_fanout_hitlist.py      # Fanout-related hitlist regression tests
├── test_fanout_integration.py  # Fanout integration tests
├── test_event_handlers.py      # ACK tracking, event registration, cleanup
├── test_frontend_static.py     # Frontend static file serving
├── test_health_mqtt_status.py  # Health endpoint MQTT status field
├── test_http_quality.py        # Cache-control / gzip / basic-auth HTTP quality checks
├── test_key_normalization.py   # Public key normalization
├── test_keystore.py            # Ephemeral keystore
├── test_main_startup.py        # App startup and lifespan
├── test_map_upload.py          # Map upload fanout module
├── test_compression_metadata.py # Per-message codec/ratio facts, both directions
├── test_message_actions.py     # Per-message retry/cancel/delete + persisted send metadata
├── test_message_pagination.py  # Cursor-based message pagination
├── test_message_prefix_claim.py # Message prefix claim logic
├── test_mqtt.py                # MQTT publisher topic routing and lifecycle
├── test_messages_search.py     # Message search, around, forward pagination
├── test_mqtt_ha.py             # Home Assistant MQTT Discovery fanout module
├── test_packet_pipeline.py     # End-to-end packet processing
├── test_packets_router.py      # Packets router endpoints (decrypt, maintenance)
├── test_path_utils.py          # Path hex rendering helpers
├── test_radio.py               # RadioManager, serial detection
├── test_radio_commands_service.py # Radio config/private-key service workflows
├── test_radio_lifecycle_service.py # Reconnect/setup orchestration helpers
├── test_radio_operation.py     # radio_operation() context manager
├── test_radio_router.py        # Radio router endpoints
├── test_radio_runtime_service.py # radio_runtime seam behavior and helpers
├── test_radio_sync.py          # Polling, sync, advertisement
├── test_real_crypto.py         # Real cryptographic operations
├── test_repeater_routes.py     # Repeater command/telemetry/trace + granular pane endpoints
├── test_repository.py          # Data access layer
├── test_room_routes.py         # Room-server login/status/telemetry/ACL endpoints
├── test_rx_log_data.py         # on_rx_log_data event handler integration
├── test_security.py            # Optional Basic Auth middleware / config behavior
├── test_send_messages.py       # Outgoing messages, bot triggers, concurrent sends
├── test_settings_router.py     # Settings endpoints, advert validation
├── test_push_send.py           # Web Push send/dispatch
├── test_noise_floor_repository.py  # Persisted noise-floor series (record/bucket/prune)
├── test_radio_stats.py         # Radio stats sampling and noise-floor history
├── test_repeater_telemetry.py  # Repeater telemetry history recording
├── test_service_installer.py   # Service installer script behavior
├── test_sqs_fanout.py          # SQS fanout module
├── test_send_attempts.py       # Direct-message attempt cap: clamping and resolution
├── test_send_tracker.py        # In-flight send registry: cancel, supersede, housekeeping
├── test_statistics.py          # Statistics aggregation
├── test_live_feed.py           # Live feed mirror, node-vs-live comparison, and its endpoints
├── test_live_feed_trace.py     # Live Compare trace: observer routes, hop resolution precedence, degraded lookups
├── test_stats_windows.py       # Statistics window keys and chart bucketing
├── test_telemetry_interval.py  # Telemetry interval scheduling math
├── test_version_info.py        # Version/build metadata resolution
├── test_virtual_node.py        # Virtual companion node: frame codecs (round-tripped through meshcore's reader), the TCP proxy server, and GRP_DATA in both directions
├── test_websocket.py           # WS manager broadcast/cleanup
└── test_websocket_route.py     # WS endpoint lifecycle
```

## Errata & Known Non-Issues

### Sender timestamps are 1-second resolution (protocol constraint)

The MeshCore radio protocol encodes `sender_timestamp` as a 4-byte little-endian integer (Unix seconds). This is a firmware-level wire format — the radio, the Python library (`commands/messaging.py`), and the decoder (`decoder.py`) all read/write exactly 4 bytes. Millisecond Unix timestamps would overflow 4 bytes, so higher resolution is not possible without a firmware change.

**Consequence:** Message dedup still operates at 1-second granularity because the radio protocol only provides second-resolution `sender_timestamp`. Do not attempt to fix this by switching to millisecond timestamps — it will break echo dedup (the echo's 4-byte timestamp won't match the stored value) and overflow `to_bytes(4, "little")`. Incoming DMs now share the same second-resolution content identity tradeoff as channel echoes: same-contact same-text same-second observations collapse onto one stored row.

### Outgoing DM echoes remain undecrypted

When our own outgoing DM is heard back via `RX_LOG_DATA` (self-echo, loopback), `_process_direct_message` passes `our_public_key=None` for the outgoing direction, disabling the outbound hash check in the decoder. The decoder's inbound check (`src_hash == their_first_byte`) fails because the source is us, not the contact — so decryption returns `None`. This is by design: outgoing DMs are stored directly by the send endpoint, so no message is lost.

### Infinite setup retry on connection monitor

When `post_connect_setup()` fails (e.g. `export_and_store_private_key` raises `RuntimeError` because the radio didn't respond), `_setup_complete` is never set to `True`. The connection monitor sees `connected and not setup_complete` and retries every 5 seconds — indefinitely. This is intentional: the radio may be rebooting, waking from sleep, or otherwise temporarily unresponsive. We keep retrying so that setup completes automatically once the radio becomes available, without requiring manual intervention.

### DELETE channel returns 200 for non-existent keys

`DELETE /api/channels/{key}` returns `{"status": "ok"}` even if the key didn't exist. This is intentional — the postcondition is "channel doesn't exist," which is satisfied regardless of whether it existed before. No 404 needed.

### Contact lat/lon 0.0 vs NULL

MeshCore uses `0.0` as the sentinel for "no GPS coordinates" (see `models.py` `to_radio_dict`). The upsert SQL uses `COALESCE(excluded.lat, contacts.lat)`, which preserves existing values when the new value is `NULL` — but `0.0` is not `NULL`, so it overwrites previously valid coordinates. This is intentional: we always want the most recent location data. If a device stops broadcasting GPS, the old coordinates are presumably stale/wrong, so overwriting with "not available" (`0.0`) is the correct behavior.

## Editing Checklist

When changing backend behavior:
1. Update/add router and repository tests.
2. Confirm WS event contracts when payload shape changes.
3. Run `PYTHONPATH=. uv run pytest tests/ -v`.
4. If API contract changed, update frontend types and AGENTS docs.
