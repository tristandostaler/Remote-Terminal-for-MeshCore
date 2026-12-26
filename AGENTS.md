# RemoteTerm for MeshCore Advanced

## Important Rules

**Commits, branches and pushing:**

- Commit your work when it is finished.
- **Never push a new branch to GitHub** unless the user says otherwise. Local branches are fine.
- **Push finished work to `main`** unless the user says otherwise: `git push origin HEAD:main`. No need to ask first.
  If the push is rejected, merge `origin/main` and push again; never force-push `main`.

If instructed to "run all tests" or "get ready for a commit" or other summative, work ending directives, run:

```bash
./scripts/quality/all_quality.sh
```

This is the repo's end-to-end quality gate. It runs backend/frontend autofixers first, then type checking, tests, and the standard frontend build. All checks must pass green, and the script may leave formatting/lint edits behind.

**Every change that reaches users MUST bump the `version` in `homeassistant/config.yaml`**, whether it is pushed to `main` or goes through a pull request (documentation-only and test-only pushes to `main` need no bump; every pull request does). Home Assistant only offers an update when that version changes, and builds the app from the GitHub tarball of tag `v<version>` (`homeassistant/Dockerfile`). With the bump:

1. Add a `## <version>` section at the top of `homeassistant/CHANGELOG.md` (`tests/test_ha_app.py` fails without it). Write it for users: what changed and where to find it. Home Assistant shows it in the update dialog and it becomes the GitHub release notes. Keep adding the entry to `CHANGELOG.md` § Unreleased too.
2. Push to `main`. `.github/workflows/tag-version.yml` creates the tag and the GitHub release; do not create them by hand.

Several changes in one session can share one bump. A bump already on `main` is spent: the version must be strictly greater than the one on `main`. This version is separate from the `X.Y.Z` project version in `pyproject.toml`, which `scripts/build/publish.sh` manages. When the root `Dockerfile` changes, change `homeassistant/Dockerfile` too.

Pick the level by semantic versioning (`MAJOR.MINOR.PATCH`) and state the bump and its reasoning in the PR description or your summary so the user can override it:

- **Patch** — bug fixes and small/minor changes (e.g. `1.0.0` → `1.0.1`).
- **Minor** — enhancements or non-trivial new functionality that isn't just a tiny tweak, with no breaking changes (e.g. `1.0.0` → `1.1.0`).
- **Major** — breaking changes (e.g. `1.0.0` → `2.0.0`).

When unsure between two levels, ask first.

## Overview

A web interface for MeshCore mesh radio networks. The backend connects to a MeshCore-compatible radio over Serial, TCP, or BLE and exposes REST/WebSocket APIs. The React frontend provides real-time messaging and radio configuration.

**For detailed component documentation, see these primary AGENTS.md files:**
- `app/AGENTS.md` - Backend (FastAPI, database, radio connection, packet decryption)
- `frontend/AGENTS.md` - Frontend (React, state management, WebSocket, components)

Ancillary AGENTS.md files which should generally not be reviewed unless specific work is being performed on those features include:
- `app/assistant/AGENTS_assistant.md` - AI assistant (Claude, DeepSeek or Google Gemini chat with tool use and operator approval, DeepSeek account sign-in, scheduled tasks; append-only history invariant)
- `app/bots/AGENTS_bots.md` - Bots workspace (DB-stored Python bots, triggers, scheduler, feeds, engine)
- `app/fanout/AGENTS_fanout.md` - Fanout bus architecture (MQTT, bots, webhooks, Apprise, SQS)
- `app/imaging/aeic/AGENTS_aeic.md` - AEIC neural image codec (the AI-reconstruction photo option; read before touching it, it fails silently)
- `app/virtual_node/AGENTS_virtual_node.md` - Virtual companion node (TCP server speaking the MeshCore companion protocol so other apps can use the radio through this server; command policy, caching, frame tap)
- `frontend/src/components/visualizer/AGENTS_packet_visualizer.md` - Packet visualizer (force-directed graph, advert-path identity, layout engine)

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                         Frontend (React)                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────┐ │
│  │ StatusBar│  │ Sidebar  │  │MessageList│  │  MessageInput   │ │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────────┘ │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │      CrackerPanel (global collapsible, WebGPU cracking)    │ │
│  └────────────────────────────────────────────────────────────┘ │
│                           │                                     │
│                    useWebSocket ←──── Real-time updates         │
│                           │                                     │
│                      api.ts ←──── REST API calls                │
└───────────────────────────┼─────────────────────────────────────┘
                            │ HTTP + WebSocket (/api/*)
┌───────────────────────────┼──────────────────────────────────────┐
│                      Backend (FastAPI)                           │
│  ┌──────────┐  ┌──────────┐  ┌──────────────┐  ┌────────────┐    │
│  │ Routers  │→ │ Services │→ │ Repositories │→ │  SQLite DB │    │
│  └──────────┘  └──────────┘  └──────────────┘  └────────────┘    │
│        ↓                         │                ┌───────────┐  │
│  ┌──────────────────────────┐    └──────────────→ │ WebSocket │  │
│  │ Radio runtime seam +     │                     │  Manager  │  │
│  │ RadioManager lifecycle   │                     └───────────┘  │
│  │ / event adapters         │                                    │
│  └──────────────────────────┘                                    │
└───────────────────────────┼──────────────────────────────────────┘
                            │ Serial / TCP / BLE
                     ┌──────┴──────┐
                     │ MeshCore    │
                     │   Radio     │
                     └─────────────┘
```

## Feature Priority

**Primary (must work correctly):**
- Sending and receiving direct messages and channel messages
- Accurate message display: correct ordering, deduplication, pagination/history loading, and real-time updates without data loss or duplicates
- Accurate ACK tracking, repeat/echo counting, and path display
- Historical packet decryption (recovering incoming messages using newly-added keys)
- Outgoing DMs are stored as plaintext by the send endpoint — no decryption needed

**Secondary:**
- Channel key cracker (WebGPU brute-force)
- Repeater management (telemetry, CLI commands, ACL)

**Tertiary (best-effort, quality-of-life):**
- Raw packet feed — a debug/observation tool ("radio aquarium"); interesting to watch or copy packets from, but not critical infrastructure
- Map view — visual display of node locations from advertisements
- Network visualizer — force-directed graph of mesh topology
- Live feed comparison — compares against a public MeshCore Beacon (live.meshcore.ca) or CoreScope instance: its own decryption where it holds the key, otherwise its channel packets decrypted with this node's own keys (any channel, private ones included) and shows what this node heard vs missed; see `app/AGENTS.md` § "Live feed comparison"
- Fanout integrations (MQTT, bots, webhooks, Apprise, SQS) — see `app/fanout/AGENTS_fanout.md`
- AI assistant (Claude, DeepSeek or Google Gemini) — chat that reads and operates the server through tools, with approval for anything that changes state, plus scheduled sends/prompts; see `app/assistant/AGENTS_assistant.md`
- Read state tracking / mark-all-read — convenience feature for unread badges; no need for transactional atomicity or race-condition hardening

## Error Handling Philosophy

**Background tasks** (WebSocket broadcasts, periodic sync, contact auto-loading, etc.) use fire-and-forget `asyncio.create_task`. Exceptions in these tasks are logged to the backend logs, which is sufficient for debugging. There is no need to track task references or add done-callbacks purely for error visibility. If there's a convenient way to bubble an error to the frontend (e.g., via `broadcast_error` for user-actionable problems), do so, but this is minor and best-effort.

Radio startup/setup is one place where that frontend bubbling is intentional: if post-connect setup hangs past its timeout, the backend both logs the failure and pushes a toast instructing the operator to reboot the radio and restart the server.

## Key Design Principles

1. **Store-and-serve**: Backend stores all packets even when no client is connected
2. **Parallel storage**: Messages stored both decrypted (when possible) and as raw packets
3. **Extended capacity**: Server stores contacts/channels beyond radio limits (~350 contacts, ~40 channels)
4. **Real-time updates**: WebSocket pushes events; REST for actions; optional MQTT forwarding
5. **Offline-capable**: Radio operates independently; server syncs when connected
6. **Auto-reconnect**: Background monitor detects disconnection and attempts reconnection

## Code Ethos

- Prefer fewer, stronger modules over many tiny wrapper files.
- Split code only when the new module owns a real invariant, workflow, or contract.
- Avoid "enterprise" indirection layers whose main job is forwarding, renaming, or prop bundling.
- For this repo, "locally dense but semantically obvious" is better than context scattered across many files.
- Use typed contracts at important boundaries such as API payloads, WebSocket events, and repository writes.
- Refactors should be behavior-preserving slices with tests around the moved seam, not aesthetic reshuffles.

## Intentional Security Design Decisions

The following are **deliberate design choices**, not bugs. They are documented in the README with appropriate warnings. Do not "fix" these or flag them as vulnerabilities.

1. **No CORS restrictions**: The backend allows all origins (`allow_origins=["*"]`). This lets users access their radio from any device/origin on their network without configuration hassle.
2. **Minimal optional access control only**: The app has no user accounts, sessions, authorization model, or per-feature permissions. Operators may optionally set `MESHCORE_BASIC_AUTH_USERNAME` and `MESHCORE_BASIC_AUTH_PASSWORD` for app-wide HTTP Basic auth, but this is only a coarse gate and still requires HTTPS plus a trusted network posture.
3. **Arbitrary bot code execution**: The bot system (`app/fanout/bot_exec.py`) executes user-provided Python via `exec()` with full `__builtins__`. This is intentional — bots are a power-user feature for automation. The README explicitly warns that anyone on the network can execute arbitrary code through this. Operators can set `MESHCORE_DISABLE_BOTS=true` to completely disable the bot system at startup — this skips all bot execution, returns 403 on bot settings updates, and shows a disabled message in the frontend.

## Intentional Packet Handling Decision

Raw packet handling uses two identities by design:
- **`id` (DB packet row ID)**: storage identity from payload-hash deduplication (path bytes are excluded), so repeated payloads share one stored raw-packet row.
- **`observation_id` (WebSocket only)**: realtime observation identity, unique per RF arrival, so path-diverse repeats are still visible in-session.

Frontend packet-feed consumers should treat `observation_id` as the dedup/render key, while `id` remains the storage reference.

Channel metadata updates may also fan out as `channel` WebSocket events (full `Channel` payload) so clients can reflect local-only channel state such as regional flood-scope overrides without a full refetch.

## Contact Advert Path Memory

To improve repeater disambiguation in the network visualizer, the backend stores recent unique advertisement paths per contact in a dedicated table (`contact_advert_paths`).

- This is independent of raw-packet payload deduplication.
- Paths are keyed per contact + path + hop count, with `heard_count`, `first_seen`, and `last_seen`.
- Only the N most recent unique paths are retained per contact (currently 10).
- See `frontend/src/components/visualizer/AGENTS_packet_visualizer.md` § "Advert-Path Identity Hints" for how the visualizer consumes this data.

## Clock Drift From Adverts

Every advert payload is `pub_key(32) || timestamp(4 LE) || signature(64) || app_data`, and the timestamp is the sender's own wall clock. It is inside the Ed25519-signed message, so it cannot be altered in flight without failing the signature check `_process_advertisement` already enforces — which makes it a free, tamper-proof, passive measurement of every node's clock.

- Drift is `advert_timestamp - our_receive_time`: **positive = the node is ahead of this server**.
- It is stored in its own table (`contact_clock_drift`) and **never** feeds `last_seen`/`last_advert`/route selection. Contact freshness must stay on our receive clock so a node with a bad RTC cannot skew routing (`app/packet_processor.py`).
- History is kept indefinitely; buckets older than 90 days are folded to one per day rather than deleted. Sign conventions, that horizon, severity bands, the trend fit, and the two inherent biases live in `app/clock_drift.py`. Read it before changing any threshold — the statistics panel and the contact pane both derive their wording from those constants.

A fourth, **Owner Outreach** (sidebar › Tools, `#owner-outreach`), lists nodes whose clock has stayed clearly wrong next to what is known about their owner; see § "Owner info and outreach" in `app/AGENTS.md`.

Three surfaces read it: a summary in the contact info pane, a mesh-wide section in Statistics, and a per-node **node stats page** (`#node-stats/{publicKey}`) carrying the full history. See `app/AGENTS.md` § "Clock drift measurement" for storage and aggregation, § "Node stats page" for the per-node endpoint, and `frontend/AGENTS.md` § "Clock drift surfaces" plus § "Node stats page" for the UI.

## Path Hash Modes

MeshCore firmware can encode path hops as 1-byte, 2-byte, or 3-byte identifiers.

- `path_hash_mode` values are `0` = 1-byte, `1` = 2-byte, `2` = 3-byte.
- `GET /api/radio/config` exposes both the current `path_hash_mode` and `path_hash_mode_supported`.
- `PATCH /api/radio/config` may update `path_hash_mode` only when the connected firmware supports it.
- Contact routing now uses canonical route fields: `direct_path`, `direct_path_len`, `direct_path_hash_mode`, plus optional `route_override_*`.
- The contact/API surface also exposes backend-computed `effective_route`, `effective_route_source`, `direct_route`, and `route_override` so send logic and UI do not reimplement precedence rules independently.
- Legacy `last_path`, `last_path_len`, and `out_path_hash_mode` are no longer part of the contact model or API contract.
- Route precedence for direct-message sends is: explicit override, then learned direct route, then flood.
- The learned direct route is sourced from radio contact sync (`out_path`) and PATH/path-discovery updates, matching how firmware updates `ContactInfo.out_path`.
- Advertisement paths are informational only. They are retained in `contact_advert_paths` for the contact pane and visualizer, but they are not used as DM send routes.
- `path_len` in API payloads is always hop count, not byte count. The actual path byte length is `hop_count * hash_size`.

## Data Flow

### Incoming Messages

1. Radio receives raw bytes → `packet_processor.py` parses, decrypts, deduplicates, and stores in database (primary path via `RX_LOG_DATA` event)
2. `event_handlers.py` handles higher-level events (`CONTACT_MSG_RECV`, `ACK`) as a fallback/supplement
3. `broadcast_event()` in `websocket.py` fans out to both WebSocket clients and MQTT
4. Frontend `useWebSocket` receives → updates React state

### Outgoing Messages

1. User types message → clicks send
2. `api.sendChannelMessage()` → POST to backend
3. Backend route delegates to service-layer send orchestration, which acquires the radio lock and calls MeshCore commands
4. Message stored in database with `outgoing=true`
5. For direct messages: ACK tracked; for channel: repeat detection

Direct-message send behavior intentionally mirrors the firmware/library `send_msg_with_retry(...)` flow:
- We push the contact's effective route to the radio via `add_contact(...)` before sending.
- If the initial `MSG_SENT` result includes an expected ACK code, background retries are armed.
- Non-final retry attempts use the effective route (`override > direct > flood`).
- Retry timing follows the radio's `suggested_timeout`.
- The final retry is sent as flood by resetting the path on the radio first, even if an override or direct route exists.
- Path math is always hop-count based; hop bytes are interpreted using the stored `path_hash_mode`.

### ACK and Repeat Detection

**Direct messages**: Expected ACK code is tracked. When ACK event arrives, message marked as acked.

Outgoing DMs send once immediately, then may retry up to 2 more times in the background only when the initial `MSG_SENT` result includes an expected ACK code and the message remains unacked. Retry timing follows the radio's `suggested_timeout` from `PACKET_MSG_SENT`, and the final retry is sent as flood even when a routing override is configured. DM ACK state is terminal on first ACK: sibling retry ACK codes are cleared so one DM should not accumulate multiple delivery confirmations from different retry attempts.

ACKs are not a contact-route source. They drive message delivery state and may appear in analytics/detail surfaces, but they do not update `direct_path*` or otherwise influence route selection for future sends.

**Channel messages**: Flood messages echo back through repeaters. Repeats are identified by the database UNIQUE constraint `idx_messages_dedup_null_safe` on `(type, conversation_key, text, COALESCE(sender_timestamp, 0))` where `type = 'CHAN'` — when an INSERT hits a duplicate, `_handle_duplicate_message()` in `packet_processor.py` adds the new path and, for outgoing messages only, increments the ack count. Incoming repeats add path data but do not change the ack count. There is no timestamp-windowed matching; deduplication is exact-match only.

**Incoming direct messages**: A separate unique index `idx_messages_incoming_priv_dedup` on `(type, conversation_key, text, COALESCE(sender_timestamp, 0), COALESCE(sender_key, ''))` where `type = 'PRIV' AND outgoing = 0` deduplicates incoming DMs. The additional `sender_key` term (added in migration 056) distinguishes room-server posts from different senders that arrive in the same second with identical text.

This message-layer echo/path handling is independent of raw-packet storage deduplication.

## Directory Structure

```
.
├── app/                    # FastAPI backend
│   ├── AGENTS.md           # Backend documentation
│   ├── main.py             # App entry, lifespan
│   ├── routers/            # API endpoints
│   ├── services/           # Shared backend orchestration/domain services, including radio_runtime access seam
│   ├── packet_processor.py # Raw packet pipeline, dedup, path handling
│   ├── repository/         # Database CRUD (contacts, channels, messages, raw_packets, settings, fanout)
│   ├── event_handlers.py   # Radio events
│   ├── decoder.py          # Packet decryption
│   ├── websocket.py        # Real-time broadcasts
│   ├── push/               # Web Push notification subsystem (VAPID keys, dispatch, send)
│   ├── assistant/          # AI assistant: Claude/DeepSeek/Gemini providers, DeepSeek account sign-in, tool loop, tools, scheduled tasks (see assistant/AGENTS_assistant.md)
│   └── fanout/             # Fanout bus: MQTT, bots, webhooks, Apprise, SQS (see fanout/AGENTS_fanout.md)
│   └── imaging/aeic/       # AEIC neural image codec (see imaging/aeic/AGENTS_aeic.md)
│   └── virtual_node/       # Virtual companion node: TCP proxy for other MeshCore apps (see virtual_node/AGENTS_virtual_node.md)
├── frontend/               # React frontend
│   ├── AGENTS.md           # Frontend documentation
│   ├── src/
│   │   ├── App.tsx         # Frontend composition entry (hooks → AppShell)
│   │   ├── api.ts          # REST client
│   │   ├── useWebSocket.ts # WebSocket hook
│   │   └── components/
│   │       ├── CrackerPanel.tsx  # WebGPU key cracking
│   │       ├── MapView.tsx       # Leaflet map showing node locations
│   │       └── ...
│   └── vite.config.ts
├── homeassistant/          # Home Assistant app: config.yaml (version, options), Dockerfile, DOCS.md, CHANGELOG.md, option labels
├── repository.yaml         # Lets Home Assistant add this GitHub repository as an app store
├── pkg/aur/                # AUR package files (PKGBUILD, systemd service, env, install hooks)
├── scripts/                # Quality / release helpers (listing below is representative, not exhaustive)
│   ├── build/
│   │   ├── collect_licenses.sh # Gather third-party license attributions
│   │   └── publish.sh          # Version bump, changelog, docker build & push
│   ├── quality/
│   │   ├── all_quality.sh      # Repo-standard autofix + validate gate
│   │   ├── e2e.sh              # End-to-end test runner
│   │   ├── extended_quality.sh # Quality gate plus e2e and Docker matrix
│   │   └── test_aur_package.sh # Build + install AUR package in Arch Docker containers
│   └── setup/
│       ├── fetch_prebuilt_frontend.py # Download release frontend fallback
│       └── install_service.sh         # Install/configure Linux systemd service
├── README_ADVANCED.md      # Advanced setup, troubleshooting, and service guidance
├── CONTRIBUTING.md         # Contributor workflow and testing guidance
├── tests/                  # Backend tests (pytest)
├── data/                   # SQLite database (runtime)
└── pyproject.toml          # Python dependencies
```

## Development Setup

### Backend

```bash
# Install dependencies
uv sync

# Run server (auto-detects radio)
uv run uvicorn app.main:app --reload

# Or specify port
MESHCORE_SERIAL_PORT=/dev/cu.usbserial-0001 uv run uvicorn app.main:app --reload
```

### Frontend

```bash
cd frontend
npm install
npm run dev    # http://localhost:5173, proxies /api to :8000
```

### Both Together (Development)

Terminal 1: `uv run uvicorn app.main:app --reload`
Terminal 2: `cd frontend && npm run dev`

### Production

In production, the FastAPI backend serves the compiled frontend. Build the frontend first:

```bash
cd frontend && npm install && npm run build && cd ..
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Access at `http://localhost:8000`. All API routes are prefixed with `/api`.

If `frontend/dist` is missing, the backend falls back to `frontend/prebuilt` when present (for example from the release zip artifact). If neither build directory is available, startup logs an explicit error and continues serving API routes without frontend static routes mounted.

## Testing

### Backend (pytest)

```bash
PYTHONPATH=. uv run pytest tests/ -v
```

Key test files:
- `tests/test_api.py` - Broad API integration coverage across routers and read-state flows
- `tests/test_packet_pipeline.py` - End-to-end packet processing, decrypt, dedup, and message creation
- `tests/test_event_handlers.py` - ACK tracking, fallback DM handling, and event subscription cleanup
- `tests/test_send_messages.py` - Outgoing DM/channel send workflows, retries, and bot-trigger wiring
- `tests/test_packets_router.py` - Historical decrypt, maintenance, and raw-packet detail endpoints
- `tests/test_repeater_routes.py` - Repeater command/telemetry/trace pane endpoints
- `tests/test_room_routes.py` - Room-server login/status/ACL/telemetry endpoints
- `tests/test_radio_router.py` - Radio config, advert, discovery, trace, and reconnect endpoints
- `tests/test_radio_sync.py` - Radio sync, periodic tasks, contact offload/reload, and pending-message flushes
- `tests/test_fanout.py` - Fanout config CRUD, scope matching, and manager dispatch
- `tests/test_fanout_integration.py` - Integration-module lifecycle and delivery behavior
- `tests/test_statistics.py` - Aggregated mesh/network statistics and noise-floor snapshots
- `tests/test_version_info.py` - Version/build metadata resolution
- `tests/test_websocket.py` - WS manager broadcast and cleanup behavior
- `tests/test_ha_app.py` - Home Assistant app packaging: release notes, option labels, Dockerfile parity
- `tests/test_frontend_static.py` - Frontend static route registration and fallback behavior

For the fuller backend inventory, see `app/AGENTS.md`. For frontend-specific suites, see `frontend/AGENTS.md`.

### Frontend (Vitest)

```bash
cd frontend
npm run test:run
```

### Before Completing Major Changes

**Run `./scripts/quality/all_quality.sh` before finishing major changes that have modified code or tests.** It is the standard repo gate: autofix first, then type checks, tests, and the standard frontend build. This is not necessary for docs-only changes. For minor changes (like wording, color, spacing, etc.), wait until prompted to run the quality gate.

## API Summary

All endpoints are prefixed with `/api` (e.g., `/api/health`).

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Connection status, fanout statuses, bots_disabled flag, `virtual_node` listener/client/command counters |
| GET | `/api/debug` | Support snapshot: recent logs, live radio probe, contact/channel drift audit, and running version/git info |
| GET | `/api/radio/config` | Radio configuration, including `path_hash_mode`, `path_hash_mode_supported`, advert-location on/off, and `multi_acks_enabled` |
| PATCH | `/api/radio/config` | Update name, location, advert-location on/off, `multi_acks_enabled`, radio params, and `path_hash_mode` when supported |
| GET | `/api/radio/private-key` | Export in-memory private key as hex (requires `MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT=true`) |
| PUT | `/api/radio/private-key` | Import private key to radio |
| POST | `/api/radio/advertise` | Send advertisement (`mode`: `flood` or `zero_hop`, default `flood`) |
| POST | `/api/radio/discover` | Run a short mesh discovery sweep for nearby repeaters/sensors |
| POST | `/api/radio/discover-regions` | Sweep nearby repeaters (anon regions request) for flood-allowed region names to merge into `known_regions` |
| POST | `/api/radio/trace` | Send a multi-hop trace loop through known repeaters and back to the local radio |
| POST | `/api/radio/reboot` | Reboot radio or reconnect if disconnected |
| POST | `/api/radio/disconnect` | Disconnect from radio and pause automatic reconnect attempts |
| POST | `/api/radio/reconnect` | Manual radio reconnection |
| GET | `/api/contacts` | List contacts |
| GET | `/api/contacts/analytics` | Unified keyed-or-name contact analytics payload |
| GET | `/api/contacts/repeaters/advert-paths` | List recent unique advert paths for all contacts |
| POST | `/api/contacts` | Create contact (optionally trigger historical DM decrypt) |
| POST | `/api/contacts/bulk-delete` | Delete multiple contacts |
| DELETE | `/api/contacts/{public_key}` | Delete contact |
| POST | `/api/contacts/{public_key}/mark-read` | Mark contact conversation as read |
| POST | `/api/contacts/{public_key}/command` | Send CLI command to repeater |
| POST | `/api/contacts/{public_key}/routing-override` | Set or clear a forced routing override |
| POST | `/api/contacts/{public_key}/trace` | Trace route to contact |
| POST | `/api/contacts/{public_key}/path-discovery` | Discover forward/return paths and persist the learned direct route |
| POST | `/api/contacts/{public_key}/repeater/login` | Log in to a repeater (escalates to one flood retry if the first attempt draws no reply) |
| POST | `/api/contacts/{public_key}/repeater/status` | Fetch repeater status telemetry |
| POST | `/api/contacts/{public_key}/repeater/lpp-telemetry` | Fetch CayenneLPP sensor data |
| POST | `/api/contacts/{public_key}/repeater/neighbors` | Fetch repeater neighbors |
| POST | `/api/contacts/{public_key}/repeater/acl` | Fetch repeater ACL |
| POST | `/api/contacts/{public_key}/repeater/node-info` | Fetch repeater name, location, and clock via CLI |
| POST | `/api/contacts/{public_key}/repeater/radio-settings` | Fetch repeater radio config via CLI |
| POST | `/api/contacts/{public_key}/repeater/regions` | Fetch repeater region hierarchy via CLI, falling back to the guest anon flood-allowed region names (`source`: `cli` or `anon`) |
| POST | `/api/contacts/{public_key}/repeater/advert-intervals` | Fetch advert intervals |
| POST | `/api/contacts/{public_key}/repeater/owner-info` | Fetch owner info |
| GET | `/api/contacts/{public_key}/repeater/telemetry-history` | Stored telemetry history for a repeater (read-only, no radio access) |
| POST | `/api/contacts/{public_key}/telemetry` | Fetch CayenneLPP telemetry from any contact (single attempt, 10s timeout) |
| GET | `/api/contacts/{public_key}/telemetry-history` | Stored LPP telemetry history for a contact (read-only, no radio access) |
| GET | `/api/contacts/{public_key}/owner` | Saved owner info for a node: firmware `owner.info`, operator notes, contacted mark, derived contact hints (no radio access) |
| PATCH | `/api/contacts/{public_key}/owner` | Edit the operator's owner notes and/or the contacted mark (`notified`) |
| POST | `/api/contacts/{public_key}/owner/refresh` | Fetch a repeater's or room's owner info now (guest login, or a room's stored room-poll credential) and save it; outcome in `attempt_status` |
| GET | `/api/contacts/owner-outreach` | Nodes whose clock has stayed clearly wrong lately, with their owner info (read-only; nothing is sent) |
| POST | `/api/contacts/{public_key}/room/login` | Log in to a room server (escalates to one flood retry if the first attempt draws no reply); `resync_history` resets the radio-side room sync cursor so the room re-pushes its retained post history |
| POST | `/api/contacts/{public_key}/room/status` | Fetch room-server status telemetry |
| POST | `/api/contacts/{public_key}/room/lpp-telemetry` | Fetch room-server CayenneLPP sensor data |
| POST | `/api/contacts/{public_key}/room/acl` | Fetch room-server ACL entries |
| GET | `/api/channels` | List channels |
| GET | `/api/channels/{key}/detail` | Comprehensive channel profile (message stats, top senders) |
| POST | `/api/channels` | Create channel |
| POST | `/api/channels/bulk-hashtag` | Create multiple hashtag channels |
| DELETE | `/api/channels/{key}` | Delete channel |
| POST | `/api/channels/{key}/flood-scope-override` | Set or clear a per-channel regional flood-scope override |
| POST | `/api/channels/{key}/path-hash-mode-override` | Set or clear a per-channel path hash mode override |
| POST | `/api/channels/{key}/mark-read` | Mark channel as read |
| GET | `/api/messages` | List with filters (`q`, `after`/`after_id` for forward pagination) |
| GET | `/api/messages/around/{id}` | Get messages around a specific message (for jump-to-message) |
| POST | `/api/messages/direct` | Send direct message |
| POST | `/api/messages/channel` | Send channel message |
| POST | `/api/messages/channel/{message_id}/resend` | Resend channel message (default: byte-perfect within 30s; `?new_timestamp=true`: fresh timestamp, no time limit, creates new message row) |
| POST | `/api/messages/{message_id}/react` | Send a MeshCore Open Advanced compatible emoji reaction to a message (see `app/AGENTS.md` § Emoji reactions) |
| GET | `/api/packets/undecrypted/count` | Count of undecrypted packets |
| GET | `/api/packets/{packet_id}` | Fetch one stored raw packet by row ID for on-demand inspection |
| POST | `/api/packets/region-backfill` | Re-resolve region scope for stored channel messages with retained raw packets |
| POST | `/api/packets/decrypt/historical` | Decrypt stored packets |
| POST | `/api/packets/maintenance` | Delete old packets and vacuum |
| GET | `/api/read-state/unreads` | Server-computed unread counts, mentions, last message times, `last_read_ats` boundaries, and `first_unread_ids` (unread-divider anchor) |
| POST | `/api/read-state/mark-all-read` | Mark all conversations as read |
| GET | `/api/virtual-node` | Virtual companion node overview: listener state, counters, connected apps, remembered apps (history cursors), admin switch |
| DELETE | `/api/virtual-node/clients/{client_id}` | Forget a remembered app so its next connection starts at the present |
| POST | `/api/virtual-node/connections/{peer}/disconnect` | Close one connected app's socket |
| GET | `/api/settings` | Get app settings |
| PATCH | `/api/settings` | Update app settings |
| POST | `/api/settings/favorites/toggle` | Toggle favorite status |
| POST | `/api/settings/blocked-keys/toggle` | Toggle blocked key |
| POST | `/api/settings/blocked-names/toggle` | Toggle blocked name |
| POST | `/api/settings/tracked-telemetry/toggle` | Toggle tracked telemetry repeater |
| GET | `/api/settings/tracked-telemetry/schedule` | Current telemetry scheduling derivation and next-run-at timestamp |
| POST | `/api/settings/clock-sync-repeaters/toggle` | Toggle automatic clock sync for a tracked repeater during telemetry collection |
| POST | `/api/settings/clock-autofix-repeaters/toggle` | Toggle automatic forward-clock fixing (`clkreboot` + re-sync) for a clock-synced repeater |
| GET | `/api/settings/host-clock` | Whether this server's own clock is trusted to be pushed to repeaters (`?force=true` re-queries the time reference) |
| POST | `/api/settings/tracked-telemetry-contacts/toggle` | Toggle tracked LPP telemetry for any contact |
| GET | `/api/settings/tracked-telemetry-contacts/schedule` | Contact telemetry scheduling derivation (shared ceiling with repeaters) |
| POST | `/api/settings/muted-channels/toggle` | Toggle muted status for a channel |
| GET | `/api/fanout` | List all fanout configs |
| POST | `/api/fanout` | Create new fanout config |
| PATCH | `/api/fanout/{id}` | Update fanout config (triggers module reload) |
| DELETE | `/api/fanout/{id}` | Delete fanout config (stops module) |
| POST | `/api/fanout/bots/disable-until-restart` | Stop bot fanout modules and keep bots disabled until the process restarts |
| GET | `/api/identities` | Extra identities with unread counts, and whether the radio can acknowledge for them (keys never returned) |
| POST | `/api/identities` | Add an identity (`name`, optional `private_key`; generated when left out; `listen_only`) |
| PATCH/DELETE | `/api/identities/{public_key}` | Rename, turn on/off or set `listen_only` (no acknowledgements, sends or adverts) / delete with its key and messages |
| GET | `/api/identities/{public_key}/private-key` | Export its key (requires `MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT=true`) |
| POST | `/api/identities/{public_key}/advertise` | Send its advert (`flood`, default true; false = zero hop) |
| GET | `/api/identities/{public_key}/messages` | DMs to and from it, newest first (`limit`, `before_id`) |
| POST | `/api/identities/{public_key}/messages` | Send a DM as this identity (`contact_key`, `text` up to 155 bytes); retried in the background |
| POST | `/api/identities/{public_key}/mark-read` | Mark its messages read up to `up_to_id` |
| GET | `/api/statistics` | Aggregated mesh network statistics, including `region_scope_24h` regional flood-scope adoption and the `live_compare` section |
| GET | `/api/live-feed/status` | Live feed comparison: config in effect plus the sync loop's last outcome |
| POST | `/api/live-feed/sync` | Run one live feed sync now |
| GET | `/api/live-feed/regions` | Regions (observer IATA codes) the configured Beacon or CoreScope instance knows |
| GET | `/api/live-feed/stats` | Both / node-only / live-only counts for a `window` |
| GET | `/api/live-feed/messages` | Node + live feed channel messages merged without duplicates, each marked with its source |
| GET | `/api/live-feed/trace` | Where one message travelled: every observer's reception and this node's, relay hashes resolved to nodes (`packet_hash` and/or `message_id`) |
| GET | `/api/push/vapid-public-key` | VAPID public key for browser push subscription |
| POST | `/api/push/subscribe` | Register/upsert a push subscription |
| GET | `/api/push/subscriptions` | List all push subscriptions |
| PATCH | `/api/push/subscriptions/{id}` | Update subscription label or filter preferences |
| DELETE | `/api/push/subscriptions/{id}` | Delete a push subscription |
| POST | `/api/push/subscriptions/{id}/test` | Send a test push notification |
| GET | `/api/push/conversations` | Global list of push-enabled conversation state keys |
| POST | `/api/push/conversations/toggle` | Add or remove a conversation from the global push list |
| GET | `/api/assistant/settings` | AI assistant settings (provider `claude`/`deepseek`/`gemini`, models, effort, approval, DeepSeek sign-in state; keys and tokens never returned) |
| PATCH | `/api/assistant/settings` | Update assistant settings (`api_key` / `deepseek_api_key` / `gemini_api_key` set to `""` clear a stored key) |
| POST/GET/DELETE | `/api/assistant/deepseek/login` | Start / poll / cancel a DeepSeek account sign-in (browser approval; spends the account's balance) |
| POST | `/api/assistant/deepseek/login/complete` | Finish a DeepSeek sign-in from the `127.0.0.1` address the browser ended on |
| POST | `/api/assistant/deepseek/logout` | Sign out of the DeepSeek account and forget its token |
| GET | `/api/assistant/conversations` | Assistant conversations (chats and scheduled-task runs) |
| POST | `/api/assistant/conversations` | Start a conversation |
| GET | `/api/assistant/conversations/{id}` | Conversation with messages and tool calls awaiting approval |
| DELETE | `/api/assistant/conversations/{id}` | Delete a conversation |
| POST | `/api/assistant/conversations/{id}/messages` | Send a message; runs the tool loop until the assistant answers or needs approval |
| POST | `/api/assistant/conversations/{id}/approval` | Approve or decline pending tool calls, then continue |
| PATCH | `/api/assistant/conversations/{id}` | Rename a conversation |
| POST | `/api/assistant/conversations/{id}/stop` | Stop the answer being written (a running tool finishes first) |
| POST | `/api/assistant/conversations/{id}/retry` | Try again after a failed or stopped answer (`can_continue`) |
| POST | `/api/assistant/conversations/{id}/regenerate` | Answer the last message again, replacing the previous answer |
| PATCH | `/api/assistant/conversations/{id}/messages/{message_id}` | Edit an operator message: it and everything after it are replaced |
| GET/POST | `/api/assistant/tasks` | List / create scheduled tasks (one-shot `run_at` or `cron`; `message` or `prompt`) |
| PATCH/DELETE | `/api/assistant/tasks/{id}` | Edit / delete a scheduled task |
| POST | `/api/assistant/tasks/{id}/run` | Run a scheduled task now |
| WS | `/api/ws` | Real-time updates |

## Key Concepts

### Contact Public Keys

- Full key: 64-character hex string
- Prefix: 12-character hex (used for matching)
- Lookups use `LIKE 'prefix%'` for matching

### Contact Types

- `0` - Unknown
- `1` - Client (regular node)
- `2` - Repeater
- `3` - Room
- `4` - Sensor

### Channel Keys

- Stored as 32-character hex string (TEXT PRIMARY KEY)
- Hashtag channels: `SHA256("#name")[:16]` converted to hex
- Hashtag channel names are hashed **verbatim** (any character — `&`, capitals, spaces, accents — is valid), matching `meshcore_py` / meshcore-cli / meshcore.js, which impose no character restriction (firmware never validates or even sees the name; it only receives the precomputed secret). The New-Conversation UI defaults to normalizing names to lowercase `[a-z0-9-]`, but a "Permit capitals, whitespace, and extended characters" toggle hashes the name exactly as typed for cross-client interop. The only server-side limit is non-empty and ≤32 UTF-8 bytes including the leading `#` (the on-radio name field size).
- Custom channels: User-provided or generated
- Channels may also persist `flood_scope_override`; when set, channel sends temporarily switch the radio flood scope to that value for the duration of the send, then restore the global app setting.
- Channels may persist `path_hash_mode_override` (0/1/2); when set, channel sends temporarily switch the radio path hash mode for the duration of the send, then restore the radio default.

### Message Types

- `PRIV` - Direct messages
- `CHAN` - Channel messages
- Both use `conversation_key` (user pubkey for PRIV, channel key for CHAN)

### Read State Tracking

Read state (`last_read_at`) is tracked **server-side** for consistency across devices:
- Stored as Unix timestamp in `contacts.last_read_at` and `channels.last_read_at`
- Updated via `POST /api/contacts/{public_key}/mark-read` and `POST /api/channels/{key}/mark-read`
- Bulk update via `POST /api/read-state/mark-all-read`
- Aggregated counts via `GET /api/read-state/unreads` (server-side computation of counts, mention flags, `last_message_times`, `last_read_ats`, and `first_unread_ids`)

**State Tracking Keys (Frontend)**: Generated by `getStateKey()` for message times (sidebar sorting):
- Channels: `channel-{channel_key}`
- Contacts: `contact-{full-public-key}`

**Note:** These are NOT the same as `Message.conversation_key` (the database field).

### Fanout Bus (MQTT, Bots, Webhooks, Apprise, SQS)

All external integrations are managed through the fanout bus (`app/fanout/`). Each integration is a `FanoutModule` with scope-based event filtering, stored in the `fanout_configs` table and managed via `GET/POST/PATCH/DELETE /api/fanout`.

`broadcast_event()` in `websocket.py` dispatches `message` and `raw_packet` events to the fanout manager. See `app/fanout/AGENTS_fanout.md` for full architecture details.

Community MQTT forwards raw packets only. Its derived `path` field, when present on direct packets, is a comma-separated list of hop identifiers as reported by the packet format. Token width therefore varies with the packet's path hash mode; it is intentionally not a flat per-byte rendering.

### Web Push Notifications

Web Push is a standalone subsystem (`app/push/`) that sends browser push notifications for incoming messages even when the browser tab is closed. It is **not** a fanout module — it manages its own per-browser subscriptions, while the set of push-enabled conversations is stored once per server instance.

- **Requires HTTPS** (self-signed certificates work) and outbound internet from the server to reach browser push services (Google FCM, Mozilla autopush).
- VAPID key pair is auto-generated on first startup and stored in `app_settings`.
- Each browser subscription is stored in `push_subscriptions` with device identity and delivery state. The set of push-enabled conversations is stored globally in `app_settings.push_conversations`, so all subscribed browsers receive the same configured rooms/DMs.
- `broadcast_event()` in `websocket.py` dispatches to `push_manager.dispatch_message()` alongside fanout for `message` events.
- Expired subscriptions (HTTP 404/410 from push service) are auto-deleted.
- Frontend: service worker (`sw.js`) handles push display and notification click navigation. The `BellRing` icon in `ChatHeader` toggles per-conversation push. Device management lives in Settings > Local.

### Server-Side Decryption

The server can decrypt packets using stored keys, both in real-time and for historical packets.

**Channel messages**: Decrypted automatically when a matching channel key is available.

**Direct messages**: Decrypted server-side using the private key exported from the radio on startup. This enables DM decryption even when the contact isn't loaded on the radio. The private key is stored in memory only (see `keystore.py`).

**Extra identities**: DMs for keys other than the radio's own are decrypted, stored in `identity_messages`, acknowledged and answered by the server (`app/identities.py`, companion firmware v1.16.0+). Those keys *are* persisted, in the `identities` table. See `app/AGENTS.md` § "Extra identities".

## MeshCore Library

The `meshcore_py` library provides radio communication. Key patterns:

```python
# Connection
mc = await MeshCore.create_serial(port="/dev/ttyUSB0")

# Commands
await mc.commands.send_msg(dst, msg)
await mc.commands.send_chan_msg(channel_idx, msg)
await mc.commands.get_contacts()
await mc.commands.set_channel(idx, name, key)

# Events
mc.subscribe(EventType.CONTACT_MSG_RECV, handler)
mc.subscribe(EventType.CHANNEL_MSG_RECV, handler)
mc.subscribe(EventType.ACK, handler)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MESHCORE_SERIAL_PORT` | auto-detect | Serial port for radio |
| `MESHCORE_TCP_HOST` | *(none)* | TCP host for radio (mutually exclusive with serial/BLE) |
| `MESHCORE_TCP_PORT` | `5000` | TCP port (used with `MESHCORE_TCP_HOST`) |
| `MESHCORE_BLE_ADDRESS` | *(none)* | BLE device address (mutually exclusive with serial/TCP) |
| `MESHCORE_BLE_PIN` | *(required with BLE)* | BLE PIN code |
| `MESHCORE_SERIAL_BAUDRATE` | `115200` | Serial baud rate |
| `MESHCORE_LOG_LEVEL` | `INFO` | Logging level (`DEBUG`/`INFO`/`WARNING`/`ERROR`) |
| `MESHCORE_DATABASE_PATH` | `data/meshcore.db` | SQLite database location |
| `MESHCORE_DISABLE_BOTS` | `false` | Disable bot system entirely (blocks execution and config) |
| `MESHCORE_BASIC_AUTH_USERNAME` | *(none)* | Optional app-wide HTTP Basic auth username; must be set together with `MESHCORE_BASIC_AUTH_PASSWORD` |
| `MESHCORE_BASIC_AUTH_PASSWORD` | *(none)* | Optional app-wide HTTP Basic auth password; must be set together with `MESHCORE_BASIC_AUTH_USERNAME` |
| `MESHCORE_ENABLE_MESSAGE_POLL_FALLBACK` | `false` | Switch the always-on radio audit task from hourly checks to aggressive 10-second polling; the audit checks both missed message drift and channel-slot cache drift |
| `MESHCORE_FORCE_CHANNEL_SLOT_RECONFIGURE` | `false` | Disable channel-slot reuse and force `set_channel(...)` before every channel send, even on serial/BLE |
| `MESHCORE_RESIDENT_CHANNELS_ENABLED` | `true` | Keep channels loaded in the radio's slots (Public first, then favorites and the most recently active, one scratch slot always kept free) so the firmware decrypts and queues their messages as a fallback for the raw RX-log route. `false` restores the original behaviour: every slot is wiped at startup and channels are loaded at send time only |
| `MESHCORE_RX_SILENCE_TIMEOUT_SECONDS` | `300` | RX silence watchdog: seconds without a raw RX-log frame before the radio's packet counters are probed. If the radio heard packets that never reached us, the link is reconnected and, failing that, the radio is rebooted. `0` disables the watchdog |
| `MESHCORE_TCP_KEEPALIVE_IDLE_SECONDS` | `30` | TCP keepalive idle time on a WiFi companion link so a dead peer is noticed within about a minute instead of hours; `0` leaves the OS default |
| `MESHCORE_LOAD_WITH_AUTOEVICT` | `false` | Enable autoevict contact loading: sets `AUTO_ADD_OVERWRITE_OLDEST` on the radio so adds never fail with TABLE_FULL, skips the removal phase during reconcile, and allows blind loading when `get_contacts` fails. Loaded contacts are not radio-favorited and may be evicted by new adverts when the table is full. |
| `MESHCORE_SKIP_POST_CONNECT_SYNC` | `false` | Debug/diagnostic escape hatch: skip the contact/channel sync-and-offload, startup advertisement, and pending-message drain during post-connect setup, and do not start the periodic sync/advert/message-poll/telemetry background loops. Handler registration, key export, time sync, flood-scope apply, and auto message fetching still run. Useful when the radio's contact/channel state must be left untouched; not for normal operation. |
| `MESHCORE_HOST_CLOCK_NTP_SERVER` | `pool.ntp.org` | SNTP server used to verify this server's own clock before it is pushed to repeaters (`app/host_clock.py`); empty disables |
| `MESHCORE_HOST_CLOCK_HTTP_REFERENCE` | `https://www.cloudflare.com` | HTTPS URL whose `Date` header is the fallback time reference when NTP is blocked; empty disables |
| `MESHCORE_HOST_CLOCK_MAX_OFFSET_SECONDS` | `60` | Largest host-vs-reference offset still trusted; beyond it every clock push to repeaters is refused |
| `MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT` | `false` | Enable `GET /api/radio/private-key` to return the in-memory private key as hex. Disabled by default; only enable on a trusted network where you need to retrieve the key (e.g. for backup or migration). |
| `MESHCORE_VAPID_SUBJECT` | `mailto:noreply@meshcore.local` | Subject (`sub`) claim for Web Push VAPID tokens; must be a `mailto:` or `https:` contact. Apple's push service (APNs) rejects the default `.local` domain with `403 BadJwtToken`, so iOS/Safari operators must set this to a real address. Google FCM (Chrome/Android) accepts the default. |
| `MESHCORE_VIRTUAL_NODE_ENABLED` | `false` | Start the virtual companion node: a TCP server speaking the MeshCore companion protocol so other apps (mobile app over WiFi, meshcore-cli, Home Assistant) use this server as their radio. Contacts, channels, identity, clock, battery and inbound messages are served from server state; read-only device queries are cached 30 s; sends and config writes are forwarded under the radio lock. See `app/virtual_node/AGENTS_virtual_node.md`. |
| `MESHCORE_VIRTUAL_NODE_HOST` | `0.0.0.0` | Interface the virtual node listens on |
| `MESHCORE_VIRTUAL_NODE_PORT` | `5000` | Port the virtual node listens on |
| `MESHCORE_VIRTUAL_NODE_READ_ONLY` | `false` | Refuse every transmit, radio-config and contact/channel write from connected apps; they can still read |
| `MESHCORE_VIRTUAL_NODE_REPLAY_LIMIT` | `1000` | Missed incoming messages replayed to a returning app (identified by APP_START name + peer address; cursor in `virtual_node_clients`). Newest win when more were missed; `0` disables replay |
| `ANTHROPIC_API_KEY` | *(none)* | Claude API key for the AI assistant when none is stored in its settings (a stored key takes precedence) |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | *(none)* | Google Gemini API key (free from Google AI Studio) for the AI assistant when none is stored in its settings |
| `DEEPSEEK_API_KEY` | *(none)* | DeepSeek API key for the AI assistant when DeepSeek is set to API-key sign-in and none is stored (a stored key takes precedence) |

**Note:** Runtime app settings are stored in the database (`app_settings` table), not environment variables. These include `max_radio_contacts`, `auto_decrypt_dm_on_advert`, `advert_interval`, `last_advert_time`, `last_message_times`, `flood_scope`, `known_regions`, `blocked_keys`, `blocked_names`, `discovery_blocked_types`, `tracked_telemetry_repeaters`, `tracked_telemetry_contacts`, `clock_sync_repeaters`, `clock_autofix_repeaters`, `auto_resend_channel`, `telemetry_interval_hours`, `owner_info_refresh_days` (default 7: days between background owner-info refreshes of repeaters and rooms, 0 = off), and `virtual_node_allow_admin_commands` (default off: whether apps on the virtual companion node may change radio settings). `max_radio_contacts` is the configured radio contact capacity baseline used by background maintenance: favorites reload first, non-favorite fill targets about 80% of that value, and full offload/reload triggers around 95% occupancy. They are configured via `GET/PATCH /api/settings`. MQTT, bot, webhook, Apprise, and SQS configs are stored in the `fanout_configs` table, managed via `/api/fanout`. If the radio's channel slots appear unstable or another client is mutating them underneath this app, operators can force the old always-reconfigure send path with `MESHCORE_FORCE_CHANNEL_SLOT_RECONFIGURE=true`.

Byte-perfect channel retries are user-triggered via `POST /api/messages/channel/{message_id}/resend` and are allowed for 30 seconds after the original send.

**Transport mutual exclusivity:** Only one of `MESHCORE_SERIAL_PORT`, `MESHCORE_TCP_HOST`, or `MESHCORE_BLE_ADDRESS` may be set. If none are set, serial auto-detection is used.

## Errata & Known Non-Issues

### `meshcore_py` advert parsing can crash on malformed/truncated RF log packets

The vendored MeshCore Python reader's `LOG_DATA` advert path assumes the decoded advert payload always contains at least 101 bytes of advert body and reads the flags byte with `pk_buf.read(1)[0]` without a length guard. If a malformed or truncated RF log frame slips through, `MessageReader.handle_rx()` can fail with `IndexError: index out of range` from `meshcore/reader.py` while parsing payload type `0x04` (advert).

This does not indicate database corruption or a message-store bug. It is a parser-hardening gap in `meshcore_py`: the reader does not fully mirror firmware-side packet/path validation before attempting advert decode. The practical effect is usually a one-off asyncio task failure for that packet while later packets continue processing normally.

### Channel-message dedup intentionally treats same-name/same-text/same-second channel sends as indistinguishable because they are

Channel message storage deduplicates on `(type, conversation_key, text, sender_timestamp)`. Reviewers often flag this as "missing sender identity," but for channel messages the stored `text` already includes the displayed sender label (for example `Alice: hello`). That means two different users only collide when they produce the same rendered sender name, the same body text, and the same sender timestamp.

In that case, RemoteTerm usually does not have enough information to distinguish "two independent same-name sends" from "one message observed again as an echo/repeat." Without a reliable sender identity at ingest, treating those packets as the same message is an accepted limitation of the observable data model, not an obvious correctness bug.
