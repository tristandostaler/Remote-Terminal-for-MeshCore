interface RadioSettings {
  freq: number;
  bw: number;
  sf: number;
  cr: number;
}

export interface RepeatFreqRange {
  min_mhz: number;
  max_mhz: number;
}

export interface RadioConfig {
  public_key: string;
  name: string;
  lat: number;
  lon: number;
  tx_power: number;
  max_tx_power: number;
  radio: RadioSettings;
  path_hash_mode: number;
  path_hash_mode_supported: boolean;
  /** True once the radio refused a CLI command as unknown; false means untried or working. */
  cli_unsupported?: boolean;
  advert_location_source?: 'off' | 'current';
  multi_acks_enabled?: boolean;
  telemetry_mode_base?: number;
  telemetry_mode_loc?: number;
  telemetry_mode_env?: number;
  repeat_enabled?: boolean;
  repeat_supported?: boolean;
  allowed_repeat_freqs?: RepeatFreqRange[];
}

export interface RadioConfigUpdate {
  name?: string;
  lat?: number;
  lon?: number;
  tx_power?: number;
  radio?: RadioSettings;
  path_hash_mode?: number;
  advert_location_source?: 'off' | 'current';
  multi_acks_enabled?: boolean;
  telemetry_mode_base?: number;
  telemetry_mode_loc?: number;
  telemetry_mode_env?: number;
  repeat_enabled?: boolean;
}

export interface RadioChannelSlot {
  slot: number;
  empty: boolean;
  name: string | null;
  key: string | null;
  /** Name of this key in RemoteTerm's own channel list, if joined. */
  known_name: string | null;
  /** Pinned in this slot by RemoteTerm for the session (resident channels). */
  resident: boolean;
  /** Loaded by a recent send into a scratch slot. */
  send_cache: boolean;
}

export interface RadioChannelSlotsResponse {
  max_channels: number;
  resident_enabled: boolean;
  slots: RadioChannelSlot[];
}

export interface RadioCliResponse {
  command: string;
  reply: string;
  elapsed_ms: number;
}

export type RadioDiscoveryTarget = 'repeaters' | 'sensors' | 'all';

export interface RadioDiscoveryResult {
  public_key: string;
  name: string | null;
  node_type: 'repeater' | 'sensor';
  heard_count: number;
  local_snr: number | null;
  local_rssi: number | null;
  remote_snr: number | null;
}

export interface RadioDiscoveryResponse {
  target: RadioDiscoveryTarget;
  duration_seconds: number;
  results: RadioDiscoveryResult[];
}

export interface RadioRegionDiscoveryRepeater {
  public_key: string;
  name: string | null;
  answered: boolean;
  regions: string[];
}

export interface GuessedRegion {
  region: string;
  hits: number;
  pct_of_tested: number;
}

export type GuessRegionsStatus = 'running' | 'completed' | 'timed_out' | 'cancelled' | 'failed';

export interface GuessRegionsJob {
  job_id: string;
  status: GuessRegionsStatus;
  error: string | null;
  elapsed_seconds: number;
  max_seconds: number | null;
  scoped_packets: number;
  tested_packets: number;
  candidates_tried: number;
  candidates_total: number;
  results: GuessedRegion[];
}

export interface ImportRegionsResponse {
  url: string;
  names: string[];
  already_known: string[];
}

/** Counts from re-resolving stored channel messages against the saved region list. */
export interface RegionBackfillResponse {
  /** Channel messages that still have their raw packet. */
  scanned: number;
  /** Of those, region-scoped (transport-routed) ones. */
  scoped: number;
  /** Of those, ones that matched a known region name. */
  named: number;
}

export interface RadioRegionDiscoveryResponse {
  repeaters_queried: number;
  repeaters_answered: number;
  /** Deduplicated union of flood-allowed region names across all repeaters. */
  regions: string[];
  results: RadioRegionDiscoveryRepeater[];
}

export type RadioAdvertMode = 'flood' | 'zero_hop';

export interface FanoutStatusEntry {
  name: string;
  type: string;
  status: string;
  last_error?: string | null;
}

export interface AppInfo {
  version: string;
  commit_hash: string | null;
}

export interface RadioStatsSnapshot {
  timestamp: number | null;
  battery_mv: number | null;
  uptime_secs: number | null;
  queue_len: number | null;
  errors: number | null;
  noise_floor: number | null;
  last_rssi: number | null;
  last_snr: number | null;
  tx_air_secs: number | null;
  rx_air_secs: number | null;
  packets_recv: number | null;
  packets_sent: number | null;
  flood_tx: number | null;
  direct_tx: number | null;
  flood_rx: number | null;
  direct_rx: number | null;
}

export interface HealthStatus {
  status: string;
  radio_connected: boolean;
  radio_initializing: boolean;
  radio_state?: 'connected' | 'initializing' | 'connecting' | 'disconnected' | 'paused';
  connection_info: string | null;
  app_info?: AppInfo | null;
  radio_device_info?: {
    model: string | null;
    firmware_build: string | null;
    firmware_version: string | null;
    max_contacts: number | null;
    max_channels: number | null;
  } | null;
  radio_stats?: RadioStatsSnapshot | null;
  database_size_mb: number;
  oldest_undecrypted_timestamp: number | null;
  fanout_statuses: Record<string, FanoutStatusEntry>;
  bots_disabled: boolean;
  bots_disabled_source?: 'env' | 'until_restart' | null;
  basic_auth_enabled?: boolean;
  virtual_node?: VirtualNodeStatus | null;
}

/** State of the virtual companion node other MeshCore apps can connect to over TCP. */
export interface VirtualNodeStatus {
  enabled: boolean;
  listening: boolean;
  host: string | null;
  port: number | null;
  read_only: boolean;
  replay_limit?: number;
  client_count: number;
  local_commands: number;
  cached_commands: number;
  forwarded_commands: number;
}

export interface FanoutConfig {
  id: string;
  type: string;
  name: string;
  enabled: boolean;
  config: Record<string, unknown>;
  scope: Record<string, unknown>;
  sort_order: number;
  created_at: number;
}

export interface MaintenanceResult {
  packets_deleted: number;
  vacuumed: boolean;
}

export interface Contact {
  public_key: string;
  name: string | null;
  type: number;
  flags: number;
  direct_path: string | null;
  direct_path_len: number;
  direct_path_hash_mode: number;
  direct_path_updated_at?: number | null;
  route_override_path?: string | null;
  route_override_len?: number | null;
  route_override_hash_mode?: number | null;
  effective_route?: ContactRoute | null;
  effective_route_source?: 'override' | 'direct' | 'flood';
  direct_route?: ContactRoute | null;
  route_override?: ContactRoute | null;
  last_advert: number | null;
  lat: number | null;
  lon: number | null;
  last_seen: number | null;
  on_radio: boolean;
  favorite: boolean;
  mcmp_enabled?: boolean;
  mcmp_version?: number;
  /** Codec for outbound photos: 'ie4' (AVIF/JPEG fragments) or 'aeic' (neural). */
  image_codec?: 'ie4' | 'aeic';
  /**
   * Whether image/voice fragments may travel as `rmt1:` text when this node's
   * firmware has no CMD_SEND_RAW_DATA. On by default; costs ~2.5x the airtime.
   */
  raw_media_text_transport?: boolean;
  last_contacted: number | null;
  last_read_at: number | null;
  first_seen: number | null;
}

export interface ContactRoute {
  path: string;
  path_len: number;
  path_hash_mode: number;
}

export interface ContactAdvertPath {
  path: string;
  path_len: number;
  next_hop: string | null;
  first_seen: number;
  last_seen: number;
  heard_count: number;
}

export interface ContactAdvertPathSummary {
  public_key: string;
  paths: ContactAdvertPath[];
}

export interface ContactNameHistory {
  name: string;
  first_seen: number;
  last_seen: number;
}

export interface ContactActiveRoom {
  channel_key: string;
  channel_name: string;
  message_count: number;
}

export interface NearestRepeater {
  public_key: string;
  name: string | null;
  path_len: number;
  last_seen: number;
  heard_count: number;
}

/**
 * Clock drift is `advert_timestamp - our_receive_time`: positive means the node's
 * clock runs ahead of the server's. Propagation delay only ever pushes a reading
 * negative, so a healthy node sits at a small negative and each bucket keeps its
 * *largest* reading. Everything is relative to the server clock — see
 * `app/clock_drift.py`.
 */
export interface ClockDriftSample {
  bucket_start: number;
  drift_seconds: number;
  sample_count: number;
  /** Hops on the arrival this bucket kept; 0 = direct, so almost no delay to subtract. */
  path_len: number;
}

export type DriftSeverity = 'in_sync' | 'minor' | 'major' | 'severe';

/**
 * Scalar drift figures for one node over one window. Shared by the contact info
 * pane (`ContactClockDrift`) and the node stats page (`NodeClockDriftStats`),
 * which differ only in how much series detail they carry.
 */
export interface ClockDriftSummary {
  latest_drift_seconds: number;
  latest_observed_at: number;
  latest_advert_timestamp: number;
  latest_path_len: number;
  severity: DriftSeverity;
  /** Advert timestamp predates 2001: the clock was never set, not merely wrong. */
  clock_unset: boolean;
  window_seconds: number;
  first_observed_at: number;
  sample_count: number;
  bucket_count: number;
  direct_sample_count: number;
  min_drift_seconds: number;
  max_drift_seconds: number;
  mean_drift_seconds: number;
  /**
   * Trend in seconds/day, or null when too few samples span too little time.
   * Measured over the segment since the clock was last set when there is one —
   * see `rate_since_last_step`.
   */
  drift_rate_seconds_per_day: number | null;
  /** True when the trend covers only the readings after the most recent step. */
  rate_since_last_step: boolean;
  /** Times the clock was *set* rather than drifting. Non-zero = a resync isn't holding. */
  step_count: number;
  bucket_seconds: number;
}

export interface ContactClockDrift extends ClockDriftSummary {
  samples: ClockDriftSample[];
}

export interface ContactAnalyticsHourlyBucket {
  bucket_start: number;
  last_24h_count: number;
  last_week_average: number;
  all_time_average: number;
}

export interface ContactAnalyticsWeeklyBucket {
  bucket_start: number;
  message_count: number;
}

export interface ContactAnalytics {
  lookup_type: 'contact' | 'name';
  name: string;
  contact: Contact | null;
  name_first_seen_at: number | null;
  name_history: ContactNameHistory[];
  dm_message_count: number;
  channel_message_count: number;
  includes_direct_messages: boolean;
  most_active_rooms: ContactActiveRoom[];
  advert_paths: ContactAdvertPath[];
  advert_frequency: number | null;
  nearest_repeaters: NearestRepeater[];
  /** Null when this contact's clock has never been measured. */
  clock_drift: ContactClockDrift | null;
  hourly_activity: ContactAnalyticsHourlyBucket[];
  weekly_activity: ContactAnalyticsWeeklyBucket[];
}

export interface Channel {
  key: string;
  name: string;
  is_hashtag: boolean;
  on_radio: boolean;
  flood_scope_override?: string | null;
  path_hash_mode_override?: number | null;
  last_read_at: number | null;
  favorite: boolean;
  muted: boolean;
  mcmp_enabled?: boolean;
  mcmp_version?: number;
  /** Codec for outbound photos: 'ie4' (AVIF/JPEG fragments) or 'aeic' (neural). */
  image_codec?: 'ie4' | 'aeic';
}

export interface ChannelMessageCounts {
  last_1h: number;
  last_24h: number;
  last_48h: number;
  last_7d: number;
  all_time: number;
}

export interface ChannelTopSender {
  sender_name: string;
  sender_key: string | null;
  message_count: number;
}

export interface BulkCreateHashtagChannelsResult {
  created_channels: Channel[];
  existing_count: number;
  invalid_names: string[];
  decrypt_started: boolean;
  decrypt_total_packets: number;
  message: string;
}

export interface PathHashWidthStats {
  total_packets: number;
  single_byte: number;
  double_byte: number;
  triple_byte: number;
  single_byte_pct: number;
  double_byte_pct: number;
  triple_byte_pct: number;
}

export interface ChannelDetail {
  channel: Channel;
  message_counts: ChannelMessageCounts;
  first_message_at: number | null;
  unique_sender_count: number;
  top_senders_24h: ChannelTopSender[];
  path_hash_width_24h: PathHashWidthStats;
}

/** A single path that a message took to reach us */
export interface MessagePath {
  /** Hex-encoded routing path */
  path: string;
  /** Unix timestamp when this path was received */
  received_at: number;
  /** Hop count (number of intermediate nodes). Null for legacy data (infer as len(path)/2). */
  path_len?: number | null;
  /** Last-hop RSSI in dBm (null if not available, e.g. older data) */
  rssi?: number | null;
  /** Last-hop SNR in dB (null if not available, e.g. older data) */
  snr?: number | null;
}

export interface Message {
  id: number;
  type: 'PRIV' | 'CHAN';
  /** For PRIV: sender's PublicKey (or prefix). For CHAN: ChannelKey */
  conversation_key: string;
  text: string;
  sender_timestamp: number | null;
  received_at: number;
  /** List of routing paths this message arrived via. Null for outgoing messages. */
  paths: MessagePath[] | null;
  txt_type: number;
  signature: string | null;
  sender_key: string | null;
  outgoing: boolean;
  /** ACK count: 0 = not acked, 1+ = number of acks/flood echoes received */
  acked: number;
  sender_name: string | null;
  channel_name?: string | null;
  packet_id?: number | null;
  /** Region scope transport code (uint16) when this arrived via a transport-routed packet. */
  transport_code?: number | null;
  /** Resolved region name for the transport code, if it matched a known region. */
  region?: string | null;
  /** Codec the body rode under, or null when it went as plain text. */
  compression?: MessageCompression | null;
  /** UTF-8 size of the plaintext body. Null for messages stored before tracking existed. */
  plain_bytes?: number | null;
  /** UTF-8 size of the payload actually transmitted, container and all. */
  wire_bytes?: number | null;
  /**
   * Compressed-text segment the ratio is measured against. Equals wire_bytes for v2;
   * for v3 it excludes the container header, matching MCO Advanced's percentage.
   */
  payload_bytes?: number | null;
  /** Transmissions made for an outgoing message (1 = sent once, never retried). */
  send_attempts?: number | null;
  /** The attempt cap that this message's send run honoured. */
  send_max_attempts?: number | null;
  /** Outgoing send progress. Delivery is not here -- it stays derived from `acked`. */
  send_state?: MessageSendState | null;
  /**
   * Emoji reactions attached to this message (emoji -> count), MeshCore Open
   * Advanced compatible. Null/absent when nobody reacted.
   */
  reactions?: Record<string, number> | null;
  /**
   * The row is itself a reaction payload. Always false on messages the
   * frontend sees -- the backend hides reaction rows from every surface.
   */
  is_reaction?: boolean;
  /**
   * When a historical decrypt sweep recovered this message, in epoch seconds.
   * Null for anything heard live. `received_at` still says when the packet was
   * heard, so a recovered message sits in its chronological place while the
   * bubble is badged and the conversation counts it as unread.
   */
  recovered_at?: number | null;
}

/**
 * What the composer shows and encodes while a reply is in progress. Produced
 * by `MessageList` (which resolves the target message's sender name and a
 * media-aware quote), held by `ConversationPane`, and consumed by
 * `MessageInput` to render the "Replying to" banner and to build the wire
 * mention (`utils/meshcoreOpenPayloads.ts` `formatReplyText`).
 */
export interface ReplyContext {
  /** Display name embedded as the wire mention (`@[Name]`). */
  senderName: string;
  /** Already-truncated, single-line quote of the message being replied to. */
  preview: string;
}

/** One key a historical decrypt sweep tried, and what it found with it. */
export interface DecryptSweepTarget {
  kind: 'channel' | 'contact' | 'identity';
  key: string;
  name: string;
  decrypted: number;
}

/**
 * Live progress of one historical decrypt sweep. Arrives over the WebSocket as
 * `decrypt_progress`, throttled server-side; also fetchable so a client that
 * loads mid-sweep can catch up.
 */
export interface DecryptSweepProgress {
  job_id: string;
  /** `channels` may include extra identities. */
  kind: 'channels' | 'contact' | 'identity';
  /** What the sweep is for, as shown to the operator. */
  label: string;
  status: 'queued' | 'running' | 'complete' | 'failed';
  /** Undecrypted packets when the sweep was queued. */
  total: number;
  processed: number;
  decrypted: number;
  /** How many keys this sweep tries per packet. */
  target_count: number;
  /** Per-key results, best first. Only keys that recovered something appear. */
  targets: DecryptSweepTarget[];
  started_at: number | null;
  finished_at: number | null;
  /** Sweeps waiting behind this one. */
  queued: number;
}

export interface DecryptSweepStatus {
  active: DecryptSweepProgress | null;
  last: DecryptSweepProgress | null;
  queued: number;
}

/** Compression codecs a message body can arrive or leave under. */
export type MessageCompression = 'mcmp2' | 'mcmp3' | 'mcotxt';

/**
 * Where an outgoing message's send got to. Delivery is deliberately absent:
 * `acked > 0` is the single source of truth for that, so a late ACK on a
 * `failed` message still shows as delivered.
 */
export type MessageSendState = 'sending' | 'sent' | 'failed' | 'canceled';

export interface MessagesAroundResponse {
  messages: Message[];
  has_older: boolean;
  has_newer: boolean;
}

/** Outcome of a per-message action: retry, cancel or delete. */
export interface MessageActionResponse {
  status: string;
  message_id: number;
  /**
   * The resulting row when the action produced one. A channel retry with a fresh
   * timestamp creates a new message, so this id can differ from the one asked for.
   */
  message?: Message | null;
  /**
   * Whether background retransmissions were still scheduled and have now stopped.
   * False means the send had already finished; the message is marked cancelled either way.
   */
  stopped_pending_sends: boolean;
}

export interface ResendChannelMessageResponse {
  status: string;
  message_id: number;
  message?: Message;
}

type ConversationType =
  | 'contact'
  | 'channel'
  | 'raw'
  | 'map'
  | 'visualizer'
  | 'search'
  | 'trace'
  | 'bots'
  | 'statistics'
  /** Per-node stats page; `id` is the node's public key. */
  | 'nodeStats'
  /** Node vs live.meshcore.ca channel-message comparison. */
  | 'liveCompare'
  /** Nodes whose owner is worth telling about a problem (drifting clocks). */
  | 'ownerOutreach'
  /** Direct messages received for keys other than the radio's own. */
  | 'identities'
  /** AI assistant chat, scheduled tasks and provider settings. */
  | 'assistant';

export interface Conversation {
  type: ConversationType;
  /** PublicKey for contacts, ChannelKey for channels, 'raw'/'map' for special views */
  id: string;
  name: string;
  /** For map view: public key prefix to focus on */
  mapFocusKey?: string;
  /** For bots view: bot id to open in the editor */
  botId?: string;
}

export interface RawPacket {
  id: number;
  /** Per-observation WS identity (unique per RF arrival, may be absent in older payloads) */
  observation_id?: number;
  timestamp: number;
  data: string; // hex
  payload_type: string;
  snr: number | null; // Signal-to-noise ratio in dB
  rssi: number | null; // Received signal strength in dBm
  decrypted: boolean;
  decrypted_info: {
    channel_name: string | null;
    sender: string | null;
    channel_key: string | null;
    contact_key: string | null;
    sender_timestamp: number | null;
    message: string | null;
  } | null;
  /** Region scope transport code (uint16) for TransportFlood/TransportDirect packets. */
  transport_code?: number | null;
  /** Resolved region name for the transport code, if it matched a known region. */
  region?: string | null;
}

export interface AppSettings {
  max_radio_contacts: number;
  auto_decrypt_dm_on_advert: boolean;
  last_message_times: Record<string, number>;
  advert_interval: number;
  last_advert_time: number;
  flood_scope: string;
  known_regions: string[];
  blocked_keys: string[];
  blocked_names: string[];
  discovery_blocked_types: number[];
  tracked_telemetry_repeaters: string[];
  tracked_telemetry_contacts: string[];
  clock_sync_repeaters: string[];
  clock_autofix_repeaters: string[];
  auto_resend_channel: boolean;
  max_message_retries: number;
  telemetry_interval_hours: number;
  auto_discover_regions_hours: number;
  /** Days between owner-info refreshes of repeaters and rooms; 0 = off. */
  owner_info_refresh_days: number;
  telemetry_routed_hourly: boolean;
  /** Apps on the virtual companion node may change radio settings (default off). */
  virtual_node_allow_admin_commands: boolean;
  /** Mirror channel messages from a CoreScope instance (live.meshcore.ca) for comparison. */
  live_feed_enabled: boolean;
  live_feed_url: string;
  /** CoreScope region filter: observer IATA code(s), comma-separated; '' = all. */
  live_feed_region: string;
  /** '*' = every channel this node knows; otherwise channel keys (or Public / #hashtag names). */
  live_feed_channels: string[];
  live_feed_poll_interval: number;
}

/** Live feed defaults, mirroring app/models.py. */
export const DEFAULT_LIVE_FEED_URL = 'https://live.meshcore.ca';
export const MIN_LIVE_FEED_POLL_INTERVAL = 60;
export const MAX_LIVE_FEED_POLL_INTERVAL = 86400;

/** Bounds and default for `max_message_retries`, mirroring app/send_attempts.py. */
export const MIN_MESSAGE_RETRIES = 1;
export const DEFAULT_MESSAGE_RETRIES = 3;
export const MAX_MESSAGE_RETRIES = 10;

export interface AppSettingsUpdate {
  max_radio_contacts?: number;
  auto_decrypt_dm_on_advert?: boolean;
  advert_interval?: number;
  auto_resend_channel?: boolean;
  max_message_retries?: number;
  flood_scope?: string;
  known_regions?: string[];
  blocked_keys?: string[];
  blocked_names?: string[];
  discovery_blocked_types?: number[];
  telemetry_interval_hours?: number;
  telemetry_routed_hourly?: boolean;
  virtual_node_allow_admin_commands?: boolean;
  live_feed_enabled?: boolean;
  live_feed_url?: string;
  live_feed_region?: string;
  live_feed_channels?: string[];
  live_feed_poll_interval?: number;
  auto_discover_regions_hours?: number;
  owner_info_refresh_days?: number;
}

/** One app currently connected to the virtual companion node. */
export interface VirtualNodeConnectedClient {
  peer: string;
  client_id: string | null;
  app_name: string;
  connected_at: number;
  commands: number;
  queued_messages: number;
  replayed_messages: number;
}

/** An app the virtual node remembers (history cursor), connected or not. */
export interface VirtualNodeKnownClient {
  client_id: string;
  app_name: string;
  peer_host: string;
  last_message_id: number;
  first_seen: number;
  last_seen: number;
  connections: number;
  connected: boolean;
}

/** One command an app sent to the virtual node, and what it was answered with. */
export interface VirtualNodeCommand {
  at: number;
  peer: string;
  app_name: string;
  command: string;
  result: string;
  failed: boolean;
  detail: string;
  duration_ms: number;
}

/** Which channel an app finds at a slot index. Slot 0 is always the public channel. */
export interface VirtualNodeChannelSlot {
  index: number;
  key: string;
  name: string | null;
}

export interface VirtualNodeOverview {
  enabled: boolean;
  listening: boolean;
  host: string | null;
  port: number | null;
  read_only: boolean;
  replay_limit: number;
  admin_commands_allowed: boolean;
  client_count: number;
  local_commands: number;
  cached_commands: number;
  forwarded_commands: number;
  connected: VirtualNodeConnectedClient[];
  known_clients: VirtualNodeKnownClient[];
  channel_slots?: VirtualNodeChannelSlot[];
  recent_commands?: VirtualNodeCommand[];
}

export interface TelemetrySchedule {
  preferred_hours: number;
  effective_hours: number;
  options: number[];
  tracked_count: number;
  max_tracked: number;
  next_run_at: number | null;
  routed_hourly: boolean;
  next_routed_run_at: number | null;
}

export interface TrackedTelemetryResponse {
  tracked_telemetry_repeaters: string[];
  names: Record<string, string>;
  schedule: TelemetrySchedule;
  clock_sync_repeaters: string[];
  clock_autofix_repeaters: string[];
}

export interface ClockSyncRepeaterResponse {
  clock_sync_repeaters: string[];
}

export interface ClockAutofixRepeaterResponse {
  clock_autofix_repeaters: string[];
}

/** Whether this server's own clock may be pushed to repeaters (see app/host_clock.py). */
export interface HostClockStatus {
  checked_at: number;
  trusted: boolean;
  verified: boolean;
  /** Host minus reference, seconds; positive = server ahead. */
  offset_seconds: number | null;
  source: 'ntp' | 'http' | 'none';
  reference: string;
  step_seconds: number;
  threshold_seconds: number;
  message: string;
}

export interface RepeaterSyncClockResponse {
  status: string;
  command: string;
  reply: string | null;
  repeater_clock: string | null;
  /** Repeater minus server, seconds; positive = repeater ahead. */
  offset_seconds: number | null;
  message: string;
  host_clock: HostClockStatus;
}

export interface RepeaterFixClockResponse {
  status: string;
  message: string;
  steps: string[];
  before_clock: string | null;
  before_offset_seconds: number | null;
  after_clock: string | null;
  after_offset_seconds: number | null;
  host_clock: HostClockStatus;
}

/** Contact type constants */
export const CONTACT_TYPE_REPEATER = 2;
export const CONTACT_TYPE_ROOM = 3;
export const CONTACT_TYPE_SENSOR = 4;

export interface NeighborInfo {
  pubkey_prefix: string;
  name: string | null;
  snr: number;
  last_heard_seconds: number;
}

export interface AclEntry {
  pubkey_prefix: string;
  name: string | null;
  permission: number;
  permission_name: string;
}

export interface CommandResponse {
  command: string;
  response: string;
  sender_timestamp: number | null;
}

// --- Granular repeater endpoint types ---

export interface RepeaterLoginResponse {
  status: string;
  authenticated: boolean;
  message: string | null;
}

/** Room poll subscription status. Never carries the stored credential value. */
export interface RoomPollStatus {
  room_key: string;
  has_stored_credential: boolean;
  is_guest_credential: boolean;
  poll_enabled: boolean;
  interval_seconds: number;
  last_poll_at: number | null;
  last_result: string | null;
  last_error: string | null;
  consecutive_errors: number;
}

export interface RoomPollConfigRequest {
  enabled?: boolean;
  interval_seconds?: number;
  credential_action?: 'keep' | 'set' | 'clear';
  credential?: string | null;
}

export interface RepeaterStatusResponse {
  battery_volts: number;
  tx_queue_len: number;
  noise_floor_dbm: number;
  last_rssi_dbm: number;
  last_snr_db: number;
  packets_received: number;
  packets_sent: number;
  airtime_seconds: number;
  rx_airtime_seconds: number;
  uptime_seconds: number;
  sent_flood: number;
  sent_direct: number;
  recv_flood: number;
  recv_direct: number;
  flood_dups: number;
  direct_dups: number;
  full_events: number;
  recv_errors: number | null;
  telemetry_history: TelemetryHistoryEntry[];
}

export interface RepeaterNeighborsResponse {
  neighbors: NeighborInfo[];
  // Total neighbor count reported by the repeater firmware, independent of how many
  // entries were actually returned. Exceeds neighbors.length when a multi-chunk fetch
  // is incomplete. Null on older firmware / failed fetches.
  reported_count?: number | null;
}

export interface RepeaterAclResponse {
  acl: AclEntry[];
}

export interface RepeaterNodeInfoResponse {
  name: string | null;
  lat: string | null;
  lon: string | null;
  clock_utc: string | null;
  /** name/lat/lon again, as settings-editor entries, so the editor is filled from the same read. */
  settings: RepeaterSettingValue[];
}

export interface RepeaterOwnerInfoResponse {
  owner_info: string | null;
  firmware_version: string | null;
  name: string | null;
  guest_password: string | null;
  /** owner_info/guest_password again, as settings-editor entries. */
  settings: RepeaterSettingValue[];
}

export interface RepeaterRegionEntry {
  name: string;
  depth: number;
  flood_allowed: boolean;
  is_home: boolean;
}

export interface RepeaterRegionsResponse {
  regions: RepeaterRegionEntry[];
  raw: string | null;
  truncated: boolean;
  /** 'cli' = full admin hierarchy; 'anon' = guest flood-allowed names only. */
  source: 'cli' | 'anon' | null;
}

/** How the firmware answered one `get`/`set` for a setting. */
export type RepeaterSettingStatus = 'ok' | 'unsupported' | 'error' | 'no_reply';

export type RepeaterSettingValueType =
  | 'string'
  | 'int'
  | 'float'
  | 'bool'
  | 'enum'
  | 'radio'
  /** Comma-separated whole numbers (`extra.sf`); edited as text. */
  | 'int_list';

/**
 * One editable repeater setting, described by the server-side catalog
 * (`app/services/repeater_settings.py`). The editor renders its form from
 * these, so new settings need no frontend change.
 */
export interface RepeaterSettingDefinition {
  key: string;
  label: string;
  group: string;
  /** The firmware's own key, as used in `get`/`set`. */
  cli_key: string;
  /**
   * The command shown beside the field, without its value: usually
   * `set <cli_key>`, but the admin password is a bare `password` command and
   * a read-only fact is `get <cli_key>`.
   */
  command_hint: string;
  value_type: RepeaterSettingValueType;
  help: string;
  unit: string | null;
  minimum: number | null;
  maximum: number | null;
  step: number | null;
  options: string[];
  max_length: number | null;
  /** False when the firmware cannot read the value back (the admin password). */
  readable: boolean;
  writable: boolean;
  /** Password-like: masked in the UI, redacted in results. */
  sensitive: boolean;
  note: string | null;
}

export interface RepeaterSettingGroupDefinition {
  key: string;
  label: string;
  description: string;
}

export interface RepeaterSettingsSchemaResponse {
  groups: RepeaterSettingGroupDefinition[];
  settings: RepeaterSettingDefinition[];
}

export interface RepeaterSettingValue {
  key: string;
  value: string | null;
  raw: string | null;
  status: RepeaterSettingStatus;
}

/** Which settings to read: a key list, one group, or (neither) everything; minus excludeKeys. */
export interface RepeaterSettingsFilter {
  keys?: string[];
  group?: string;
  /** Keys another pane just read, so the repeater is not asked for them twice. */
  excludeKeys?: string[];
}

export interface RepeaterSettingsResponse {
  values: RepeaterSettingValue[];
  /** False means nothing answered — usually a guest session, since the firmware routes no CLI text for one. */
  cli_responsive: boolean;
}

export interface RepeaterSettingChange {
  key: string;
  /** Radio tuples travel as 'freq,bandwidth,sf,cr'. */
  value: string | number | boolean;
}

export interface RepeaterSettingApplyResult {
  key: string;
  command: string;
  value: string;
  status: RepeaterSettingStatus;
  reply: string | null;
}

export interface RepeaterSettingsApplyResponse {
  results: RepeaterSettingApplyResult[];
}

export interface LppSensor {
  channel: number;
  type_name: string;
  value: number | Record<string, number>;
}

export interface RepeaterLppTelemetryResponse {
  sensors: LppSensor[];
}

export interface ContactTelemetryResponse {
  sensors: LppSensor[];
  fetched_at: number;
  telemetry_history: TelemetryHistoryEntry[];
}

export interface TrackedTelemetryContactsResponse {
  tracked_telemetry_contacts: string[];
  names: Record<string, string>;
  schedule: TelemetrySchedule;
}

export type PaneName =
  | 'status'
  | 'nodeInfo'
  | 'neighbors'
  | 'acl'
  | 'ownerInfo'
  | 'lppTelemetry'
  | 'regions';

export interface PaneState {
  loading: boolean;
  attempt: number;
  error: string | null;
  fetched_at?: number | null;
}

export interface TelemetryLppSensor {
  channel: number;
  type_name: string;
  value: number;
}

export interface TelemetryHistoryEntry {
  timestamp: number;
  data: Record<string, number> & { lpp_sensors?: TelemetryLppSensor[] };
}

export interface PushSubscriptionInfo {
  id: string;
  endpoint: string;
  p256dh: string;
  auth: string;
  label: string;
  created_at: number;
  last_success_at: number | null;
  failure_count: number;
}

export interface TraceResponse {
  remote_snr: number | null;
  local_snr: number | null;
  path_len: number;
}

export interface RadioTraceNode {
  role: 'repeater' | 'custom' | 'local';
  public_key: string | null;
  name: string | null;
  observed_hash: string | null;
  snr: number | null;
}

export interface RadioTraceHopRequest {
  public_key?: string | null;
  hop_hex?: string | null;
}

export interface RadioTraceResponse {
  path_len: number;
  timeout_seconds: number;
  nodes: RadioTraceNode[];
}

export interface PathDiscoveryRoute {
  path: string;
  path_len: number;
  path_hash_mode: number;
}

export interface PathDiscoveryResponse {
  contact: Contact;
  forward_path: PathDiscoveryRoute;
  return_path: PathDiscoveryRoute;
}

export interface UnreadCounts {
  counts: Record<string, number>;
  mentions: Record<string, boolean>;
  last_message_times: Record<string, number>;
  last_read_ats: Record<string, number | null>;
  /** stateKey -> id of the oldest unread message. Locates the unread divider. */
  first_unread_ids: Record<string, number | null>;
}

interface BusyChannel {
  channel_key: string;
  channel_name: string;
  message_count: number;
}

interface ContactActivityCounts {
  last_hour: number;
  last_24_hours: number;
  last_week: number;
  /** Count over the selected statistics window. */
  window: number;
}

export interface NoiseFloorSample {
  /** Start of the bucket, not of an individual reading. */
  timestamp: number;
  /** Mean dBm across the bucket. */
  noise_floor_dbm: number;
  min_dbm?: number | null;
  max_dbm?: number | null;
}

export interface NoiseFloorHistoryStats {
  sample_interval_seconds: number;
  /** Bucket width; equals sample_interval_seconds while the window is short. */
  bucket_seconds: number;
  coverage_seconds: number;
  latest_noise_floor_dbm: number | null;
  latest_timestamp: number | null;
  samples: NoiseFloorSample[];
}

interface PacketBucket {
  timestamp: number;
  count: number;
}

export interface PacketsOverTime {
  bucket_seconds: number;
  buckets: PacketBucket[];
}

/**
 * Windows the statistics endpoint accepts, narrowest first. Keys are sent as
 * ``?window=``; labels are what the selector shows.
 */
export const STATS_WINDOWS = [
  { key: '1h', label: '1h', title: 'Last hour', phrase: 'the last hour' },
  { key: '1d', label: '24h', title: 'Last 24 hours', phrase: 'the last 24 hours' },
  { key: '1w', label: '7d', title: 'Last 7 days', phrase: 'the last 7 days' },
  { key: '1M', label: '30d', title: 'Last 30 days', phrase: 'the last 30 days' },
  { key: '3M', label: '90d', title: 'Last 90 days', phrase: 'the last 90 days' },
  { key: '1y', label: '1y', title: 'Last year', phrase: 'the last year' },
  { key: 'all', label: 'All', title: 'Everything retained', phrase: 'the stored history' },
] as const;

export type StatsWindow = (typeof STATS_WINDOWS)[number]['key'];

export const DEFAULT_STATS_WINDOW: StatsWindow = '1d';

/**
 * Regional flood-scope adoption over the selected window. Two views with different
 * denominators that will not agree — traffic spans all channels including
 * undecryptable ones (so it carries a false-positive floor from corrupt RF
 * captures), while senders requires decryption and is therefore noise-free but
 * limited to channels we hold keys for.
 */
export interface RegionBreakdownEntry {
  region: string;
  message_count: number;
  /** Share of all channel messages in the window. */
  pct: number;
}

export interface RegionScopeStats {
  /** Per-region channel-message counts; absent on backends that predate it. */
  regions?: RegionBreakdownEntry[];
  regions_total_messages?: number;
  total_messages: number;
  scoped_messages: number;
  scoped_pct: number;
  /** Estimated false positives in scoped_messages. At or below this = not adoption. */
  false_positive_floor: number;
  total_senders: number;
  scoped_senders: number;
  scoped_senders_pct: number;
  /** True when the packet scan hit its row cap — traffic counts are a sample. */
  truncated?: boolean;
}

export interface RepeaterClockDriftEntry {
  public_key: string;
  name: string | null;
  drift_seconds: number;
  observed_at: number;
  sample_count: number;
  bucket_count: number;
  drift_rate_seconds_per_day: number | null;
  severity: DriftSeverity;
  clock_unset: boolean;
}

export interface ClockDriftBucket {
  timestamp: number;
  mean_abs_drift_seconds: number;
  max_abs_drift_seconds: number;
  repeater_count: number;
}

export interface ClockDriftHistogramBin {
  label: string;
  count: number;
}

/**
 * Repeater clock drift over the selected window. `median_drift_seconds` is the
 * signed median across repeaters: one node far off is that node's problem, all of
 * them off the same way is this server's clock.
 */
export interface RepeaterClockDriftStats {
  repeaters_total: number;
  repeaters_with_samples: number;
  repeaters_unset_clock: number;
  sample_count: number;
  oldest_sample_at: number | null;
  newest_sample_at: number | null;
  in_sync: number;
  minor: number;
  major: number;
  severe: number;
  mean_abs_drift_seconds: number;
  median_abs_drift_seconds: number;
  median_drift_seconds: number;
  furthest_behind: RepeaterClockDriftEntry | null;
  furthest_ahead: RepeaterClockDriftEntry | null;
  worst_offenders: RepeaterClockDriftEntry[];
  fastest_rates: RepeaterClockDriftEntry[];
  /** Clocks that were never set. Excluded from the mean and the rankings above. */
  unset_clocks: RepeaterClockDriftEntry[];
  histogram: ClockDriftHistogramBin[];
  over_time: ClockDriftBucket[];
  bucket_seconds: number;
}

export interface StatisticsResponse {
  /** Window the snapshot was built for. */
  window: StatsWindow;
  /** Seconds the window covers; null for the unbounded 'all'. */
  window_seconds: number | null;
  busiest_channels: BusyChannel[];
  contact_count: number;
  repeater_count: number;
  channel_count: number;
  total_packets: number;
  decrypted_packets: number;
  undecrypted_packets: number;
  total_dms: number;
  total_channel_messages: number;
  total_outgoing: number;
  contacts_heard: ContactActivityCounts;
  repeaters_heard: ContactActivityCounts;
  known_channels_active: ContactActivityCounts;
  path_hash_width: {
    total_packets: number;
    single_byte: number;
    double_byte: number;
    triple_byte: number;
    single_byte_pct: number;
    double_byte_pct: number;
    triple_byte_pct: number;
    /** True when only the most recent packets in the window were parsed. */
    truncated?: boolean;
  };
  region_scope: RegionScopeStats;
  multibyte_rollout: MultibyteRolloutStats;
  packets_over_time: PacketsOverTime;
  noise_floor: NoiseFloorHistoryStats;
  repeater_clock_drift: RepeaterClockDriftStats;
  /** Null until the live feed is enabled or has mirrored at least one message. */
  live_compare: LiveCompareStats | null;
}

// ---------------------------------------------------------------------------
// Live feed comparison (live.meshcore.ca / CoreScope)
// ---------------------------------------------------------------------------

export interface LiveFeedStatus {
  enabled: boolean;
  url: string;
  region: string;
  channels: string[];
  poll_interval: number;
  syncing: boolean;
  last_sync_started_at: number | null;
  last_sync_completed_at: number | null;
  last_success_at: number | null;
  last_error: string | null;
  /** Set when the last sync completed but degraded (packet feed partly or wholly unavailable). */
  last_warning: string | null;
  /** Messages checked by the last sync. */
  last_fetched: number;
  /** Rows the last sync inserted or refreshed. */
  last_changed: number;
  /** True when the last sync walked the whole lookback window instead of only what changed. */
  last_sync_full: boolean;
  mirrored_messages: number;
  /** Configured entries that matched no channel key on this node. */
  unresolved_channels: string[];
  /** The last few sync events, timestamped, oldest first. */
  recent_log: string[];
  /** 'packets' = remote packets decrypted locally (any channel with a key); 'channel_messages' = the instance's own decryption. */
  source: 'packets' | 'channel_messages' | 'beacon';
}

export interface LiveCompareCounts {
  both: number;
  node_only: number;
  live_only: number;
}

export interface LiveCompareChannelCounts extends LiveCompareCounts {
  channel_name: string;
  channel_key: string | null;
}

export interface LiveCompareBucket extends LiveCompareCounts {
  timestamp: number;
}

export interface LiveCompareStats {
  status: LiveFeedStatus;
  both: number;
  node_only: number;
  live_only: number;
  /** Share of what the live feed saw that this node also heard. */
  node_coverage_pct: number | null;
  /** Share of what this node heard that the live feed also saw. */
  live_coverage_pct: number | null;
  channels: LiveCompareChannelCounts[];
  bucket_seconds: number;
  over_time: LiveCompareBucket[];
}

export type LiveCompareSource = 'both' | 'node' | 'live';

export interface LiveCompareMessage {
  key: string;
  source: LiveCompareSource;
  /** The remote packet hash when the live feed saw the message. */
  packet_hash: string | null;
  channel_key: string | null;
  channel_name: string | null;
  sender: string | null;
  /** Full stored text, including the "Sender: " prefix. */
  text: string;
  sender_timestamp: number | null;
  /** Earliest time either side saw the message. */
  seen_at: number;
  outgoing: boolean;
  message_id: number | null;
  node_received_at: number | null;
  node_path_count: number | null;
  live_first_seen: number | null;
  live_last_seen: number | null;
  live_repeats: number | null;
  live_observers: string[];
  live_hops: number | null;
  live_snr: number | null;
}

export interface LiveCompareMessagesResponse {
  window: StatsWindow;
  messages: LiveCompareMessage[];
  total: number;
  counts: LiveCompareCounts;
}

export interface LiveFeedRegion {
  code: string;
  label: string;
}

export interface LiveFeedRegionsResponse {
  url: string;
  regions: LiveFeedRegion[];
}

/** A node on a message's journey: sender, relay, observer, or this radio. */
export interface LiveTraceNode {
  public_key: string | null;
  name: string | null;
  lat: number | null;
  lon: number | null;
  /** This node holds the key as a contact. */
  known_locally: boolean;
  /** A contact this node has a learned zero-hop route to. */
  direct_neighbour: boolean;
}

export interface LiveTraceHop {
  /** The hop's hash bytes as hex, as carried in the packet. */
  prefix: string;
  /** Best identity; null when nobody matches. */
  node: LiveTraceNode | null;
  ambiguous: boolean;
  candidates: LiveTraceNode[];
  identified_by: 'live' | 'node' | null;
}

/** One reception of the message: by an observer feeding the instance, or by this node. */
export interface LiveTraceRoute {
  kind: 'observer' | 'node';
  receiver: LiveTraceNode | null;
  region: string | null;
  heard_at: number | null;
  snr: number | null;
  rssi: number | null;
  hops: LiveTraceHop[];
  /** This observation's page on the live feed instance; null for this node's receptions. */
  live_url: string | null;
}

export interface LiveCompareTrace {
  packet_hash: string | null;
  live_url: string | null;
  message_id: number | null;
  heard_by_node: boolean;
  outgoing: boolean;
  sender: LiveTraceNode | null;
  self_node: LiveTraceNode | null;
  live_first_seen: number | null;
  live_last_seen: number | null;
  live_repeats: number | null;
  /** This node's receptions first, then the observers', each oldest first. */
  routes: LiveTraceRoute[];
  live_error: string | null;
  live_warning: string | null;
  fetched_at: number;
}

/** Contact-level multibyte path adoption (nodes, not traffic). */
export interface MultibyteRolloutStats {
  contacts_with_route: number;
  contacts_multibyte: number;
  single_byte: number;
  double_byte: number;
  triple_byte: number;
  repeaters_with_route: number;
  repeaters_multibyte: number;
}

// ---------------------------------------------------------------------------
// Node stats page
//
// One page, one node, one window selector. The response is a bag of independent
// optional sections rather than a fixed shape: adding a stat later means adding
// a field here and a component on the page, and never touching the sections
// already in it. A section with nothing to say is null and is omitted.
// ---------------------------------------------------------------------------

/** One bucket of the detailed drift series, with the spread inside it. */
export interface ClockDriftBand {
  bucket_start: number;
  /** Best (largest, least-delayed) reading in the bucket. */
  drift_seconds: number;
  min_drift_seconds: number;
  max_drift_seconds: number;
  sample_count: number;
  reading_count: number;
  direct_reading_count: number;
}

/** A discontinuity between consecutive readings — a clock being *set*. */
export interface ClockDriftStep {
  at: number;
  from_drift_seconds: number;
  to_drift_seconds: number;
  /** Signed; positive means the clock moved forward. */
  delta_seconds: number;
  /** Time between the two readings — a jump across a long gap is weaker evidence. */
  gap_seconds: number;
}

/**
 * Readings grouped by the hop count they arrived over. Propagation delay only
 * biases a reading negative, so a mean falling away as hops rise is that bias
 * made visible.
 */
export interface ClockDriftHopBucket {
  path_len: number;
  reading_count: number;
  mean_drift_seconds: number;
  min_drift_seconds: number;
  max_drift_seconds: number;
}

export interface NodeClockDriftStats extends ClockDriftSummary {
  series: ClockDriftBand[];
  /** Largest first. */
  steps: ClockDriftStep[];
  histogram: ClockDriftHistogramBin[];
  hop_breakdown: ClockDriftHopBucket[];
}

export interface NodeStatsResponse {
  public_key: string;
  name: string | null;
  type: number;
  window: StatsWindow;
  /** Seconds the window covers; null for the unbounded 'all'. */
  window_seconds: number | null;
  generated_at: number;
  /** Null when this node's clock has never been measured. */
  clock_drift: NodeClockDriftStats | null;
  /** Owner info and notes; always present, since the section edits it. */
  owner: ContactOwnerInfo | null;
}

export interface ContactOwnerHint {
  kind: 'callsign' | 'email' | 'handle' | 'url';
  value: string;
  source: 'name' | 'owner_info' | 'notes';
}

/**
 * Who runs a node. `firmware_*` is what the node itself reported (repeater /
 * room `owner.info`) and only a fetch writes it; `notes` is the operator's own
 * text and only a person writes it.
 */
export interface ContactOwnerInfo {
  public_key: string;
  firmware_owner_info: string | null;
  firmware_version: string | null;
  /** Last time the node answered an owner-info request. */
  fetched_at: number | null;
  /** Last time a request was tried, answered or not. */
  attempted_at: number | null;
  attempt_status: 'ok' | 'no_reply' | 'login_failed' | 'error' | string | null;
  notes: string;
  notes_updated_at: number | null;
  /** When the owner was last marked as contacted. */
  notified_at: number | null;
  hints: ContactOwnerHint[];
}

export interface ContactOwnerUpdate {
  notes?: string;
  /** true stamps notified_at with now, false clears it. */
  notified?: boolean;
}

/** An extra MeshCore identity this server receives direct messages for. */
export interface Identity {
  public_key: string;
  name: string;
  enabled: boolean;
  /** Receives without acknowledging or advertising: another node holds this key. */
  listen_only: boolean;
  created_at: number;
  last_advert_at: number | null;
  message_count: number;
  unread_count: number;
}

export interface IdentitiesResponse {
  identities: Identity[];
  /** The connected radio cannot acknowledge or advertise (firmware < v1.16.0). */
  raw_packet_unsupported: boolean;
  key_export_enabled: boolean;
}

export interface IdentityMessage {
  id: number;
  identity_key: string;
  contact_key: string;
  sender_name: string | null;
  text: string;
  sender_timestamp: number;
  received_at: number;
  path: string | null;
  path_len: number | null;
  rssi: number | null;
  snr: number | null;
  /** Sent from this identity. contact_key and sender_name are then the recipient. */
  outgoing: boolean;
  /** Incoming: our acknowledgement. Outgoing: delivery (`waiting` = on the air, no answer yet). */
  ack_state:
    | 'pending'
    | 'sent'
    | 'failed'
    | 'unsupported'
    | 'listen_only'
    | 'recovered'
    | 'waiting'
    | 'delivered'
    | 'undelivered';
  read: boolean;
}

export interface OwnerOutreachItem {
  public_key: string;
  name: string | null;
  type: number;
  issue: 'clock_drift' | 'unset_clock';
  /** Newest reading; positive = node ahead of this server. */
  drift_seconds: number;
  severity: DriftSeverity;
  readings: number;
  last_observed_at: number;
  /** Marked contacted within the lookback, so give them time. */
  recently_notified: boolean;
  owner: ContactOwnerInfo;
}

export interface OwnerOutreachResponse {
  generated_at: number;
  lookback_seconds: number;
  threshold_seconds: number;
  min_readings: number;
  nodes_measured: number;
  median_drift_seconds: number | null;
  /** The mesh-wide median is itself off, so this server's clock is the likelier culprit. */
  server_clock_suspect: boolean;
  items: OwnerOutreachItem[];
}

/** The node stats page defaults wider than the mesh snapshot — a trend needs lever arm. */
export const NODE_STATS_DEFAULT_WINDOW: StatsWindow = '1M';

// ---------------------------------------------------------------------------
// Bots workspace
// ---------------------------------------------------------------------------

export interface BotUiTrigger {
  kind: 'keyword' | 'cron';
  spec: string;
}

interface BotSettingsSchemaFieldBase {
  key: string;
  label: string;
  default?: unknown;
  help?: string;
  show_when?: { key: string; value: string };
}

export interface BotSettingsValueField extends BotSettingsSchemaFieldBase {
  /**
   * `textarea`: multi-line text. `section`: a heading that groups the fields after it (no value).
   * `contact_list`: a list of contact public keys (or prefixes, or `*`), added one at a time.
   */
  type:
    | 'text'
    | 'textarea'
    | 'contact_list'
    | 'password'
    | 'int'
    | 'float'
    | 'number'
    | 'bool'
    | 'select'
    | 'url'
    | 'section';
  min?: number;
  max?: number;
  /** `description`, when present, is shown under a select for the chosen option. */
  options?: { value: string; label: string; description?: string }[];
}

export interface BotSettingsGeneratedUrlField extends BotSettingsSchemaFieldBase {
  type: 'generated_url';
  template: string;
  warning?: string;
  copy_label?: string;
  testable?: boolean;
  test_label?: string;
}

export type BotSettingsSchemaField = BotSettingsValueField | BotSettingsGeneratedUrlField;

/** `all` / `none` / an allow- or deny-list of conversation keys. */
export type BotScopeSelection = 'all' | 'none' | { only?: string[]; except?: string[] };

export interface Bot {
  id: string;
  name: string;
  category: string;
  description: string;
  /** The few extra lines under the one-liner, shown on the editor's Settings tab. */
  long_description: string;
  code: string;
  enabled: boolean;
  admin_only: boolean;
  respond_to_dms: boolean;
  /** Still answers, but help / bots and the tinyllm notes never list it. */
  private: boolean;
  /**
   * Where the bot listens. `rooms` is absent on scopes written before rooms
   * existed, which the backend reads as no room: rooms are opt-in, and a new
   * bot starts with an empty pick list.
   */
  scope: { channels: BotScopeSelection; rooms?: BotScopeSelection };
  cooldown_seconds: number;
  per_user_cooldown_seconds: number;
  queue_threshold_seconds: number;
  /** How long one run may take before the engine stops it (1-120 s). */
  timeout_seconds: number;
  settings_schema: BotSettingsSchemaField[];
  settings: Record<string, unknown>;
  ui_triggers: BotUiTrigger[];
  builtin_key: string | null;
  builtin_version: string | null;
  modified: boolean;
  last_error: string | null;
  sort_order: number;
  created_at: number;
  updated_at: number;
  declared_keywords: string[];
  declared_crons: string[];
  declared_events: string[];
  declared_webhooks: string[];
  listens_to_all_messages?: boolean;
  is_legacy: boolean;
  load_error: string | null;
  runs_24h: number;
  /** False for built-ins that can be disabled but not deleted (the `bots` bot). */
  deletable: boolean;
}

export interface BotUpdatePayload {
  name?: string;
  category?: string;
  description?: string;
  long_description?: string;
  code?: string;
  enabled?: boolean;
  admin_only?: boolean;
  respond_to_dms?: boolean;
  private?: boolean;
  scope?: Bot['scope'];
  cooldown_seconds?: number;
  per_user_cooldown_seconds?: number;
  queue_threshold_seconds?: number;
  timeout_seconds?: number;
  settings?: Record<string, unknown>;
  ui_triggers?: BotUiTrigger[];
}

export interface BotLibraryEntry {
  key: string;
  name: string;
  category: string;
  description: string;
  long_description: string;
  version: string;
  installed: boolean;
}

export interface BotRun {
  id: number;
  bot_id: string;
  bot_name: string;
  started_at: number;
  duration_ms: number | null;
  trigger: string;
  sender_name: string | null;
  sender_key: string | null;
  channel_key: string | null;
  channel_name: string | null;
  is_dm: boolean;
  result: string;
  replies: number;
  error: string | null;
  test_run: boolean;
}

export interface BotTestResponse {
  matched: boolean;
  trigger: string | null;
  duration_ms: number;
  replies: {
    is_dm: boolean;
    destination: string | null;
    channel_key: string | null;
    text: string;
    region: string | null;
  }[];
  error: string | null;
  logs: string[];
}

export interface BotSchedule {
  id: string;
  label: string;
  cron: string;
  channel_key: string;
  flood_scope: string | null;
  message: string;
  enabled: boolean;
  last_run_at: number | null;
  last_result: string | null;
  created_at: number;
  next_run_at: number | null;
  channel_name: string | null;
}

export interface BotFeed {
  id: string;
  name: string;
  feed_type: 'rss' | 'api';
  url: string;
  channel_key: string;
  interval_seconds: number;
  format: string;
  items_path: string | null;
  enabled: boolean;
  last_item_id: string | null;
  last_check_at: number | null;
  last_error: string | null;
  error_count: number;
  items_posted: number;
  max_posts_per_check: number;
  created_at: number;
  channel_name: string | null;
}

export interface BotAdminUser {
  public_key: string;
  name: string;
}

export interface BotEngineSettings {
  command_prefix: string;
  require_prefix: boolean;
  mention_mode: 'also' | 'only' | 'off';
  global_reply_seconds: number;
  per_user_seconds: number;
  tx_spacing_seconds: number;
  max_response_hops: number;
  default_language: string;
  auto_detect_language: boolean;
  banned_users: string[];
  profanity_mode: 'off' | 'censor' | 'drop';
  admin_users: BotAdminUser[];
  /** How to reach whoever runs these bots; `!author` / `!source` answer with it. */
  author_contact: string;
}

/** One model file the tinyllm bot has downloaded to the server. */
export interface LlmDownload {
  folder: string;
  filename: string;
  name: string;
  size_bytes: number;
  /** An unfinished download left behind. */
  partial: boolean;
  loaded: boolean;
  /** Being downloaded or loaded right now. */
  active: boolean;
  /** Enabled bots set to this model; it cannot be deleted while there are any. */
  used_by: string[];
}

export interface LlmDownloads {
  models: LlmDownload[];
  free_bytes: number | null;
}

export interface BotEngineStatus {
  settings: BotEngineSettings;
  disabled_until_restart: boolean;
  disabled_by_env: boolean;
  total_bots: number;
  enabled_bots: number;
  erroring_bots: number;
  runs_24h: number;
}

export interface BotLogEntry {
  timestamp: number;
  level: string;
  source: string;
  message: string;
}

export interface BotStatsRanked {
  label: string;
  count: number;
}

export interface BotStats {
  runs: number;
  replies: number;
  reply_rate: number;
  errors: number;
  unique_users: number;
  avg_duration_ms: number;
  top_bots: BotStatsRanked[];
  top_channels: BotStatsRanked[];
  top_users: BotStatsRanked[];
  error_bots: BotStatsRanked[];
  runs_by_hour: { timestamp: number; count: number }[];
}

// ---------------------------------------------------------------------------
// AI assistant (backend: app/assistant/, routes /api/assistant/*)
// ---------------------------------------------------------------------------

export type AssistantEffort = 'low' | 'medium' | 'high' | 'xhigh' | 'max';

export type AssistantProvider = 'claude' | 'deepseek' | 'gemini';
/** 'account': spend the signed-in DeepSeek account's balance; 'api_key': a DeepSeek API key. */
export type AssistantDeepSeekAuth = 'account' | 'api_key';

export interface AssistantSettings {
  provider: AssistantProvider;
  /** Claude model. */
  model: string;
  /** Claude effort. */
  effort: AssistantEffort;
  require_approval: boolean;
  max_tool_rounds: number;
  custom_instructions: string;
  api_key_set: boolean;
  api_key_from_env: boolean;
  deepseek_model: string;
  deepseek_auth: AssistantDeepSeekAuth;
  deepseek_api_key_set: boolean;
  deepseek_api_key_from_env: boolean;
  deepseek_account_signed_in: boolean;
  deepseek_account_label: string;
  gemini_model: string;
  gemini_api_key_set: boolean;
  /** GEMINI_API_KEY or GOOGLE_API_KEY is set in the server environment. */
  gemini_api_key_from_env: boolean;
  /** Whether the selected provider has a credential to call with. */
  ready: boolean;
}

export interface AssistantDeepSeekLoginStatus {
  status: 'idle' | 'pending' | 'signed_in' | 'failed' | 'expired';
  authorize_url: string | null;
  redirect_uri: string | null;
  expires_at: number | null;
  error: string | null;
  account_label: string;
}

export interface AssistantSettingsUpdate {
  provider?: AssistantProvider;
  model?: string;
  effort?: AssistantEffort;
  require_approval?: boolean;
  max_tool_rounds?: number;
  custom_instructions?: string;
  /** Empty string clears the stored key. */
  api_key?: string;
  deepseek_model?: string;
  deepseek_auth?: AssistantDeepSeekAuth;
  /** Empty string clears the stored key. */
  deepseek_api_key?: string;
  gemini_model?: string;
  /** Empty string clears the stored key. */
  gemini_api_key?: string;
}

export interface AssistantConversationSummary {
  id: string;
  title: string;
  origin: 'chat' | 'task';
  task_id: string | null;
  created_at: number;
  updated_at: number;
}

/** A provider-format content block, stored verbatim (text, tool_use, tool_result, thinking, ...). */
export interface AssistantContentBlock {
  type: string;
  text?: string;
  id?: string;
  name?: string;
  input?: Record<string, unknown>;
  tool_use_id?: string;
  content?: unknown;
  is_error?: boolean;
  [key: string]: unknown;
}

export interface AssistantMessageRecord {
  id: number;
  role: 'user' | 'assistant';
  content: AssistantContentBlock[];
  created_at: number;
  /** Provider that wrote an assistant turn; "stop" marks the note left by a stopped answer. */
  provider?: string | null;
}

export interface AssistantPendingToolCall {
  id: string;
  name: string;
  input: Record<string, unknown>;
  summary: string;
  needs_approval: boolean;
}

export interface AssistantConversation extends AssistantConversationSummary {
  messages: AssistantMessageRecord[];
  pending_tool_calls: AssistantPendingToolCall[];
  busy: boolean;
  /** The last answer failed or was cut short and can be retried. */
  can_continue: boolean;
}

export interface AssistantTask {
  id: string;
  name: string;
  kind: 'message' | 'prompt';
  cron: string | null;
  run_at: number | null;
  timezone: string;
  target_type: 'channel' | 'contact' | null;
  target_key: string | null;
  target_name: string | null;
  text: string | null;
  prompt: string | null;
  enabled: boolean;
  next_run_at: number | null;
  last_run_at: number | null;
  last_result: string | null;
  last_conversation_id: string | null;
  created_at: number;
}

export interface AssistantTaskCreate {
  name: string;
  kind: 'message' | 'prompt';
  cron?: string | null;
  run_at?: number | null;
  timezone: string;
  target_type?: 'channel' | 'contact' | null;
  target_key?: string | null;
  text?: string | null;
  prompt?: string | null;
  enabled?: boolean;
}
