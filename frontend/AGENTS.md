# Frontend AGENTS.md

This document is the frontend working guide for agents and developers.
Keep it aligned with `frontend/src` source code.

## Stack

- React 18 + TypeScript
- Vite
- Vitest + Testing Library
- shadcn/ui primitives
- Tailwind utility classes + local CSS (`index.css`, `styles.css`)
- Sonner (toasts)
- Leaflet / react-leaflet (map)
- `@michaelhart/meshcore-decoder` installed via npm alias to `meshcore-decoder-multibyte-patch`
- `meshcore-hashtag-cracker` + `nosleep.js` (channel cracker)
- Multibyte-aware decoder build published as `meshcore-decoder-multibyte-patch`

## Code Ethos

- Prefer fewer, stronger modules over many thin wrappers.
- Split code only when the new hook/component owns a real invariant or workflow.
- Keep one reasoning unit readable in one place, even if that file is moderately large.
- Avoid dedicated files whose main job is pass-through, prop bundling, or renaming.
- For this repo, "locally dense but semantically obvious" is better than indirection-heavy "clean architecture".
- When refactoring, preserve behavior first and add tests around the seam being moved.

## Frontend Map

```text
frontend/src/
├── main.tsx                # React entry point (StrictMode, root render)
├── App.tsx                 # Data/orchestration entry that wires hooks into AppShell
├── api.ts                  # Typed REST client
├── types.ts                # Shared TS contracts
├── useWebSocket.ts         # WS lifecycle + event dispatch
├── wsEvents.ts             # Typed WS event parsing / discriminated union
├── prefetch.ts             # Consumes prefetched API promises started in index.html
├── index.css               # Global styles/utilities
├── styles.css              # Additional global app styles
├── themes.css              # Color theme definitions
├── contexts/
│   ├── DistanceUnitContext.tsx # Browser-local distance-unit context/provider
│   ├── PathHopWidthContext.tsx # Browser-local path hop-width display preference
│   ├── RichPayloadContext.tsx  # Browser-local rich MeshCore payload rendering preference
│   └── PushSubscriptionContext.tsx # Push subscription state context/provider
├── lib/
│   └── utils.ts            # cn() — clsx + tailwind-merge helper
├── networkGraph/
│   └── packetNetworkGraph.ts # Packet→network graph construction shared by visualizer surfaces
├── stores/
│   ├── rawPacketStore.ts   # Overheard packet stream + session stats, outside React
│   └── decryptProgressStore.ts # Historical decrypt sweep progress, outside React
├── hooks/
│   ├── index.ts            # Central re-export of all hooks
│   ├── useConversationActions.ts   # Send/resend/trace/block conversation actions
│   ├── useConversationNavigation.ts # Search target, selection reset, and info-pane navigation state
│   ├── useConversationMessages.ts  # Conversation timeline loading, cache restore, jump-target loading, pagination, dedup, pending ACK buffering
│   ├── useUnreadCounts.ts          # Unread counters, mentions, recent-sort timestamps
│   ├── useRealtimeAppState.ts      # WebSocket event application and reconnect recovery
│   ├── useAppShell.ts              # App-shell view state (settings/sidebar/modals/cracker)
│   ├── useRepeaterDashboard.ts      # Repeater dashboard state (login, panes, console, retries)
│   ├── useRadioControl.ts          # Radio health/config state, reconnection, mesh discovery sweeps
│   ├── useAppSettings.ts           # Settings, favorites, preferences migration
│   ├── useConversationRouter.ts    # URL hash → active conversation routing
│   ├── useContactsAndChannels.ts   # Contact/channel loading, creation, deletion
│   ├── useBrowserNotifications.ts  # Per-conversation browser notification preferences + dispatch
│   ├── usePushSubscription.ts      # Web Push subscription lifecycle, per-conversation filters
│   ├── useChatsTab.ts              # Phone Chats tab: back to the last chat, or open the list
│   ├── useFaviconBadge.ts          # Browser tab unread badge state
│   ├── useEntranceSettled.ts       # Defers entrance animation work until layout settles
│   └── useRememberedServerPassword.ts # Browser-local repeater/room password persistence
├── components/
│   ├── AppShell.tsx            # App-shell layout: status, sidebar, search/settings panes, cracker, modals, security warning
│   ├── ConversationPane.tsx    # Active conversation surface selection (map/raw/trace/repeater/room/chat/empty)
│   ├── visualizer/
│   │   ├── useVisualizerData3D.ts   # Packet→graph data pipeline, repeat aggregation, simulation state
│   │   ├── useVisualizer3DScene.ts  # Three.js scene lifecycle, buffers, hover/pin interaction
│   │   ├── VisualizerControls.tsx   # Visualizer legends and control panel overlay
│   │   ├── VisualizerTooltip.tsx    # Hover/pin node detail overlay
│   │   └── shared.ts                # Graph node/link types and shared rendering helpers
│   └── ...
├── utils/
│   ├── urlHash.ts              # Hash parsing and encoding
│   ├── conversationState.ts    # State keys, in-memory + localStorage helpers
│   ├── messageParser.ts        # Message text → rendered segments
│   ├── pathUtils.ts            # Distance/validation helpers for paths + map
│   ├── pubkey.ts               # getContactDisplayName (12-char prefix fallback)
│   ├── contactAvatar.ts        # Avatar color derivation from public key
│   ├── rawPacketIdentity.ts    # observation_id vs id dedup helpers
│   ├── rawPacketStats.ts       # Session packet stats windows, rankings, and coverage helpers
│   ├── regionScope.ts          # Regional flood-scope label/normalization helpers
│   ├── botScope.ts             # Default bot channels (#bot/#bots) + scope chip labels
│   ├── meshcoreOpenPayloads.ts # Rich MeshCore Open payload detection/rendering helpers, plus reply composing
│   ├── mentionAutocomplete.ts  # "@query" detection + candidate filtering for the composer's mention popup
│   ├── textReplace.ts          # Shared message text substitution helpers
│   ├── pathHopWidthPreference.ts # LocalStorage persistence for hop-width display toggle
│   ├── richPayloadPreference.ts  # LocalStorage persistence for rich payload rendering toggle
│   ├── visualizerUtils.ts      # 3D visualizer node types, colors, particles
│   ├── visualizerSettings.ts   # LocalStorage persistence for visualizer options
│   ├── a11y.ts                 # Keyboard accessibility helper
│   ├── distanceUnits.ts        # Browser-local distance unit persistence/helpers
│   ├── lastViewedConversation.ts   # localStorage for last-viewed conversation
│   ├── contactMerge.ts            # Merge WS contact updates into list
│   ├── localLabel.ts              # Local label (text + color) in localStorage
│   ├── radioPresets.ts            # LoRa radio preset configurations
│   ├── publicChannel.ts           # Public-channel resolution helpers for routing/hash defaults
│   ├── fontScale.ts               # Browser-local relative font scale persistence/application
│   ├── theme.ts                   # Theme switching helpers
│   ├── autoFocusInput.ts          # Auto-focus input helper
│   ├── batteryDisplay.ts          # Battery level display helpers
│   ├── messageIdentity.ts         # Message identity/dedup helpers
│   ├── rawPacketInspector.ts      # Raw packet inspection helpers
│   ├── serverLoginState.ts        # Server login state helpers
│   └── statusDotPulse.ts          # Status dot pulse animation helpers
├── components/
│   ├── StatusBar.tsx
│   ├── MobileTabBar.tsx        # Phone-only bottom navigation; hidden while typing (useTextEntryActive)
│   ├── Sidebar.tsx
│   ├── ChatHeader.tsx          # Conversation header (trace, favorite, delete)
│   ├── MessageList.tsx
│   ├── MessageInput.tsx
│   ├── TapTooltipLayer.tsx     # Reveals any native `title` on tap/click, for touch screens
│   ├── NewMessageModal.tsx
│   ├── SearchView.tsx          # Full-text message search pane
│   ├── SettingsModal.tsx       # Layout shell — delegates to settings/ sections
│   ├── SecurityWarningModal.tsx # Startup warning for trusted-network / bot execution posture
│   ├── RawPacketList.tsx
│   ├── RawPacketFeedView.tsx   # Live raw packet feed + session stats drawer
│   ├── StatisticsView.tsx      # Read-only mesh network stats tool (window selector, region-scope adoption, live feed comparison)
│   ├── liveCompare/            # Live Compare page (node vs live.meshcore.ca), its Statistics section, shared source vocabulary
│   ├── RawPacketDetailModal.tsx # On-demand packet inspector dialog
│   ├── MapView.tsx
│   ├── TracePane.tsx           # Multi-hop route trace builder/results view
│   ├── VisualizerView.tsx
│   ├── PacketVisualizer3D.tsx
│   ├── PathModal.tsx
│   ├── PathRouteMap.tsx
│   ├── CrackerPanel.tsx
│   ├── BotCodeEditor.tsx
│   ├── ContactAvatar.tsx
│   ├── ContactInfoPane.tsx     # Contact detail sheet (stats, name history, paths)
│   ├── ContactStatusInfo.tsx   # Contact status info component
│   ├── ContactPathDiscoveryModal.tsx # Forward/return path discovery dialog
│   ├── ContactRoutingOverrideModal.tsx # Manual direct-route override editor
│   ├── RepeaterDashboard.tsx   # Layout shell — delegates to repeater/ panes
│   ├── RepeaterLogin.tsx       # Repeater login form (password + guest)
│   ├── RoomServerPanel.tsx     # Room-server auth gate + status banner ahead of room chat
│   ├── ServerLoginStatusBanner.tsx # Shared repeater/room login state banner
│   ├── ChannelInfoPane.tsx     # Channel detail sheet (stats, top senders)
│   ├── ChannelFloodScopeOverrideModal.tsx # Per-channel flood-scope override editor
│   ├── ChannelPathHashModeOverrideModal.tsx # Per-channel path hash mode override editor
│   ├── BulkAddChannelResultModal.tsx # Results dialog for bulk channel creation
│   ├── CommandPalette.tsx      # Command palette overlay
│   ├── DirectTraceIcon.tsx     # Shared direct-trace glyph used in header/dashboard
│   ├── NeighborsMiniMap.tsx    # Leaflet mini-map for repeater neighbor locations
│   ├── settings/
│   │   ├── settingsConstants.ts          # Settings section type, ordering, labels
│   │   ├── SettingsRadioSection.tsx      # Name, keys, advert interval, max contacts, radio preset, freq/bw/sf/cr, txPower, lat/lon, reboot, mesh discovery
│   │   ├── RadioChannelSlotsPanel.tsx    # Collapsible under Connection: the radio's channel slots as the radio reports them (refresh on demand)
│   │   ├── RadioCliConsole.tsx           # Collapsible under Connection: one-line console to the radio firmware CLI, with history; a 501 (or `config.cli_unsupported`) replaces the input with "this firmware has no CLI"
│   │   ├── SettingsLocalSection.tsx      # Browser-local settings: theme, relative font scale, local label, reopen last conversation
│   │   ├── SettingsFanoutSection.tsx     # Fanout integrations: MQTT, bots, config CRUD
│   │   ├── SettingsRadioAppSection.tsx    # Radio-App Management: tracked telemetry, contact management, blocked lists
│   │   ├── SettingsDatabaseSection.tsx   # Database: DB size, storage cleanup, auto-decrypt
│   │   ├── SettingsAboutSection.tsx     # Version, author, license, links
│   │   ├── ThemeSelector.tsx           # Color theme picker
│   │   └── BulkDeleteContactsModal.tsx # Bulk contact deletion dialog
│   ├── repeater/
│   │   ├── repeaterPaneShared.tsx        # Shared: RepeaterPane, KvRow, format helpers
│   │   ├── RepeaterTelemetryPane.tsx    # Battery, airtime, packet counts
│   │   ├── RepeaterNeighborsPane.tsx    # Neighbor table + lazy mini-map
│   │   ├── RepeaterAclPane.tsx          # Permission table
│   │   ├── RepeaterNodeInfoPane.tsx      # Repeater name, coords, clock drift
│   │   ├── RepeaterRegionsPane.tsx      # Region hierarchy / flood-allowed region names
│   │   ├── RepeaterLppTelemetryPane.tsx # CayenneLPP sensor data
│   │   ├── RepeaterOwnerInfoPane.tsx    # Owner info + guest password
│   │   ├── RepeaterTelemetryHistoryPane.tsx # Historical telemetry chart/table
│   │   ├── RepeaterActionsPane.tsx      # Send Advert, Sync Clock, Fix Forward Clock, Reboot
│   │   ├── RepeaterSettingsEditorPane.tsx # Form over the firmware's get/set settings
│   │   └── RepeaterConsolePane.tsx      # CLI console with history
│   └── ui/                     # shadcn/ui primitives
├── types/
│   └── d3-force-3d.d.ts       # Type declarations for d3-force-3d
└── test/                      # Representative frontend test suites (not an exhaustive listing)
    ├── setup.ts
    ├── fixtures/websocket_events.json
    ├── api.test.ts
    ├── appFavorites.test.tsx
    ├── appStartupHash.test.tsx
    ├── conversationPane.test.tsx
    ├── contactAvatar.test.ts
    ├── contactInfoPane.test.tsx
    ├── integration.test.ts
    ├── mapView.test.tsx
    ├── messageCache.test.ts
    ├── messageList.test.tsx
    ├── messageMetaLine.test.tsx
    ├── messageParser.test.ts
    ├── rawPacketList.test.tsx
    ├── pathUtils.test.ts
    ├── prefetch.test.ts
    ├── rawPacketDetailModal.test.tsx
    ├── rawPacketFeedView.test.tsx
    ├── rawPacketIdentity.test.ts
    ├── repeaterDashboard.test.tsx
    ├── repeaterFormatters.test.ts
    ├── repeaterLogin.test.tsx
    ├── repeaterMessageParsing.test.ts
    ├── repeaterSettingsEditor.test.tsx
    ├── roomServerPanel.test.tsx
    ├── securityWarningModal.test.tsx
    ├── localLabel.test.ts
    ├── messageInput.test.tsx
    ├── newMessageModal.test.tsx
    ├── settingsMessageRetries.test.tsx
    ├── settingsModal.test.tsx
    ├── statisticsView.test.tsx
    ├── liveCompareView.test.tsx
    ├── sidebar.test.tsx
    ├── statusBar.test.tsx
    ├── tracePane.test.tsx
    ├── unreadCounts.test.ts
    ├── urlHash.test.ts
    ├── appSearchJump.test.tsx
    ├── channelInfoKeyVisibility.test.tsx
    ├── chatHeaderKeyVisibility.test.tsx
    ├── searchView.test.tsx
    ├── useConversationActions.test.ts
    ├── useConversationMessages.test.ts
    ├── useConversationMessages.race.test.ts
    ├── useConversationNavigation.test.ts
    ├── useAppShell.test.ts
    ├── useBrowserNotifications.test.ts
    ├── useFaviconBadge.test.ts
    ├── useRepeaterDashboard.test.ts
    ├── useRememberedServerPassword.test.ts
    ├── useContactsAndChannels.test.ts
    ├── useRealtimeAppState.test.ts
    ├── useUnreadCounts.test.ts
    ├── useWebSocket.dispatch.test.ts
    ├── useWebSocket.lifecycle.test.ts
    ├── rawPacketStats.test.ts
    ├── fontScale.test.ts
    └── wsEvents.test.ts

```

## Architecture Notes

### State ownership

`App.tsx` is now a thin composition entrypoint over the hook layer. `AppShell.tsx` owns shell layout/composition:
- local label banner
- status bar
- desktop/mobile sidebar container
- `MobileTabBar` below 768px: Chats returns to the last open chat, and opens the sidebar drawer with its Tools section minimized when already there (`useChatsTab`); Tools opens the same drawer with that section expanded (`showTools`), and is current on every page without a tab of its own; leaving settings for a page goes through `handleLeaveSettingsForPage`, never `history.back()`
- search/settings surface switching
- global cracker mount/focus behavior
- new-message modal and info panes
- trusted-network `SecurityWarningModal`

High-level state is delegated to hooks:
- `useAppShell`: app-shell view state (settings section, sidebar, cracker, new-message modal)
- `useRadioControl`: radio health/config state, reconnect/reboot polling
- `useAppSettings`: settings CRUD, favorites, preferences migration
- `useContactsAndChannels`: contact/channel lists, creation, deletion
- `useConversationRouter`: URL hash → active conversation routing
- `useConversationNavigation`: search target, conversation selection reset, and info-pane state
- `useConversationActions`: send/resend/trace/path-discovery/block handlers and channel override updates
- `useConversationMessages`: conversation switch loading, embedded conversation-scoped cache, jump-target loading, pagination, dedup/update helpers, reconnect reconciliation, and pending ACK buffering
- `useUnreadCounts`: unread counters, mention tracking, recent-sort timestamps, server `last_read_ats`, and `first_unread_ids` (the unread-divider anchor)
- `useRealtimeAppState`: typed WS event application, reconnect recovery, cache/unread coordination
- `useRepeaterDashboard`: repeater dashboard state (login, pane data/retries, console, actions)

`App.tsx` intentionally still does the final `AppShell` prop assembly. That composition layer is considered acceptable here because it keeps the shell contract visible in one place and avoids a prop-bundling hook with little original logic.

**The overheard packet stream is the one piece of app state that deliberately does not live in React.** It is held in `stores/rawPacketStore.ts` and read through `useSyncExternalStore`, because it updates several times a second with every packet the node hears — far more often than anything else — and only four surfaces consume it (`MapView`, `VisualizerView`, `RawPacketFeedView`, `CrackerPanel`). Held in `App` state it re-rendered the entire tree, including `MessageList`, which is neither memoized nor cheap on a long history.

That gives the store a load-bearing invariant: **no ancestor of `MessageList` may call `useRawPackets()` / `useRawPacketStatsSession()`.** Nothing about the prop signatures enforces it — an innocuous-looking subscription added to `App`, `AppShell`, or `ConversationPane` silently restores the original slowdown. `src/test/appPacketIsolation.test.tsx` pins it by mounting the real ancestor chain and asserting `MessageList` does not re-render when packets arrive; it carries a negative control so the assertion cannot pass vacuously. Reach for packets in a new view by subscribing in that view, never by lifting them up.

`ConversationPane.tsx` owns the main active-conversation surface branching:
- empty state
- map view
- visualizer
- raw packet feed
- trace view
- repeater dashboard
- room-server auth/status gate before room chat
- normal chat chrome (`ChatHeader` + `MessageList` + `MessageInput`)

### Historical decrypt sweeps

- **Buttons:** Settings → Database sweeps every known channel key and extra identity (`api.decryptHistoricalAllChannels`); `IdentitiesView` sweeps one identity; `ChannelInfoPane` and `ContactInfoPane` sweep one conversation (`api.decryptHistoricalPackets`). The contact one sends only the public key — the private key stays on the server.
- **Progress** lives in `stores/decryptProgressStore.ts` and renders through `DecryptProgressPanel` (full in settings, `compact` in the panes). Each mount of the settings section primes the store from `GET /packets/decrypt/status`, so a reload or a second tab picks up a sweep already running.
- `selectSweepForKey` decides what a pane shows: a *running* sweep appears everywhere (it may still find that conversation's messages), a *finished* one only where it actually recovered something.
- **Recovered messages** carry `Message.recovered_at` and are badged `Recovered` in the meta line. They arrive over the socket like any message but with an old `received_at`, which is why `recordMessageEvent` uses `advanceLastMessageTime` — taking those timestamps literally would drag every swept conversation to the bottom of the sidebar.

### Initial load + realtime

- Initial data: REST fetches (`api.ts`) for config/settings/channels/contacts/unreads.
- WebSocket: realtime deltas/events.
- On reconnect, the app refetches channels and contacts, refreshes unread counts, and reconciles the active conversation to recover disconnect-window drift.
- On WS connect, backend sends `health` only; contacts/channels still come from REST.

### New Message modal

`NewMessageModal` resets form state on close. The component instance persists across open/close cycles for smooth animations.

### Message behavior

- Outgoing sends are added to UI after the send API returns (not pre-send optimistic insertion), then persisted server-side.
- Backend also emits WS `message` for outgoing sends so other clients stay in sync.
- ACK/repeat updates arrive as `message_acked` events; outgoing send progress arrives separately as `message_status`, and a removed message as `message_deleted`. Progress and delivery are kept apart because they are different facts — a send can exhaust its attempts without an ACK, and an ACK can land after the attempts are done.
- Outgoing channel messages show a 30-second resend control; resend calls `POST /api/messages/channel/{message_id}/resend`.
- **Emoji reactions (MCO Advanced compatible):** `Message.reactions` (`{emoji: count}`) renders as chips under the bubble; clicking a chip re-sends that emoji. The message-actions dialog opens with the shared `EmojiPickerPanel` (`components/EmojiPickerPanel.tsx`: quick row plus the full categorized grid) — only emojis from `REACTION_EMOJI_CATEGORIES` (`utils/meshcoreOpenPayloads.ts`, the wire-index table) are offered, because the wire encodes a table index, not the emoji itself. Reacting calls `POST /api/messages/{id}/react`; updates arrive as `message_reaction` events (`receiveMessageReactions`) — reaction payload rows themselves never reach the frontend, the backend hides them. In 1:1 DMs only received messages are reactable (`canReactToMessage`): the peer matches incoming reactions against its own outgoing messages, so reacting to your own bubble could never land (rooms and channels allow all messages).
- **Reply:** "Reply" in the message-actions dialog produces a `ReplyContext` (`types.ts`) — the target's resolved sender name plus a media-aware, byte-capped quote (`replyQuoteSource`/`buildReplyQuote` in `MessageList.tsx`/`utils/meshcoreOpenPayloads.ts`) — held by `ConversationPane` and shown as a banner above `MessageInput`. Sending composes the meshcore-open reply wire form `"@[Name] >quote\nbody"` (`formatReplyText`); the composer's byte counter and MCMP estimate size that composed text, not just the draft. Receiving unwraps the same form (`parseReplyEnvelope` in `MessageList.tsx`, which requires the `>quote\n` line — a bare leading mention with no quote renders as ordinary highlighted mention text instead) and renders a quote banner above the actual body, which is itself sniffed for media/rich payloads so a reply to a photo or GIF still renders as that photo or GIF. Replying to one of our own messages embeds our own radio name, not "You" — that string means nothing on the wire to anyone else.
- **@ mention autocomplete:** typing `@` in `MessageInput` opens a popup of matching contact names (`ConversationPane` derives the candidate list from `contacts`; `utils/mentionAutocomplete.ts` finds the active `@query` and filters candidates). Arrow keys/Enter/Tab/Escape drive it like a normal combobox; selecting inserts the wire mention form `@[Name] `. This is the same `@[Name]` format `messageContainsMention` (`utils/messageParser.ts`) and the click-to-mention sender name (`useConversationActions.handleSenderClick`) already used — the popup is a faster way to type it, not a new format.
- Conversation-scoped message caching now lives inside `useConversationMessages.ts` rather than a standalone `messageCache.ts` module. If you touch message timeline restore/dedup/reconnect behavior, start there.
- `contact_resolved` is a real-time identity migration event, not just a contact-list update. Changes in that area need to consider active conversation state, cached messages, unread state keys, and reconnect reconciliation together.

### Visualizer behavior

- `VisualizerView.tsx` hosts `PacketVisualizer3D.tsx` (desktop split-pane and mobile tabs).
- `PacketVisualizer3D.tsx` is now a thin composition shell over visualizer-specific hooks/components in `components/visualizer/`.
- `PacketVisualizer3D` uses persistent Three.js geometries for links/highlights/particles and updates typed-array buffers in-place per frame.
- Packet repeat aggregation keys prefer decoder `messageHash` (path-insensitive), with hash fallback for malformed packets.
- Raw-packet decoding in `RawPacketList.tsx` and `visualizerUtils.ts` relies on the multibyte-aware decoder fork; keep frontend packet parsing aligned with backend `path_utils.py`.
- Raw packet events carry both:
  - `id`: backend storage row identity (payload-level dedup)
  - `observation_id`: realtime per-arrival identity (session fidelity)
- Packet feed/visualizer render keys and dedup logic should use `observation_id` (fallback to `id` only for older payloads).
- The dedicated raw packet feed view now includes a frontend-only stats drawer. It tracks a separate lightweight per-observation session history for charts/rankings, so its windows are not limited by the visible packet list cap. Coverage messaging should stay honest when detailed in-memory stats history has been trimmed or the selected window predates the current browser session.

### Virtualization (`MessageList`)

The message list is windowed with `@tanstack/react-virtual`; only the visible rows are mounted, so render cost no longer scales with conversation length. Three details are load-bearing and easy to break:

- **`scrollMargin`** is measured from the virtual spacer's offset within the scroll container, because the container carries `p-4` and can show an "older messages" banner above the rows. Without it every `scrollToIndex` with `start`/`center` lands 16–48px high, and the error shifts as the banner appears during pagination. Rows must subtract it back out in their `translateY`.
- **The bottom-pin is deferred and re-asserted** across a bounded run of frames rather than performed once, because row heights start as estimates and a single `scrollToIndex` gets undone as they converge (completely so under StrictMode's double-invoked effects). It is cancelled by a pending `targetMessageId` and by any deliberate scroll gesture.
- **`getItemKey` returns a string sentinel** for indices past the end of a shrunken list; a bare index would collide with the numeric message-id keyspace and poison the measurement cache.

jsdom has no layout engine, so none of this is observable from the vitest suite — it needs a real browser.

### Message meta line (`MessageList`)

Every message carries one small row under its text — time, hop badge, region, send status, attempt counter, compression badge, and the `⋯` actions button. It **replaced** the old inline time/`✓` markers and the badges that used to sit in the sender header; there is deliberately only one place these facts live, so a message does not report the same thing twice in two type sizes.

- Send status derives `delivered` from `acked > 0` **before** looking at `send_state`, so a late ACK on a `failed` message shows as delivered. `send_state: null` on an outgoing message means "stored before send tracking existed" and renders `?` — the pre-existing display for an unechoed message — not a false `✓`.
- The attempt counter appears only once `send_attempts > 1`. "1 of 3" on every message would be noise.
- The compression badge names the codec (`mcmp2`, `mcmp3`, `mcotxt`); the scheme itself is picked per conversation in the chat header's Conversation features dialog, where `mcmp_version` 4 means MCOtxt.
- The compression percentage is computed from `payload_bytes` (the compressed-text segment) to match MCO Advanced. `wire_bytes` — the true on-air size, which for v3 can *exceed* v2's for the same text — goes in the tooltip only. Do not swap them: the badge is the cross-client-comparable number, the tooltip is the honest airtime.
- Actions are a **centred dialog**, not an inline popover: the list is virtualized, so anything anchored inside a row gets clipped by the scroll container. Right-click on the bubble opens the same dialog for the desktop habit; the `⋯` button covers touch and keyboard.
- Cancel is offered only while `send_state === 'sending'`. Delete is always offered and cancels as a side effect — otherwise we would keep transmitting a message the user just removed.
- A channel retry always goes out under a fresh timestamp (a byte-perfect one is only legal inside the 30s dedup window); a DM retry always reuses its timestamp, which is what makes it a retry rather than a second message.
- The whole row is suppressed per-action by the host: `MessageList` shows the `⋯` button only when at least one of `onRetryMessage`/`onCancelMessage`/`onDeleteMessage`/`onReactToMessage`/`onReplyMessage` is wired, so a read-only embedding stays read-only.
- **Every glyph and number in the row carries a `title` that says what it *is*, not what clicking it does.** The row is a dense line of single characters and bare fractions — `⊘`, `(d/2/3)`, `2/3`, `✓✓3` — none of which are guessable, so a tooltip that only advertises the click ("View message path") is not enough. Tooltips are generated by helpers next to the component (`timestampTitle`, `hopCountTitle`, `sendStatusTitle`, `attemptsTitle`, `compressionTitle`) rather than inlined, so the wording stays in one place and stays tested. Keep `aria-label` equal to the `title` so a screen reader gets the same sentence.
  - The wording is conversation-aware where the same glyph means different things: a channel message is confirmed by **repeater echoes**, a direct one by an **acknowledgement from the recipient**, so `✓✓3` and `?` must not name the wrong mechanism. Likewise the hop badge reads "Arrived over 2 hops" on an incoming message and "Echoed back over 2 hops" on our own.
  - The tick pair (`✓` sent / `✓✓` delivered, the WhatsApp convention, matching MCO Advanced's `done` vs `done_all` icons) is **relative** — one tick only means "not delivered yet" if you know a double tick exists. So both tooltips name their own tick count ("Sent (one tick) …", "Delivered (two ticks) …") rather than assuming the reader has seen the other mark. Note this reassigned the meaning of a single `✓`, which before this feature meant *delivered*; the tooltips are what keep that from being a silent trap.

### Composer options tray (`MessageInput`)

Emoji, GIF, photo and voice sit behind one `+` so the resting composer is a single button and the text field gets the width. The emoji button opens the shared `EmojiPickerPanel` (the MCO Advanced reaction table: quick row first, full categorized grid behind the `⋯`) in a popover, inserting at the caret — the same panel the message-actions dialog uses for reactions, so composing and reacting offer the same emojis in the same order.

The **GIF** button (a text-labelled "GIF" slot right after emoji) opens `GifPickerPanel`, a port of meshcore-open's `gif_picker.dart`: Giphy trending on open, search on Enter, 25 results rated G, using the same public beta API key meshcore-open ships. It is shown only while "Render MeshCore Open GIFs & Reactions" (`RichPayloadContext`) is on, because both the picker and the preview reach Giphy and expose the browser's IP — the same opt-in that already gates rendering received GIFs. Picking a GIF puts meshcore-open's `g:<id>` payload in the draft; as in meshcore-open, a draft that is exactly a GIF payload (`parseGif`) shows the GIF with a remove button in place of the textarea, and Send/Enter sends it through the ordinary text path, so a GIF sent while replying goes out in the reply wire form `"@[Name] >quote\ng:<id>"`. The search box is not a nested `<form>` (invalid inside the composer's): its Enter handler must `preventDefault` so it searches rather than submitting the draft.

Three things about the tray are load-bearing:

- **The file input stays mounted while the tray is collapsed.** The tray closes the moment a file is picked, so an input that unmounted with it would drop the `change` event the OS dialog is about to deliver.
- **The tray is skipped entirely when `voiceConversation` is absent**, leaving the emoji button in the row on its own. Hiding a lone button behind a second tap buys nothing.
- **There is exactly ONE mic button, in a row slot whose position does not change when recording starts.** This is load-bearing, not tidiness: `startVoice` takes an explicit `setPointerCapture`, and disconnecting the element a pointer is captured to releases the capture. On touch that loses the `pointerup` which stops the recording, leaving the 10 s cap as the only terminator — or a `pointercancel` that discards the take outright. The composer row is therefore a flat list of individually-gated slots rather than a `recording ? … : …` fork around the buttons, so React reconciles the mic by index and keeps its DOM node across the state flip. **Never** move the mic inside a conditional that unmounts it mid-gesture, and never put it in a floating popover, which the recording UI would unmount when it replaces the row.
- Pressing the mic enters `arming` before `recording`: `startVoice` awaits `getUserMedia`, which is hundreds of milliseconds on a phone plus a permission prompt on first use. The status bar shows "Starting microphone..." for that window — deliberately without the red dot, clock or level meter, which would claim a recording that has not begun.
- The 10 s cap is stored in a ref and cleared in `finishVoice`. Left running, the timer from a released recording fires part-way through the *next* one and truncates it.
- The mic carries `touch-action: none` (no scroll steal), `select-none` + `-webkit-touch-callout: none` and an `onContextMenu` preventDefault, because a long press on a button otherwise raises the native callout or starts a selection and fights the gesture.
- None of this is observable from vitest (jsdom has no pointer capture) or the preview (no microphone). What the suite *can* pin is the element identity across the recording flip, the arming state, the cleared cap, re-entry, and the context-menu guard — and it does. Real-device testing is still required for the gesture itself.

The tray collapses after an emoji is inserted, after a photo is chosen, after a send, and when the conversation changes — a tray left open in one conversation should not greet you in the next.

### Radio settings behavior

- `SettingsRadioSection.tsx` surfaces `path_hash_mode` only when `config.path_hash_mode_supported` is true.
- `SettingsRadioSection.tsx` also exposes `multi_acks_enabled` as a checkbox for the radio's extra direct-ACK transmission behavior.
- `max_message_retries` (1–10) sits next to `auto_resend_channel`, its closest sibling. It is saved **on blur, not per keystroke**: the field stays free-text while typing so `""` and `"1"` are both reachable, and only a clamped legal value is sent. An empty or unparseable entry snaps back to the stored value and saves nothing. Note this whole section is gated on a live radio config (pre-existing, and true of every app setting that lives here), so the field is unreachable while disconnected.
- The "Repeat Mesh Packets" checkbox appears only when `config.repeat_supported` is true, and is validated against `config.allowed_repeat_freqs` using the frequency currently in the form (not the saved one) — firmware only relays on the shared off-grid frequencies, so the toggle warns before a save the radio would reject.
- Advert-location control is intentionally only `off` vs `include node location`. Companion-radio firmware does not reliably distinguish saved coordinates from live GPS in this path.
- The advert action is mode-aware: the radio settings section exposes both flood and zero-hop manual advert buttons, both routed through the same `onAdvertise(mode)` seam.
- Mesh discovery in the radio section is limited to node classes that currently answer discovery control-data requests in firmware: repeaters and sensors.
- Frontend `path_len` fields are hop counts, not raw byte lengths; multibyte path rendering must use the accompanying metadata before splitting hop identifiers.

## WebSocket (`useWebSocket.ts`)

- Auto reconnect (3s) with cleanup guard on unmount.
- Heartbeat ping every 30s.
- Incoming JSON is parsed through `wsEvents.ts`, which validates the top-level envelope and known event type strings, then casts payloads at the handler boundary. It does not schema-validate per-event payload shapes.
- Event handlers: `health`, `message`, `contact`, `contact_resolved`, `channel`, `raw_packet`, `message_acked`, `message_status`, `message_deleted`, `message_reaction`, `contact_deleted`, `channel_deleted`, `decrypt_progress`, `data_changed`, `error`, `success`, `pong` (ignored).
- `data_changed` (sent after the AI assistant changes something, e.g. marks everything read) makes `useRealtimeAppState` refetch unreads, channels, contacts, app settings, radio config and the open conversation, debounced 400 ms so a turn of several changes refetches once.
- `decrypt_progress` goes straight into `stores/decryptProgressStore.ts` (like `bot_log`), because a sweep ticks several times a second and only the two panels that show it should re-render. The handler on top of that exists for one thing: refreshing unread counts when a sweep finishes.
- For `raw_packet` events, use `observation_id` as event identity; `id` is a storage reference and may repeat.

## URL Hash Navigation (`utils/urlHash.ts`)

Supported routes:
- `#raw`
- `#map`
- `#map/focus/{pubkey_or_prefix}`
- `#visualizer`
- `#search`
- `#trace`
- `#statistics`
- `#live-compare`
- `#owner-outreach`
- `#identities`
- `#node-stats/{publicKey}`
- `#node-stats/{publicKey}/{label}`
- `#settings/{section}`
- `#channel/{channelKey}`
- `#channel/{channelKey}/{label}`
- `#contact/{publicKey}`
- `#contact/{publicKey}/{label}`

Where `{section}` is one of `radio`, `local`, `https`, `radio-app`, `virtual-node`, `fanout`, `live-feed`, `database`, or `about`.

Legacy name-based channel/contact hashes are still accepted for compatibility, and the
pre-move `#settings/statistics` hash redirects to the `#statistics` tool.

## Conversation State Keys (`utils/conversationState.ts`)

`getStateKey(type, id)` produces:
- channels: `channel-{channelKey}`
- contacts: `contact-{publicKey}`

Use full contact public key here (not 12-char prefix).

`conversationState.ts` keeps an in-memory cache and localStorage helpers used for migration/compatibility.
Canonical persistence for unread and sort metadata is server-side (`app_settings` + read-state endpoints).

## Utilities

### `utils/pubkey.ts`

Current public export:
- `getContactDisplayName(name, pubkey)`

It falls back to a 12-char prefix when `name` is missing.

### `utils/pathUtils.ts`

Distance/validation helpers used by path + map UI.

### `utils/botScope.ts`

The channels a bot listens to by default — `#bot` and `#bots`, plus DMs — and
the labelling that makes a bot's scope readable. Hashtag keys are derived from
the name (identical on every node), so the default names channels this node may
not have joined; `scopeChannelLabel` prefers the joined channel's name, falls
back to the well-known bot-channel name, then a truncated key, and
`isUnjoinedChannel` drives the "not joined" hint in the bot editor. `DEFAULT_BOT_CHANNELS`
mirrors `BOT_CHANNEL_KEYS` in `app/channel_constants.py` — a test pins the two together.

### `utils/mediaTransfer.ts`

Waiting for an `IE4:`/`VE3:` transfer that arrives fragment by fragment.

Both fetches used to poll a fixed number of times — 40 for a picture, 20 for a
voice note — putting the ceiling at 30 and 15 seconds. Over the `rmt1:` text
transport one image fragment is *two* messages about a second apart, so a
20-fragment picture needs minutes: the poll gave up while fragments were still
arriving and reported a working transfer as unavailable.

`awaitMediaTransfer` waits on **progress** rather than a deadline. Fragments
arriving reset the clock; only silence ends it, after
`MEDIA_STALL_TIMEOUT_MS[transport]` (raw 8 s, text 25 s — a quiet stretch that is
normal over text is a dead transfer over raw). Only a *rising* count counts as
activity: treating any poll as activity is how a stall detector fails open. A
stall resolves rather than throwing, because a half-arrived transfer is something
to show and offer to retry, not an error. `now`/`sleep` are injectable so the loop
is tested without timers.

`ImageMessage`/`VoiceMessage` render the result as a distinct **`partial`** state —
"5 of 14 parts missing — tap to retry", not "Unavailable". Retrying re-`POST`s the
fetch, and the server asks the sender only for `missing_indices`, so what already
arrived is kept and the retry costs two messages per missing fragment.

## Types and Contracts (`types.ts`)

`AppSettings` currently includes:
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

Note: MQTT, bot, and community MQTT settings were migrated to the `fanout_configs` table (managed via `/api/fanout`). They are no longer part of `AppSettings`.

`HealthStatus` includes `fanout_statuses: Record<string, FanoutStatusEntry>` mapping config IDs to `{name, type, status}`. Also includes `bots_disabled: boolean`.

`FanoutConfig` represents a single fanout integration: `{id, type, name, enabled, config, scope, sort_order, created_at}`.

`RawPacket.decrypted_info` includes `channel_key` and `contact_key` for MQTT topic routing.

`UnreadCounts` includes `counts`, `mentions`, `last_message_times`, `last_read_ats`, and `first_unread_ids`.

The unread divider is anchored to `first_unread_ids` — the id of the oldest unread message per conversation — not to a timestamp. `MessageList` locates it with `findIndex(msg.id === unreadMarkerMessageId)`, which returns `-1` when that message is not in the loaded window; that is the signal to offer "Jump to unread" (routed through the `targetMessageId`/`getMessagesAround` path) rather than render a divider. Locating by timestamp instead would return index 0 whenever the boundary sits further back than the loaded window, silently placing the divider on the wrong message.

Counts are incremented live over WebSocket while `first_unread_ids` only arrives with a full `/read-state/unreads` fetch, so `useUnreadCounts.incrementUnread` seeds the boundary itself on the read→unread transition. A channel going unread while the app is open would otherwise have a count but no boundary, and no divider at all.

## Contact Info Pane

Clicking a contact's avatar in `ChatHeader` or `MessageList` opens a `ContactInfoPane` sheet (right drawer) showing comprehensive contact details fetched from `GET /api/contacts/analytics` using either `?public_key=...` or `?name=...`:

- Header: avatar, name, public key, type badge, on-radio badge
- Info grid: last seen, first heard, last contacted, distance, hops
- GPS location (clickable → map)
- On-demand LPP telemetry: "Request" button fetches `POST /contacts/{key}/telemetry`, displays sensor readings via `LppSensorRow`, optional GPS mini-map (Leaflet), and history chart (Recharts). Opt-in tracking toggle uses `POST /settings/tracked-telemetry-contacts/toggle`.
- Favorite toggle
- Name history ("Also Known As") — shown only when the contact has used multiple names
- Message stats: DM count, channel message count
- Most active rooms (clickable → navigate to channel)
- Route details from the canonical backend surface (`effective_route`, `effective_route_source`, `direct_route`, `route_override`)
- Advert observation rate
- Clock drift (`analytics.clock_drift`, hidden when never measured) — see "Clock drift surfaces" below; its `History` link and the pane's `View node stats` row both open the node stats page
- Nearest repeaters (resolved from first-hop path prefixes)
- Recent advert paths (informational only; not part of DM route selection)

State: `useConversationNavigation` controls open/close via `infoPaneContactKey`. Live contact data from WebSocket updates is preferred over the initial detail snapshot.

## Channel Info Pane

Clicking a channel name in `ChatHeader` opens a `ChannelInfoPane` sheet (right drawer) showing channel details fetched from `GET /api/channels/{key}/detail`:

- Header: channel name, key (clickable copy), type badge (hashtag/private key), on-radio badge
- Favorite toggle
- Message activity: time-windowed counts (1h, 24h, 48h, 7d, all time) + unique senders
- First message date
- Top senders in last 24h (name + count)

State: `useConversationNavigation` controls open/close via `infoPaneChannelKey`. Live channel data from the `channels` array is preferred over the initial detail snapshot.

## Repeater Dashboard

For repeater contacts (`type=2`), `ConversationPane.tsx` renders `RepeaterDashboard` instead of the normal chat UI (ChatHeader + MessageList + MessageInput).

**Login**: `RepeaterLogin` component — password or guest login via `POST /api/contacts/{key}/repeater/login`. The frontend sends exactly one request; the backend internally escalates a timed-out login to one flood retry (see `app/AGENTS.md` § "Server login route escalation"), so a single call may take up to two response windows. Do not add a client-side login retry loop on top — a `LOGIN_FAILED` result means the password was refused, not that the route needs another attempt.

**Dashboard panes** (after login): Telemetry, Node Info, Neighbors, ACL, Regions, Owner Info — each fetched via granular `POST /api/contacts/{key}/repeater/{pane}` endpoints. The Regions pane prefers the admin CLI hierarchy and falls back to the guest anon flood-allowed names, so its payload carries a `source` of `cli` or `anon`. Panes retry up to 3 times client-side. `Neighbors` depends on the smaller `node-info` fetch for repeater GPS. "Load All" fetches all panes serially (parallel would queue behind the radio lock) and finishes with a settings read of whatever the panes did not already cover.

There is deliberately **no read-only Radio Settings pane**: radio tuple, TX power, airtime factor, duty cycle, repeat mode, flood hops and both advert intervals are shown — and edited — in the settings editor, so the dashboard has one place per value rather than a display copy that can disagree with the form. Firmware version stays in Owner Info, which reads it from the guest-accessible binary request rather than the admin-only `ver`. The `radio-settings` and `advert-intervals` endpoints still exist server-side for API consumers; the UI does not call them.

**Actions pane**: Send Advert and Reboot send CLI commands via `POST /api/contacts/{key}/command`. Sync Clock calls `POST /api/contacts/{key}/repeater/sync-clock` (the *server's* clock, with the firmware's reply shown in the console); Fix Forward Clock (two-click confirm) calls `POST .../repeater/fix-clock` — `clkreboot` then re-sync, for a repeater whose clock is ahead — passing the last password typed into the login form so the backend can re-login after the reboot if needed. Both responses carry `host_clock` (`HostClockStatus`); the pane shows its message and disables both buttons while the server's own clock is untrusted. The telemetry-history pane and Settings → Radio-App Management carry the per-repeater "auto-fix" checkbox (`clock_autofix_repeaters`), shown only while clock sync is on.

**Settings editor pane**: A form over the repeater's own `get`/`set` CLI, so no setting needs a typed command. The field list comes from the server catalog (`GET /api/contacts/repeater/settings-schema`, fetched once per browser session and shared by every dashboard), values from `POST .../repeater/settings` and writes from `POST .../repeater/settings/apply`. Rules that matter:

- **Read by group, not all at once.** Each setting is one CLI round trip holding the radio lock, so groups are collapsed and read on demand; "Read All" (and the header's "Load All") reads the whole catalog, which is a long hold. Do not auto-read on expand — expanding is free, reading is not. A group opens itself once it *has* values, so a read is never followed by a second click to see it.
- **A whole-catalog read is chunked client-side** (`planSettingsReads` in the hook): the catalog's readable keys, minus `excludeKeys`, go out as `{ keys }` requests of `SETTINGS_READ_CHUNK_SIZE` (5) each, in order. One request per setting-round-trip × fifty settings outlives the 60-second timeout of Home Assistant ingress / nginx and comes back as a 504, so never issue the whole catalog as one request. Chunks fill the editor as they land; the loop stops after the first chunk in which nothing at all answered (a guest session), since every further chunk would cost the same silence. A `{ group }` or `{ keys }` read is sent as-is.
- **A value shown in two places is read once.** Node Info shows name/lat/lon and Owner Info shows the owner note and guest password; the editor has fields for all five. Those pane endpoints return the same replies as `settings` entries, which `refreshPane` merges into `settingsValues`, and "Load All" passes the keys they covered as `excludeKeys` to the settings read. The other way round, `fetchSettings`/`applySettings` copy confirmed values onto a pane that already has data (`mirrorSettingsIntoPanes`; a never-fetched pane is left alone rather than shown half-filled). The mapping lives in `PANE_SETTING_FIELDS` in the hook and must match what the backend endpoints emit.
- **Only dirty fields are written**, one `set` per field, behind a two-click confirm (`useArmedAction`, shared with the Actions pane). A field whose write did not come back `ok` keeps its previous value and stays dirty, so a retry re-sends exactly the ones that failed.
- **Status drives the field, not a firmware version check.** `unsupported` (the firmware answered `??`, `unknown config` or `Error: unsupported` — a key this build or this board does not have) locks the field; `no_reply` across the board sets `cli_responsive: false`, which is what a guest session looks like and is shown as "log in as admin". The Bridge group and the FEM gain switches lock themselves this way on most hardware; that is expected, not a bug.
- **The command shown beside a field is `command_hint`, not `set ${cli_key}`.** The admin password is a bare `password` command and the Device Info group is read-only `get`s, so the hint comes from the catalog rather than being assembled here.
- Password fields are masked, and the backend redacts them from the apply result — which is also what gets mirrored into the console history, so every write is visible there alongside typed commands.

**Console pane**: Full CLI access via the same command endpoint. History is ephemeral (not persisted to DB).

All state is managed by `useRepeaterDashboard` hook. State resets on conversation change.

## Room Server Panel

For room contacts (`type=3`), `ConversationPane.tsx` keeps the normal chat surface but inserts `RoomServerPanel` above it. That panel handles room-server login/status messaging and gates room chat behind the room-authenticated state when required.

`ServerLoginStatusBanner` is shared between repeater and room login surfaces for inline status/error display.

**Auto-open + sync:** on open, the panel fetches `api.getRoomPoll`; if a credential is stored server-side (`has_stored_credential`, which includes a guest `""` credential — checked as such, never by truthiness) it auto-logs-in with `api.roomLogin(key, { useStoredCredential: true })` and skips the password form, falling back to the form on failure. The authenticated view has a "Keep this room synced" toggle + interval that drives `api.setRoomPoll`; enabling it stores the current session's credential (`credential_action: 'set'`, `credential` may be `""` for guest) so the backend poller can log in unattended. The plaintext credential is never sent back to the client — the status payload carries booleans only.

## Message Search Pane

The `SearchView` component (`components/SearchView.tsx`) provides full-text search across all DMs and channel messages. Key behaviors:

- **State**: `targetMessageId` is shared between `useConversationNavigation` and `useConversationMessages`. When a search result is clicked, `handleNavigateToMessage` sets the target ID and switches to the target conversation.
- **Same-conversation clear**: when `targetMessageId` is cleared after the target is reached, the hook preserves the around-loaded mid-history view instead of replacing it with the latest page.
- **Persistence**: `SearchView` stays mounted after first open using the same `hidden` class pattern as `CrackerPanel`, preserving search state when navigating to results.
- **Jump-to-message**: `useConversationMessages` handles optional `targetMessageId` by calling `api.getMessagesAround()` instead of the normal latest-page fetch, loading context around the target message. `MessageList` resolves the target to an index and calls `virtualizer.scrollToIndex(...)`, then applies a `message-highlight` CSS animation. A pending target suppresses the bottom-pin (see Virtualization below), since the around-load clears the list first and would otherwise be yanked to the newest message.
- **Bidirectional pagination**: After jumping mid-history, `hasNewerMessages` enables forward pagination via `fetchNewerMessages`. The scroll-to-bottom button calls `jumpToBottom` (re-fetches latest page) instead of just scrolling.
- **WS message suppression**: When `hasNewerMessages` is true, incoming WS messages for the active conversation are not added to the message list (the user is viewing historical context, not the latest page).

## Web Push Notifications

Web Push allows notifications even when the browser tab is closed. Requires HTTPS (self-signed OK).

- **Service worker**: `frontend/public/sw.js` handles `push` events (show notification) and `notificationclick` (focus/open tab, navigate via `url_hash`). Registered in `main.tsx` on secure contexts only.
- **`usePushSubscription` hook**: manages the full subscription lifecycle — subscribe (register SW → `PushManager.subscribe()` → POST to backend), unsubscribe, global push-conversation toggles, device listing, and deletion.
- **ChatHeader integration**: `BellRing` icon (amber when active) appears next to the existing desktop notification `Bell` on secure contexts. First click subscribes the browser and enables push for that conversation; subsequent clicks toggle the conversation on/off.
- **Settings > Local**: `PushDeviceManagement` component shows subscription status, lists all registered devices with test/delete buttons. Uses `usePushSubscription` hook directly.
- Auto-generates device labels from User-Agent (e.g., "Chrome on macOS").
- `PushSubscriptionInfo` type in `types.ts`; API methods in `api.ts`.

## Styling

Never use `<datalist>`: Android's WebView (the Home Assistant app) draws it see-through and in the wrong place. Use `components/ui/suggest-input.tsx`.

UI styling is mostly utility-class driven (Tailwind-style classes in JSX) plus shared globals in `index.css` and `styles.css`.
Do not rely on old class-only layout assumptions.

### Canonical style reference

`SettingsLocalSection.tsx` contains a **ThemePreview** component with a collapsible "Canonical style reference" section. This is the authoritative catalog of text sizes, button variants, badge patterns, and interactive elements used throughout the app. **When adding or modifying UI, match the patterns shown there rather than inventing new ones.**

Key conventions documented in the reference:

- **Text sizes** use `rem`-based Tailwind values so they scale with the user's font-size slider. Do not use hard-locked `px` values (e.g., `text-[10px]`). The canonical sizes are `text-[0.625rem]` (10px), `text-[0.6875rem]` (11px), `text-[0.8125rem]` (13px), plus standard Tailwind `text-xs`/`text-sm`/`text-base`/`text-lg`/`text-xl`.
- **Group titles** (sub-section headings within settings tabs) use `<h3 className="text-base font-semibold tracking-tight">`. These separate major groups like "Connection", "Identity", "MQTT Broker". When a group contains named sub-items (e.g. "Contact Management" → "Blocked Contacts", "Bulk Delete"), use `<h4 className="text-sm font-semibold">` for the children and nest them inside the parent group's `div` instead of separating with `<Separator />`.
- **Helper / description text** uses `text-[0.8125rem] text-muted-foreground` (13px). This is for explanatory paragraphs under inputs or sections — not for metadata, timestamps, or alert text which stay at `text-xs`.
- **Metadata labels** use `text-[0.625rem] uppercase tracking-wider text-muted-foreground font-medium` for compact category tags like "Push-enabled conversations" or "Registered Devices".
- **Buttons** use the shadcn `<Button>` component. Semantic color overrides (danger, warning, success) use `variant="outline"` with `className="border-{color}/50 text-{color} hover:bg-{color}/10"`.
- **Badges/tags** use `text-[0.625rem] uppercase tracking-wider px-1.5 py-0.5 rounded` with `bg-muted` (neutral) or `bg-primary/10` (active).
- **Clickable text** (copy-to-clipboard, navigational links) uses `role="button" tabIndex={0}` with `cursor-pointer hover:text-primary transition-colors`.

### Statistics time window

One `WindowSelector` at the top of `StatisticsView.tsx` drives every bounded panel; there is deliberately no per-chart selector. The keys and their labels live in `STATS_WINDOWS` in `types.ts` (`1h`/`1d`/`1w`/`1M`/`3M`/`1y`/`all`) and are sent as `?window=`.

- Headings and empty states read from `stats.window` (`shownWindow`), **not** from the pending selection — the previous snapshot stays rendered while a wider window loads, and a heading that changes before its numbers do is a lie.
- Do not name the state `window` inside a component; it shadows the global. The prop on `RegionScopeStatsPanel` is `windowKey` for the same reason.
- Chart x-axis labels follow `bucket_seconds` (`bucketLabeller`): clock time under an hour, date + time under a day, bare date above it.
- The activity table's extra column only appears for windows wider than `1w` — narrower ones are already among the fixed 1h/24h/7d columns.
- When the backend sets `truncated`, say so next to the number. The figure is the most recent slice of the window, not the whole of it.

### Clock drift surfaces

Two surfaces read the same measurement — the timestamp inside each advert, compared against the server clock. All formatting, colour, and wording rules live in `utils/clockDrift.ts`; the thresholds mirror `app/clock_drift.py`, so change them there first.

**Contact info pane** (`ClockDriftSection` in `ContactInfoPane.tsx`) sits above telemetry on purpose: drift needs no request and no login, so it is already known when the pane opens. It leads with the offset, then one plain-language `driftDiagnosis()` line, because the number alone does not say what to do — a steady offset is one resync, a moving one is the node. `Details` reveals range/spread/mean, sample counts, and the caveat text.

**Statistics** (`RepeaterClockDriftPanel` in `StatisticsView.tsx`) renders `stats.repeater_clock_drift`: summary tiles, a signed distribution histogram, "Furthest off", "Clocks still moving", "Clock never set", and a mesh-wide drift chart. Repeater names are clickable and call `onOpenNodeStats` — you are in a drift ranking, so a click belongs on that node's drift detail, not a general contact drawer.

**Node stats page** (`ClockDriftStats` in `components/nodeStats/`) is the full history: a banded series, step changes, a hop breakdown, and this node's distribution. Reached from the pane's `History` link or its `View node stats` row. See § "Node stats page" below.

Presentation rules that exist for a reason:

- **Inside the ±1m band, direction is noise**, so `formatDrift` prints `in sync (-3s)` rather than "3s behind". Mesh airtime makes every healthy node read slightly negative; dressing that up as a finding trains the reader to ignore the panel.
- **A flat series gets a sentence, not a chart.** When the spread is within the in-sync band the ticks collapse onto the same value and the chart reads as broken, so the pane says "Held within Xs across N readings" instead.
- **A wrong server clock is called out**, not silently spread across every row: when `|median_drift_seconds|` exceeds the in-sync band the panel says to check this server first.
- **The histogram does not force `interval={0}`.** Nine range labels fit a desktop pane and turn into mush on a phone; the tooltip still names every bin.

## Live Compare page (`components/liveCompare/`)

Sidebar › Tools › Live Compare (`#live-compare`, conversation type `liveCompare`). Lists this node's channel messages merged with the ones the observers feeding a CoreScope instance (live.meshcore.ca) decrypted — one row per message, marked **Both** (green), **Node only** (blue) or **Live only** (amber). The colours are fixed in `liveCompareShared.tsx` (`SOURCE_META`) and shared with the Statistics section so a verdict looks the same everywhere.

- `LiveCompareView.tsx` owns one window (`WindowSelector` from `nodeStatsShared.tsx`), a source filter with counts, a row of channel buttons ("All channels" by default plus one per compared channel with its count; only when more than one channel has traffic in the window — selecting one also narrows the summary tiles, computed client-side from `stats.channels`, and a selection that leaves the window falls back to all). Every row carries a badge naming the channel it was sent in, whichever channel is selected and a text filter. Two requests: `api.getLiveCompareStats` (status + tiles) and `api.getLiveCompareMessages` (paged list). Only the cheap status endpoint is re-polled every 30 s; a newer `last_sync_completed_at` reloads the stats and the list, so the page follows the backend sync loop without WebSocket plumbing and without re-running the comparison query on a timer. `seen_at` (earliest of node receive / live first observation) is the sort key.
- Empty state when the feature is off points at Settings › Live Compare via `onOpenSettings` (App's `onOpenLiveFeedSettings`).
- Each row's hops/observers line is a button (`live-compare-inspect`) opening `LiveCompareTraceDialog` (lazy), which fetches `api.getLiveCompareTrace({packetHash, messageId})` — the hash for live/both rows (the row `key`), the id for node rows — and shows a one-paragraph reading (`readTrace` in `liveTraceShared.ts`: did a direct neighbour repeat it, how far the closest located relay was, whether any relay is in the contacts), a Leaflet map of every route (`LiveTraceMap.tsx`, one marker per node however many routes it sits on, dashed lines where a hop has no location) and one card per reception with hop chips (sky = in your contacts, plain = named by the instance, dashed = unknown, `?` = ambiguous; the `title` carries the alternatives and the distance from this node). Each observer card links to its own observation on the instance (`route.live_url`, CoreScope's `#/packets/<hash>?obs=<observation id>`). Clicking a map marker selects it (`MapPoint.routes` lists the route indices it sits on): its routes stay bold on the map and ringed in the list (`data-highlight`), the others fade, the first one scrolls into view, and a banner offers "Show all routes". Colours per role live in `liveTraceShared.ts`. Tests mock `react-leaflet`.
- `LiveCompareStatsPanel.tsx` is the `LiveComparePanel` rendered by `StatisticsView` from `stats.live_compare` (tiles, stacked over-time chart, per-channel table); it is omitted while the backend returns `null`.
- `settings/SettingsLiveFeedSection.tsx` (section key `live-feed`) edits the five `live_feed_*` settings. Channels are a checklist of every channel this node holds a key for (Public always listed; hashtag/private badged) behind an "All channels" switch that stores `['*']`; an explicit selection stores channel keys. The region picker is filled from `api.getLiveFeedRegions()` (the instance's own list, IATA codes) with a free-text fallback for several codes; a status box shows the last sync, which channels are compared, whether the sync decrypted remote packets locally (`source: 'packets'`) or fell back to the instance's own decryption, and a Sync now button.

## Node stats page

One page, one node, one window selector, reached at `#node-stats/{publicKey}` (`Conversation` type `nodeStats`, `id` = the public key). `NodeStatsView` owns the header, the window, the single `GET /contacts/{key}/stats` fetch, and the loading/error/empty states; everything below the header is a section component.

**Adding a section** — three steps, none of which touch an existing section:

1. Add the field to `NodeStatsResponse` in `app/models.py` and `types.ts`, and populate it in the endpoint.
2. Write a component under `components/nodeStats/` taking that field plus `windowKey`, wrapped in `StatSection` from `nodeStatsShared.tsx` (which also carries `StatTile`, `StatRow`, `StatSubheading`, `ScrollableTable`, and the tooltip style).
3. Render it in the section list in `NodeStatsView`, guarded on the field being present.

Rules the page depends on:

- **Sections never fetch their own data.** One request, one window, so nothing on the page can disagree with anything else. A section needing a different period is a sign the window belongs in the selector, not in the section.
- **A section with nothing to say renders nothing**, rather than an empty box. The shell shows one empty state when *every* section is absent.
- **Headings read from `stats.window`**, not the pending selection — the previous snapshot stays on screen while a wider window loads, and a heading that changes before its numbers do is a lie. Same rule as `StatisticsView`.
- **The header prefers the live contact** over the payload's name, so a WebSocket rename shows up immediately; the payload is a snapshot from whenever the request went out.
- **Deep links resolve without contacts.** `useConversationRouter` sets the conversation from the hash token alone rather than waiting for the contact list, because the page fetches by key and the backend accepts a prefix. Back goes to the node's own conversation rather than browser history, which a cold deep link does not have.

### Identities

`IdentitiesView.tsx` (conversation type `identities`, `#identities`, sidebar › Tools and the command palette) manages extra identities and shows the DMs to and from each. These messages are not `Message`s and never enter App's conversation state: `identity_message` WebSocket events only signal `stores/identityStore.ts`, and the view and the sidebar badge refetch. **New message** picks a recipient among people with a full key (no repeaters, rooms, sensors or this radio's own identities), then opens the same composer as **Reply**. That composer is separate from `MessageInput` on purpose, since that one sends as the radio's own identity; see `app/AGENTS.md` § "Extra identities".

### Owner section and Owner Outreach

- **Owner section** (`nodeStats/OwnerStats.tsx`) is the first section on the node stats page. It renders from `stats.owner`, which the backend always sends, even when empty. It shows the node's reported `owner.info` (repeaters and rooms only), the derived hint chips (`OwnerHints`: callsigns link to QRZ, emails to `mailto:`), and `OwnerNotesEditor`. This is the one section that **writes**: a save calls `PATCH /contacts/{key}/owner`, and the returned record is spliced into the page snapshot through `onChange`. It still never fetches. The editor follows an incoming record only while the draft is clean, so a refresh never discards typing.
- **Fetch now**: `FetchOwnerInfoButton` (in `OwnerStats.tsx`) calls `POST /contacts/{key}/owner/refresh` and hands the returned record to the same `onChange` as a notes save. The outcome is a toast, because no reply is a normal result. It appears in the node stats Owner section (repeaters and rooms) and on outreach cards for repeaters and rooms.
- **Header links**: the node stats header carries a labelled "Open repeater" / "Open room" / "Open conversation" button (same handler as the back arrow). The repeater dashboard header has a `BarChart3` "Node stats" button (`onOpenNodeStats`) going the other way.
- **Owner Outreach** (`OwnerOutreachView.tsx`, conversation type `ownerOutreach`, `#owner-outreach`, sidebar › Tools and the command palette) shows one card per flagged node from `GET /contacts/owner-outreach`: drift, owner info, hints, compact notes editor, "Copy message" (`outreachMessage`, which mentions `clkreboot` only for fast clocks, since firmware will not step a clock backwards), open the node, and open node stats. Nothing is sent from the page. Edits update the card in place without re-sorting until the next refresh. A `server_clock_suspect` payload shows a warning banner first.
- **Setting**: Settings › Radio › "Refresh owner info" edits `owner_info_refresh_days`.

### Region-scope adoption panel

`StatisticsView.tsx` (sidebar › Tools › Statistics) renders `stats.region_scope` via `RegionScopeStatsPanel`. Two presentation rules exist because regional adoption is currently very sparse, and both are deliberate:

- **Fractions, not bare percentages.** "3 of 117" carries the sample size that "2.6%" hides.
- **The traffic percentage is withheld** when the scoped count is at or below `false_positive_floor` (corrupt-capture noise) or when the share would round to `0.0%`. The floor caveat is always shown alongside a non-zero scoped count. The sender figure is never suppressed — it requires successful decryption and so carries no noise.

Traffic and sender figures use different denominators (all channels vs. decryptable-only) and are not expected to match.

## Security Posture (intentional)

- No authentication UI.
- Frontend assumes trusted network usage.
- Bot editor intentionally allows arbitrary backend bot code configuration.

## Testing

Run all quality checks (backend + frontend) from the repo root:

```bash
./scripts/quality/all_quality.sh
```

Or run frontend checks individually:

```bash
cd frontend
npm run test:run
npm run build
```

`npm run packaged-build` is release-only. It writes the fallback `frontend/prebuilt`
directory used by the downloadable prebuilt release zip; normal development and
validation should stick to `npm run build`.

When touching cross-layer contracts, also run backend tests from repo root:

```bash
PYTHONPATH=. uv run pytest tests/ -v
```

## Errata & Known Non-Issues

### Contacts use mention styling for unread DMs

This is intentional. In the sidebar, unread direct messages for actual contact conversations are treated as mention-equivalent for badge styling. That means both the Contacts section header and contact unread badges themselves use the highlighted mention-style colors for unread DMs, including when those contacts appear in Favorites. Repeaters do not inherit this rule, and channel badges still use mention styling only for real `@[name]` mentions.

### The Unread sidebar section duplicates rows on purpose

`Sidebar.tsx` renders an "Unread" section above every other conversation section,
listing non-muted channels, room servers and DMs that have unread messages. Unlike
Favorites, it does **not** remove those rows from their own section — the same
conversation renders twice, once under Unread and once under Channels / Contacts /
Rooms / Favorites. It is a jump list, so sections do not visibly shrink as messages
arrive. Repeaters are excluded (their unread counts are console/status noise) and so
are muted channels (`buildChannelRow` already zeroes their unread count). Rows carry
`data-sidebar-section` so tests can address a specific copy.

### Airtime percentages are lifetime duty cycles, not per-interval

`airtime_seconds` / `rx_airtime_seconds` and `uptime_seconds` are all cumulative
since the repeater booted, so `airtimePercent` divides one cumulative counter by
another: the result is the average share of uptime spent on air since boot, the
same figure the Telemetry pane prints. It moves slowly and does not spike with a
busy hour -- that is the metric, not a smoothing bug. A reboot resets both
counters together, so the ratio stays meaningful across one.

The Airtime chart stacks TX% and RX% into one band, so its left axis is sized by
`stackedDomain` (the sum at each point, anchored at zero) rather than
`paddedDomain`, which only ever sees individual series and would clip the top of
the band. Any future stacked series needs the same treatment.

### RawPacketList autoscroll

`RawPacketList` sticks to the latest packet on every update when its `autoScroll` prop is true (the default). `RawPacketFeedView` exposes an "Autoscroll" checkbox next to the type filters (default ticked, session-only — intentionally not persisted) so users can pause scrolling to correlate older packets. Toggling it back on jumps to the bottom immediately (`autoScroll` is an effect dependency).

## Editing Checklist

1. If API/WS payloads change, update `types.ts`, handlers, and tests.
2. If URL/hash behavior changes, update `utils/urlHash.ts` tests.
3. If read/unread semantics change, update `useUnreadCounts` tests.
4. Keep this file concise; prefer source links over speculative detail.
