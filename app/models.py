from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.bot_scope import default_bot_scope
from app.path_utils import normalize_contact_route, normalize_route_override
from app.send_attempts import (
    DEFAULT_MAX_MESSAGE_RETRIES,
    MAX_MESSAGE_RETRIES,
    MIN_MESSAGE_RETRIES,
)

# Live feed comparison defaults (also mirrored in frontend/src/types.ts).
DEFAULT_LIVE_FEED_URL = "https://live.meshcore.ca"
DEFAULT_LIVE_FEED_CHANNEL = "Public"
# Setting entry meaning "every channel this node knows" (its keys are what let
# us decrypt the remote packet feed, so this covers private channels too).
ALL_LIVE_FEED_CHANNELS = "*"
DEFAULT_LIVE_FEED_POLL_INTERVAL = 900
MIN_LIVE_FEED_POLL_INTERVAL = 60
MAX_LIVE_FEED_POLL_INTERVAL = 86400

# Valid MeshCore contact types: 0=unknown, 1=client, 2=repeater, 3=room, 4=sensor.
# Corrupted radio data can produce values outside this range.
_VALID_CONTACT_TYPES = frozenset({0, 1, 2, 3, 4})


class ContactRoute(BaseModel):
    """A normalized contact route."""

    path: str = Field(description="Hex-encoded path bytes (empty string for direct/flood)")
    path_len: int = Field(description="Hop count (-1=flood, 0=direct, >0=explicit route)")
    path_hash_mode: int = Field(
        description="Path hash mode (-1=flood, 0=1-byte, 1=2-byte, 2=3-byte hop identifiers)"
    )


class ContactUpsert(BaseModel):
    """Typed write contract for contacts persisted to SQLite."""

    public_key: str = Field(description="Public key (64-char hex)")
    name: str | None = None
    type: int = 0
    flags: int = 0
    direct_path: str | None = None
    direct_path_len: int | None = None
    direct_path_hash_mode: int | None = None
    direct_path_updated_at: int | None = None
    route_override_path: str | None = None
    route_override_len: int | None = None
    route_override_hash_mode: int | None = None
    last_advert: int | None = None
    lat: float | None = None
    lon: float | None = None
    last_seen: int | None = None
    on_radio: bool | None = None
    last_contacted: int | None = None
    first_seen: int | None = None

    @classmethod
    def from_contact(cls, contact: Contact, **changes) -> ContactUpsert:
        return cls.model_validate(
            {
                **contact.model_dump(exclude={"last_read_at"}),
                **changes,
            }
        )

    @classmethod
    def from_radio_dict(
        cls, public_key: str, radio_data: dict, on_radio: bool = False
    ) -> ContactUpsert:
        """Convert radio contact data to the contact-row write shape."""
        direct_path, direct_path_len, direct_path_hash_mode = normalize_contact_route(
            radio_data.get("out_path"),
            radio_data.get("out_path_len", -1),
            radio_data.get(
                "out_path_hash_mode",
                -1 if radio_data.get("out_path_len", -1) == -1 else 0,
            ),
        )
        # Clamp invalid contact types to 0 (unknown) — corrupted radio data
        # can produce values like 111 or 240 that break downstream branching.
        raw_type = radio_data.get("type", 0)
        contact_type = raw_type if raw_type in _VALID_CONTACT_TYPES else 0

        # Null out impossible coordinates — the contact is still ingested,
        # but garbage lat/lon (e.g. 1953.7) is discarded rather than stored.
        lat = radio_data.get("adv_lat")
        lon = radio_data.get("adv_lon")
        if lat is not None and not (-90 <= lat <= 90):
            lat = None
        if lon is not None and not (-180 <= lon <= 180):
            lon = None

        return cls(
            public_key=public_key,
            name=radio_data.get("adv_name"),
            type=contact_type,
            flags=radio_data.get("flags", 0),
            direct_path=direct_path,
            direct_path_len=direct_path_len,
            direct_path_hash_mode=direct_path_hash_mode,
            lat=lat,
            lon=lon,
            last_advert=radio_data.get("last_advert"),
            on_radio=on_radio,
        )


class Contact(BaseModel):
    public_key: str = Field(description="Public key (64-char hex)")
    name: str | None = None
    type: int = 0  # 0=unknown, 1=client, 2=repeater, 3=room, 4=sensor
    flags: int = 0
    direct_path: str | None = None
    direct_path_len: int = -1
    direct_path_hash_mode: int = -1
    direct_path_updated_at: int | None = None
    route_override_path: str | None = None
    route_override_len: int | None = None
    route_override_hash_mode: int | None = None
    last_advert: int | None = None
    lat: float | None = None
    lon: float | None = None
    last_seen: int | None = None
    on_radio: bool = False
    favorite: bool = False
    mcmp_enabled: bool = False  # Opt-in: MCMP-compress outbound messages to this contact
    # Compression transport when enabled: 2 = mcmp2:, 3 = mcmp3: container,
    # 4 = MCOtxt (mct:). One column because the schemes are mutually exclusive.
    mcmp_version: int = 2
    # Which codec an outbound photo uses: "ie4" (AVIF/JPEG fragments) or "aeic"
    # (the neural codec, carried as aei1: basE91 text). See app/imaging/aeic/.
    image_codec: str = "ie4"
    # Whether image/voice fetch requests we start go out as rmt1: text messages
    # rather than raw packets. On by default: it is the only transport that works
    # on firmware without CMD_SEND_RAW_DATA, and a node that has it loses only
    # airtime. Replies always mirror the request, whatever this says. Costs ~2.5x
    # the airtime. See app/services/raw_media_text.py.
    raw_media_text_transport: bool = True
    last_contacted: int | None = None  # Last time we sent/received a message
    last_read_at: int | None = None  # Server-side read state tracking
    first_seen: int | None = None
    effective_route: ContactRoute | None = None
    effective_route_source: Literal["override", "direct", "flood"] = "flood"
    direct_route: ContactRoute | None = None
    route_override: ContactRoute | None = None

    def model_post_init(self, __context) -> None:
        direct_path, direct_path_len, direct_path_hash_mode = normalize_contact_route(
            self.direct_path,
            self.direct_path_len,
            self.direct_path_hash_mode,
        )
        self.direct_path = direct_path or None
        self.direct_path_len = direct_path_len
        self.direct_path_hash_mode = direct_path_hash_mode

        route_override_path, route_override_len, route_override_hash_mode = (
            normalize_route_override(
                self.route_override_path,
                self.route_override_len,
                self.route_override_hash_mode,
            )
        )
        self.route_override_path = route_override_path or None
        self.route_override_len = route_override_len
        self.route_override_hash_mode = route_override_hash_mode
        if (
            route_override_path is not None
            and route_override_len is not None
            and route_override_hash_mode is not None
        ):
            self.route_override = ContactRoute(
                path=route_override_path,
                path_len=route_override_len,
                path_hash_mode=route_override_hash_mode,
            )
        else:
            self.route_override = None

        if direct_path_len >= 0:
            self.direct_route = ContactRoute(
                path=direct_path,
                path_len=direct_path_len,
                path_hash_mode=direct_path_hash_mode,
            )
        else:
            self.direct_route = None

        path, path_len, path_hash_mode = self.effective_route_tuple()
        if self.has_route_override():
            self.effective_route_source = "override"
        elif self.direct_route is not None:
            self.effective_route_source = "direct"
        else:
            self.effective_route_source = "flood"
        self.effective_route = ContactRoute(
            path=path,
            path_len=path_len,
            path_hash_mode=path_hash_mode,
        )

    def has_route_override(self) -> bool:
        return self.route_override_len is not None

    def effective_route_tuple(self) -> tuple[str, int, int]:
        if self.has_route_override():
            return normalize_contact_route(
                self.route_override_path,
                self.route_override_len,
                self.route_override_hash_mode,
            )
        if self.direct_path_len >= 0:
            return normalize_contact_route(
                self.direct_path,
                self.direct_path_len,
                self.direct_path_hash_mode,
            )
        return "", -1, -1

    def to_radio_dict(self) -> dict:
        """Convert to the dict format expected by meshcore radio commands.

        The radio API uses different field names (adv_name, out_path, etc.)
        than our database schema (name, direct_path, etc.).
        """
        effective_path, effective_path_len, effective_path_hash_mode = self.effective_route_tuple()
        return {
            "public_key": self.public_key,
            "adv_name": self.name or "",
            "type": self.type,
            "flags": self.flags,
            "out_path": effective_path,
            "out_path_len": effective_path_len,
            "out_path_hash_mode": effective_path_hash_mode,
            "adv_lat": self.lat if self.lat is not None else 0.0,
            "adv_lon": self.lon if self.lon is not None else 0.0,
            "last_advert": self.last_advert if self.last_advert is not None else 0,
        }

    def to_upsert(self, **changes) -> ContactUpsert:
        """Convert the stored contact to the repository's write contract."""
        return ContactUpsert.from_contact(self, **changes)


class CreateContactRequest(BaseModel):
    """Request to create a new contact."""

    public_key: str = Field(min_length=64, max_length=64, description="Public key (64-char hex)")
    name: str | None = Field(default=None, description="Display name for the contact")
    type: int = Field(
        default=0, ge=0, le=3, description="Contact type (0=unknown, 1=client, 2=repeater, 3=room)"
    )
    try_historical: bool = Field(
        default=False,
        description="Attempt to decrypt historical DM packets for this contact",
    )


class ContactRoutingOverrideRequest(BaseModel):
    """Request to set, force, or clear a contact routing override."""

    route: str = Field(
        description=(
            "Blank clears the override, "
            '"-1" forces flood, "0" forces direct, and explicit routes are '
            "comma-separated 1/2/3-byte hop hex values"
        )
    )


# Contact type constants
CONTACT_TYPE_REPEATER = 2
CONTACT_TYPE_ROOM = 3


class ContactAdvertPath(BaseModel):
    """A unique advert path observed for a contact."""

    path: str = Field(description="Hex-encoded routing path (empty string for direct)")
    path_len: int = Field(description="Number of hops in the path")
    next_hop: str | None = Field(
        default=None,
        description="First hop toward us as a full hop identifier, or null for direct",
    )
    first_seen: int = Field(description="Unix timestamp of first observation")
    last_seen: int = Field(description="Unix timestamp of most recent observation")
    heard_count: int = Field(description="Number of times this unique path was heard")


class ContactAdvertPathSummary(BaseModel):
    """Recent unique advertisement paths for a single contact."""

    public_key: str = Field(description="Contact public key (64-char hex)")
    paths: list[ContactAdvertPath] = Field(
        default_factory=list, description="Most recent unique advert paths"
    )


class ContactNameHistory(BaseModel):
    """A historical name used by a contact."""

    name: str
    first_seen: int
    last_seen: int


class ContactActiveRoom(BaseModel):
    """A channel where a contact has been active."""

    channel_key: str
    channel_name: str
    message_count: int


class NearestRepeater(BaseModel):
    """A repeater that has relayed a contact's advertisements."""

    public_key: str
    name: str | None = None
    path_len: int
    last_seen: int
    heard_count: int


class ClockDriftSample(BaseModel):
    """One bucket of a contact's clock-drift series."""

    bucket_start: int = Field(description="Unix timestamp for the start of the bucket")
    drift_seconds: int = Field(
        description=(
            "Sender clock minus our receive clock, in seconds. Positive means the node "
            "is ahead of this server. The largest (least propagation-delayed) reading in "
            "the bucket."
        )
    )
    sample_count: int = Field(description="Advert arrivals folded into this bucket")
    path_len: int = Field(description="Hops on the arrival this bucket's drift came from")


class ClockDriftSummary(BaseModel):
    """Scalar clock-drift figures for one node over one window.

    Shared by the contact info pane (``ContactClockDrift``) and the node stats
    page (``NodeClockDriftStats``), which differ only in how much series detail
    they carry. Every field is relative to this server's clock -- see
    ``app/clock_drift.py`` for the sign convention and the two biases
    (propagation delay, our own clock) baked into the measurement.
    """

    latest_drift_seconds: int = Field(description="Most recent measured offset, in seconds")
    latest_observed_at: int = Field(description="When that reading was taken (our clock)")
    latest_advert_timestamp: int = Field(description="Sender clock from that reading")
    latest_path_len: int = Field(description="Hops on the arrival that produced it")
    severity: str = Field(description="Band for the latest reading: in_sync/minor/major/severe")
    clock_unset: bool = Field(
        description=(
            "True when the latest advert timestamp predates 2001 -- the node's clock was "
            "never set rather than merely wrong, so the drift figure is not a drift"
        )
    )
    window_seconds: int = Field(description="Span the statistics below were computed over")
    first_observed_at: int = Field(description="Oldest reading retained for this contact")
    sample_count: int = Field(description="Advert arrivals measured in the window")
    bucket_count: int = Field(description="Buckets in the window (the series length)")
    direct_sample_count: int = Field(
        description=(
            "Buckets whose reading came from a zero-hop arrival. These carry almost no "
            "propagation delay, so they are the trustworthy ones"
        )
    )
    min_drift_seconds: int
    max_drift_seconds: int
    mean_drift_seconds: float
    drift_rate_seconds_per_day: float | None = Field(
        default=None,
        description=(
            "Least-squares trend in seconds of drift per day, or null when too few "
            "samples span too little time to prove one. Separates a clock set wrong once "
            "(near zero) from an oscillator walking away (large). Measured over the "
            "segment since the clock was last set when there is one -- see "
            "``rate_since_last_step``"
        ),
    )
    rate_since_last_step: bool = Field(
        default=False,
        description=(
            "True when the trend covers only the readings after the most recent step "
            "change. A fit across a clock that keeps being reset averages the sawtooth "
            "away and reports a badly drifting node as steady, so it is refitted -- but "
            "over a shorter span, which is worth saying out loud"
        ),
    )
    step_count: int = Field(
        default=0,
        description=(
            "Discontinuities in the window -- times the clock was set rather than "
            "drifting. Non-zero means a resync has not been holding"
        ),
    )
    bucket_seconds: int = Field(description="Width of each returned sample bucket")


class ContactClockDrift(ClockDriftSummary):
    """Drift summary plus a compact series, for the contact info pane."""

    samples: list[ClockDriftSample] = Field(default_factory=list)


class ContactAnalyticsHourlyBucket(BaseModel):
    """A single hourly activity bucket for contact analytics."""

    bucket_start: int = Field(description="Unix timestamp for the start of the hour bucket")
    last_24h_count: int = 0
    last_week_average: float = 0
    all_time_average: float = 0


class ContactAnalyticsWeeklyBucket(BaseModel):
    """A single weekly activity bucket for contact analytics."""

    bucket_start: int = Field(description="Unix timestamp for the start of the 7-day bucket")
    message_count: int = 0


class ContactAnalytics(BaseModel):
    """Unified contact analytics payload for keyed and name-only lookups."""

    lookup_type: Literal["contact", "name"]
    name: str
    contact: Contact | None = None
    name_first_seen_at: int | None = None
    name_history: list[ContactNameHistory] = Field(default_factory=list)
    dm_message_count: int = 0
    channel_message_count: int = 0
    includes_direct_messages: bool = False
    most_active_rooms: list[ContactActiveRoom] = Field(default_factory=list)
    advert_paths: list[ContactAdvertPath] = Field(default_factory=list)
    advert_frequency: float | None = Field(
        default=None,
        description="Advert observations per hour (includes multi-path arrivals of same advert)",
    )
    nearest_repeaters: list[NearestRepeater] = Field(default_factory=list)
    clock_drift: ContactClockDrift | None = Field(
        default=None,
        description="Clock drift measured from advert timestamps; null when never measured",
    )
    hourly_activity: list[ContactAnalyticsHourlyBucket] = Field(default_factory=list)
    weekly_activity: list[ContactAnalyticsWeeklyBucket] = Field(default_factory=list)


class Channel(BaseModel):
    key: str = Field(description="Channel key (32-char hex)")
    name: str
    is_hashtag: bool = False
    on_radio: bool = False
    flood_scope_override: str | None = Field(
        default=None,
        description=(
            "Per-channel outbound flood scope override, tri-state: null = inherit the "
            "global app setting; '*' (UNSCOPED_OVERRIDE_MARKER) = force unscoped/plain "
            "flood even over a scoped global; a region name (e.g. '#Esperance') = scope "
            "this channel."
        ),
    )
    path_hash_mode_override: int | None = Field(
        default=None,
        description="Per-channel path hash mode override (0=1-byte, 1=2-byte, 2=3-byte, null = use radio default)",
    )
    last_read_at: int | None = None  # Server-side read state tracking
    favorite: bool = False
    muted: bool = False
    mcmp_enabled: bool = False  # Opt-in: MCMP-compress outbound messages to this channel
    # Compression transport when enabled: 2 = mcmp2:, 3 = mcmp3: container,
    # 4 = MCOtxt (mct:). One column because the schemes are mutually exclusive.
    mcmp_version: int = 2
    # Which codec an outbound photo uses: "ie4" (AVIF/JPEG fragments) or "aeic"
    # (the neural codec, carried as aei1: basE91 text). See app/imaging/aeic/.
    image_codec: str = "ie4"
    # Whether image/voice fetch requests we start go out as rmt1: text messages
    # rather than raw packets. On by default: it is the only transport that works
    # on firmware without CMD_SEND_RAW_DATA, and a node that has it loses only
    # airtime. Replies always mirror the request, whatever this says. Costs ~2.5x
    # the airtime. See app/services/raw_media_text.py.
    raw_media_text_transport: bool = True


class ChannelMessageCounts(BaseModel):
    """Time-windowed message counts for a channel."""

    last_1h: int = 0
    last_24h: int = 0
    last_48h: int = 0
    last_7d: int = 0
    all_time: int = 0


class ChannelTopSender(BaseModel):
    """A top sender in a channel over the last 24 hours."""

    sender_name: str
    sender_key: str | None = None
    message_count: int


class PathHashWidthStats(BaseModel):
    """Hop byte width distribution for parsed raw packets."""

    total_packets: int = 0
    single_byte: int = 0
    double_byte: int = 0
    triple_byte: int = 0
    single_byte_pct: float = 0.0
    double_byte_pct: float = 0.0
    triple_byte_pct: float = 0.0
    truncated: bool = Field(
        default=False,
        description=(
            "True when the window held more packets than the scan cap and only the most "
            "recent ones were parsed — the shares are a recent sample, not the whole window."
        ),
    )


class ChannelDetail(BaseModel):
    """Comprehensive channel profile data."""

    channel: Channel
    message_counts: ChannelMessageCounts = Field(default_factory=ChannelMessageCounts)
    first_message_at: int | None = None
    unique_sender_count: int = 0
    top_senders_24h: list[ChannelTopSender] = Field(default_factory=list)
    path_hash_width_24h: PathHashWidthStats = Field(default_factory=PathHashWidthStats)


class MessagePath(BaseModel):
    """A single path that a message took to reach us."""

    path: str = Field(description="Hex-encoded routing path")
    received_at: int = Field(description="Unix timestamp when this path was received")
    path_len: int | None = Field(
        default=None,
        description="Hop count. None = legacy (infer as len(path)//2, i.e. 1-byte hops)",
    )
    rssi: int | None = Field(default=None, description="Last-hop RSSI in dBm")
    snr: float | None = Field(default=None, description="Last-hop SNR in dB")


class Message(BaseModel):
    id: int
    type: str = Field(description="PRIV or CHAN")
    conversation_key: str = Field(description="User pubkey for PRIV, channel key for CHAN")
    text: str
    sender_timestamp: int | None = None
    received_at: int
    paths: list[MessagePath] | None = Field(
        default=None, description="List of routing paths this message arrived via"
    )
    txt_type: int = 0
    signature: str | None = None
    sender_key: str | None = None
    outgoing: bool = False
    acked: int = 0
    sender_name: str | None = None
    channel_name: str | None = None
    packet_id: int | None = Field(
        default=None,
        description="Representative raw packet row ID when archival raw bytes exist",
    )
    transport_code: int | None = Field(
        default=None,
        description=(
            "Region scope transport code (uint16) when the message arrived via a "
            "TransportFlood/TransportDirect packet; None for unscoped (plain flood) messages"
        ),
    )
    region: str | None = Field(
        default=None,
        description="Resolved region name for the transport code, if it matched a known region",
    )
    compression: str | None = Field(
        default=None,
        description=(
            "Codec the body rode under ('mcmp2'/'mcmp3'/'mcotxt'), or None when it went as plain "
            "text. Always None for messages stored before compression tracking existed."
        ),
    )
    plain_bytes: int | None = Field(
        default=None, description="UTF-8 size of the plaintext body, when known"
    )
    wire_bytes: int | None = Field(
        default=None, description="UTF-8 size of the payload actually transmitted, when known"
    )
    payload_bytes: int | None = Field(
        default=None,
        description=(
            "Compressed-text segment the compression ratio is measured against. Equals "
            "wire_bytes for v2; excludes the container header for v3, matching meshcore-open."
        ),
    )
    send_attempts: int | None = Field(
        default=None,
        description=(
            "Transmissions made for an outgoing message (1 = sent once, no retry). None for "
            "incoming messages and for outgoing ones stored before attempt tracking existed."
        ),
    )
    send_max_attempts: int | None = Field(
        default=None,
        description=(
            "Attempt cap in force when this message was sent, so the displayed 'N of M' "
            "stays truthful after the user changes the setting"
        ),
    )
    send_state: str | None = Field(
        default=None,
        description=(
            "Outgoing send progress: 'sending' (retries still running), 'sent' (radio "
            "accepted it, nothing more scheduled), 'failed' (attempts exhausted unacked) "
            "or 'canceled' (user stopped it). Delivery is not a state -- it stays derived "
            "from acked > 0. None for incoming and legacy rows."
        ),
    )
    reactions: dict[str, int] | None = Field(
        default=None,
        description=(
            "Emoji reactions attached to this message (emoji -> count), MeshCore Open "
            "Advanced compatible. None when nobody reacted."
        ),
    )
    is_reaction: bool = Field(
        default=False,
        description=(
            "This row is itself a reaction payload (r:HHHH:II). Stored for echo dedup "
            "but hidden from every conversation surface."
        ),
    )
    recovered_at: int | None = Field(
        default=None,
        description=(
            "When a historical decrypt sweep recovered this message (wall-clock seconds). "
            "None for messages ingested live. ``received_at`` still holds the moment the "
            "packet was heard, so the message keeps its chronological place while unread "
            "state treats it as newly arrived."
        ),
    )


class MessagesAroundResponse(BaseModel):
    messages: list[Message]
    has_older: bool
    has_newer: bool


class MessageActionResponse(BaseModel):
    """Outcome of a per-message action: retry, cancel or delete."""

    status: str
    message_id: int
    message: Message | None = Field(
        default=None,
        description=(
            "The resulting row when the action produced one -- a channel retry with a "
            "fresh timestamp creates a new message, so this id differs from the one asked for"
        ),
    )
    stopped_pending_sends: bool = Field(
        default=False,
        description=(
            "Whether background retransmissions were still scheduled and have now been "
            "stopped. False means the send had already finished on its own; the message is "
            "marked cancelled either way."
        ),
    )


class ResendChannelMessageResponse(BaseModel):
    status: str
    message_id: int
    message: Message | None = None


class RawPacketDecryptedInfo(BaseModel):
    """Decryption info for a raw packet (when successfully decrypted)."""

    channel_name: str | None = None
    sender: str | None = None
    channel_key: str | None = None
    contact_key: str | None = None
    sender_timestamp: int | None = None
    message: str | None = None


class RawPacketBroadcast(BaseModel):
    """Raw packet payload broadcast via WebSocket.

    This extends the database model with runtime-computed fields
    like payload_type, snr, rssi, and decryption info.
    """

    id: int
    observation_id: int = Field(
        description=(
            "Monotonic per-process ID for this RF observation (distinct from the DB packet row ID)"
        )
    )
    timestamp: int
    data: str = Field(description="Hex-encoded packet data")
    payload_type: str = Field(description="Packet type name (e.g., GROUP_TEXT, ADVERT)")
    snr: float | None = Field(default=None, description="Signal-to-noise ratio in dB")
    rssi: int | None = Field(default=None, description="Received signal strength in dBm")
    decrypted: bool = False
    decrypted_info: RawPacketDecryptedInfo | None = None
    transport_code: int | None = Field(
        default=None,
        description="Region scope transport code (uint16) for TransportFlood/TransportDirect packets",
    )
    region: str | None = Field(
        default=None,
        description="Resolved region name for the transport code, if it matched a known region",
    )


class RawPacketDetail(BaseModel):
    """Stored raw-packet detail returned by the packet API."""

    id: int
    timestamp: int
    data: str = Field(description="Hex-encoded packet data")
    payload_type: str = Field(description="Packet type name (e.g. GROUP_TEXT, ADVERT)")
    snr: float | None = Field(default=None, description="Signal-to-noise ratio in dB if available")
    rssi: int | None = Field(
        default=None, description="Received signal strength in dBm if available"
    )
    decrypted: bool = False
    decrypted_info: RawPacketDecryptedInfo | None = None
    transport_code: int | None = Field(
        default=None,
        description="Region scope transport code (uint16) for TransportFlood/TransportDirect packets",
    )
    region: str | None = Field(
        default=None,
        description="Resolved region name for the transport code, if it matched a known region",
    )


class SendMessageRequest(BaseModel):
    text: str = Field(min_length=1)


class SendDirectMessageRequest(SendMessageRequest):
    destination: str = Field(
        description="Recipient public key (64-char hex preferred; prefix must resolve uniquely)"
    )


class ReactToMessageRequest(BaseModel):
    emoji: str = Field(
        description=(
            "Reaction emoji. Must be one of the MeshCore Open Advanced reaction table "
            "entries (the wire encodes an index into that fixed list)."
        )
    )


class SendChannelMessageRequest(SendMessageRequest):
    channel_key: str = Field(description="Channel key (32-char hex)")
    flood_scope_override: str | None = Field(
        default=None,
        description=(
            "Per-send regional flood-scope override. None = use the channel's persisted "
            "override (or none); empty string = force unscoped/plain flood; a region name "
            "scopes this single send to that region. Takes precedence over the channel's "
            "persisted flood_scope_override for this send only."
        ),
    )


class McmpEstimateRequest(BaseModel):
    """A draft message whose compressed wire size the compose counter needs."""

    # Bounded: compression is synchronous CPU work on the event loop, and real
    # messages are a few hundred bytes. The cap keeps a hostile/oversized body
    # from stalling the server (~1.3 us/char).
    text: str = Field(default="", max_length=4096)
    version: int = Field(
        default=2, ge=2, le=4, description="Transport: 2/3 = MCMP v2/v3, 4 = MCOtxt"
    )


class McmpEstimateResponse(BaseModel):
    """Compressed wire size of a draft, for the live compose counter."""

    wire_bytes: int = Field(description="UTF-8 byte length the text occupies on the wire")
    compressed: bool = Field(description="True if compression actually shrank the text")


class McmpEnabledRequest(BaseModel):
    """Configure MCMP compression for a conversation (contact or channel)."""

    type: Literal["contact", "channel"]
    id: str
    enabled: bool
    # Optional so the toggle can be flipped without touching the version; when
    # provided, sets the transport (2 = mcmp2:, 3 = mcmp3: container, 4 = MCOtxt mct:).
    version: int | None = Field(default=None, ge=2, le=4)


class McmpEnabledResponse(BaseModel):
    type: Literal["contact", "channel"]
    id: str
    enabled: bool
    version: int


class ImageCodecSelectionRequest(BaseModel):
    """Choose the image codec for a conversation (contact or channel)."""

    type: Literal["contact", "channel"]
    id: str
    # "ie4" is the SAR-compatible AVIF/JPEG fragment transport every
    # conversation starts on; "aeic" is the neural codec, which needs the
    # optional model bundle installed and a peer that speaks aei1:.
    codec: Literal["ie4", "aeic"]


class ImageCodecSelectionResponse(BaseModel):
    type: Literal["contact", "channel"]
    id: str
    codec: str


class RawMediaTextTransportRequest(BaseModel):
    """Turn the ``rmt1:`` text transport on or off for one contact.

    Contacts only: the raw transport is contact-directed even for a picture
    announced on a channel, so a channel has nothing to set.
    """

    id: str
    enabled: bool


class RawMediaTextTransportResponse(BaseModel):
    id: str
    enabled: bool


class AeicAssetStatus(BaseModel):
    """One file of the AEIC model bundle, as the settings UI sees it."""

    file_name: str
    role: str
    size_bytes: int
    installed: bool


class AeicStatusResponse(BaseModel):
    """Whether this install can encode and/or decode AEIC images, and why not."""

    runtime_available: bool = Field(
        description="True when the optional onnxruntime dependency is importable"
    )
    reconstruction_enabled: bool = Field(
        default=True,
        description=(
            "False when MESHCORE_ENABLE_AEIC=false. That switch governs rebuilding "
            "received pictures, which costs ~1.4 GB of memory each; sending is "
            "unaffected by it."
        ),
    )
    supports_encode: bool
    supports_decode: bool
    downloading: bool
    download_file: str | None = None
    downloaded_bytes: int = 0
    download_total_bytes: int = 0
    installed_bytes: int = 0
    bundle_total_bytes: int
    send_half_total_bytes: int = Field(
        default=0,
        description=(
            "Bytes of the bundle that sending needs. The rest is only ever "
            "loaded to reconstruct a received picture."
        ),
    )
    download_scope: Literal["send", "full"] | None = Field(
        default=None, description="Which half the download in flight is fetching, if any"
    )
    download_target_bytes: int = Field(
        default=0, description="Bytes the download in flight is working toward"
    )
    download_done_bytes: int = Field(
        default=0, description="Bytes of that target already on disk, the file in flight included"
    )
    model_dir: str
    rate_point: str
    last_error: str | None = None
    assets: list[AeicAssetStatus] = Field(default_factory=list)


class RepeaterLoginRequest(BaseModel):
    """Request to log in to a repeater."""

    password: str = Field(
        default="", description="Repeater password (empty string for guest login)"
    )


class RepeaterLoginResponse(BaseModel):
    """Response from repeater login."""

    status: str = Field(description="Login result status")
    authenticated: bool = Field(description="Whether repeater authentication was confirmed")
    message: str | None = Field(
        default=None,
        description="Optional warning or error message when authentication was not confirmed",
    )


class RoomLoginRequest(BaseModel):
    """Request to log in to a room server.

    ``password`` is three-state: ``None`` means "use the credential stored for
    this room" (set ``use_stored_credential``), an empty string is a guest
    login, any other string is a password. ``use_stored_credential`` is the
    explicit signal so the server logs in with the saved credential without ever
    sending it back to the browser.
    """

    password: str | None = Field(
        default=None,
        description="Room password (empty string for guest login); ignored when "
        "use_stored_credential is true",
    )
    use_stored_credential: bool = Field(
        default=False,
        description="Log in with the room's server-side stored credential",
    )
    resync_history: bool = Field(
        default=False,
        description="Reset the radio-side room sync cursor before logging in, so the "
        "room server re-pushes its whole retained post history (deduplicated on "
        "ingest). Recovers posts lost after the radio ACKed them (offline-queue "
        "overflow, radio reboot before drain) or stranded behind a stale cursor "
        "(room-server clock reset).",
    )


class RoomPollConfigRequest(BaseModel):
    """Configure a room's stored credential and background poll schedule.

    ``credential_action`` keeps an empty-string guest credential distinct from
    "leave unchanged": ``keep`` (default) leaves the stored credential as-is,
    ``set`` stores ``credential`` verbatim ("" = guest), ``clear`` removes it.
    """

    enabled: bool | None = Field(
        default=None, description="Enable/disable background polling for this room"
    )
    interval_seconds: int | None = Field(
        default=None, description="Per-room poll interval in seconds (floored server-side)"
    )
    credential_action: Literal["keep", "set", "clear"] = Field(
        default="keep", description="What to do with the stored credential"
    )
    credential: str | None = Field(
        default=None, description="Credential value when credential_action is 'set' ('' = guest)"
    )


class RoomPollStatus(BaseModel):
    """Room poll subscription status. Never includes the stored credential."""

    room_key: str
    has_stored_credential: bool = Field(description="A credential is stored (password or guest)")
    is_guest_credential: bool = Field(description="The stored credential is a guest (empty) login")
    poll_enabled: bool
    interval_seconds: int
    last_poll_at: int | None = None
    last_result: str | None = None
    last_error: str | None = None
    consecutive_errors: int = 0


class RepeaterStatusResponse(BaseModel):
    """Status telemetry from a repeater (single attempt, no retries)."""

    battery_volts: float = Field(description="Battery voltage in volts")
    tx_queue_len: int = Field(description="Transmit queue length")
    noise_floor_dbm: int = Field(description="Noise floor in dBm")
    last_rssi_dbm: int = Field(description="Last RSSI in dBm")
    last_snr_db: float = Field(description="Last SNR in dB")
    packets_received: int = Field(description="Total packets received")
    packets_sent: int = Field(description="Total packets sent")
    airtime_seconds: int = Field(description="TX airtime in seconds")
    rx_airtime_seconds: int = Field(description="RX airtime in seconds")
    uptime_seconds: int = Field(description="Uptime in seconds")
    sent_flood: int = Field(description="Flood packets sent")
    sent_direct: int = Field(description="Direct packets sent")
    recv_flood: int = Field(description="Flood packets received")
    recv_direct: int = Field(description="Direct packets received")
    flood_dups: int = Field(description="Duplicate flood packets")
    direct_dups: int = Field(description="Duplicate direct packets")
    full_events: int = Field(description="Full event queue count")
    recv_errors: int | None = Field(default=None, description="Radio-level RX packet errors")
    telemetry_history: list[TelemetryHistoryEntry] = Field(
        default_factory=list, description="Recent telemetry history snapshots"
    )


class RepeaterSettingValue(BaseModel):
    """One setting's current value as read back from the repeater."""

    key: str = Field(description="Catalog key")
    value: str | None = Field(default=None, description="Current value, or None when not readable")
    raw: str | None = Field(default=None, description="Raw firmware reply, before parsing")
    status: str = Field(description="ok | unsupported | error | no_reply")


class RepeaterNodeInfoResponse(BaseModel):
    """Identity/location info from a repeater (small CLI batch)."""

    name: str | None = Field(default=None, description="Repeater name")
    lat: str | None = Field(default=None, description="Latitude")
    lon: str | None = Field(default=None, description="Longitude")
    clock_utc: str | None = Field(default=None, description="Repeater clock in UTC")
    settings: list[RepeaterSettingValue] = Field(
        default_factory=list,
        description=(
            "The same values as settings-editor entries, for the catalog keys this pane "
            "reads, so the dashboard can fill the editor without a second read"
        ),
    )


class RepeaterRadioSettingsResponse(BaseModel):
    """Radio settings from a repeater (radio/config CLI batch)."""

    firmware_version: str | None = Field(default=None, description="Firmware version string")
    radio: str | None = Field(default=None, description="Radio settings (freq,bw,sf,cr)")
    tx_power: str | None = Field(default=None, description="TX power in dBm")
    airtime_factor: str | None = Field(default=None, description="Airtime factor")
    duty_cycle_limit: str | None = Field(
        default=None,
        description=(
            "Configured duty-cycle limit as a percentage string (e.g. '25.0%'), derived "
            "by firmware from airtime_factor (100/(af+1)). This is the configured ceiling, "
            "not the current measured duty cycle. Only available on firmware >= 1.15; None "
            "on older nodes that don't support 'get dutycycle'."
        ),
    )
    repeat_enabled: str | None = Field(default=None, description="Repeat mode enabled")
    flood_max: str | None = Field(default=None, description="Max flood hops")


class RepeaterAdvertIntervalsResponse(BaseModel):
    """Advertisement intervals from a repeater."""

    advert_interval: str | None = Field(default=None, description="Local advert interval")
    flood_advert_interval: str | None = Field(default=None, description="Flood advert interval")


class RepeaterOwnerInfoResponse(BaseModel):
    """Owner info, firmware, and guest password from a repeater.

    ``owner_info``, ``firmware_version``, and ``name`` come from the
    guest-accessible binary owner-info request (REQ_TYPE_GET_OWNER_INFO / 0x07).
    ``guest_password`` is admin-only and still comes from the CLI, so guests see
    ``None`` for it.
    """

    owner_info: str | None = Field(default=None, description="Owner info string")
    firmware_version: str | None = Field(
        default=None, description="Firmware version string (from binary owner-info request)"
    )
    name: str | None = Field(
        default=None, description="Repeater name (from binary owner-info request)"
    )
    guest_password: str | None = Field(default=None, description="Guest password (admin only)")
    settings: list[RepeaterSettingValue] = Field(
        default_factory=list,
        description=(
            "The same values as settings-editor entries, for the catalog keys this pane "
            "reads, so the dashboard can fill the editor without a second read"
        ),
    )


class RepeaterRegionEntry(BaseModel):
    """One region from a repeater's region hierarchy dump."""

    name: str = Field(description="Region name ('*' is the wildcard/global root)")
    depth: int = Field(description="Indentation depth in the hierarchy (0 = root)")
    flood_allowed: bool = Field(description="True if flood is allowed for this region")
    is_home: bool = Field(description="True if this is the repeater's home region")


class RepeaterRegionsResponse(BaseModel):
    """Region hierarchy and flood permissions from a repeater.

    Primary source is the admin `region` CLI dump — an indented tree capped at
    ~160 chars, so large region sets can be truncated (``truncated`` flags this).
    When the CLI is unavailable (e.g. guest access), ``source`` is ``"anon"`` and
    ``regions`` is the guest-accessible anon request's flat list of flood-allowed
    region names only — no hierarchy, no blocked regions, no home marker. See
    issue #309.
    """

    regions: list[RepeaterRegionEntry] = Field(default_factory=list)
    raw: str | None = Field(default=None, description="Raw CLI dump text as received")
    truncated: bool = Field(default=False, description="True if the dump was likely truncated")
    source: Literal["cli", "anon"] | None = Field(
        default=None,
        description="'cli' = full admin hierarchy; 'anon' = guest flood-allowed names only",
    )


class LppSensor(BaseModel):
    """A single CayenneLPP sensor reading from req_telemetry_sync."""

    channel: int = Field(description="LPP channel number")
    type_name: str = Field(description="Sensor type name (e.g. temperature, humidity)")
    value: float | dict = Field(
        description="Scalar value or dict for multi-value sensors (GPS, accel)"
    )


class RepeaterLppTelemetryResponse(BaseModel):
    """CayenneLPP sensor telemetry from a repeater."""

    sensors: list[LppSensor] = Field(default_factory=list, description="List of sensor readings")


class RepeaterSettingDefinition(BaseModel):
    """One editable repeater setting, as described by the server-side catalog.

    The frontend renders the form straight from these definitions, so a setting
    is added or retuned in ``app/services/repeater_settings.py`` alone.
    """

    key: str = Field(description="Stable identifier used by the read/apply endpoints")
    label: str = Field(description="Human-readable field label")
    group: str = Field(description="Group key from the schema's group list")
    cli_key: str = Field(description="The firmware's own key, as used in 'get'/'set'")
    command_hint: str = Field(
        description=(
            "The write command without its value ('set flood.max'; the admin password is a "
            "bare 'password'), or the read command for a read-only fact"
        )
    )
    value_type: str = Field(description="string | int | float | bool | enum | radio | int_list")
    help: str = Field(default="", description="One-line description of what the setting does")
    unit: str | None = Field(default=None, description="Display unit (dBm, minutes, ...)")
    minimum: float | None = Field(default=None, description="Lowest accepted value")
    maximum: float | None = Field(default=None, description="Highest accepted value")
    step: float | None = Field(default=None, description="Suggested numeric input step")
    options: list[str] = Field(default_factory=list, description="Allowed values for enums")
    max_length: int | None = Field(default=None, description="Maximum length for string values")
    readable: bool = Field(default=True, description="False when the firmware cannot read it back")
    writable: bool = Field(default=True, description="False when the setting is display-only")
    sensitive: bool = Field(default=False, description="Password-like; the UI masks it")
    note: str | None = Field(default=None, description="Extra warning shown next to the field")


class RepeaterSettingGroupDefinition(BaseModel):
    """One titled section of the settings form."""

    key: str = Field(description="Group key referenced by each setting")
    label: str = Field(description="Section heading")
    description: str = Field(description="One-line description of the section")


class RepeaterSettingsSchemaResponse(BaseModel):
    """The static catalog of editable repeater settings (no radio access)."""

    groups: list[RepeaterSettingGroupDefinition] = Field(default_factory=list)
    settings: list[RepeaterSettingDefinition] = Field(default_factory=list)


class RepeaterSettingsReadRequest(BaseModel):
    """Which settings to read. Empty/omitted means every readable setting."""

    keys: list[str] | None = Field(
        default=None,
        description="Setting keys to read; omit for all readable settings",
    )
    group: str | None = Field(
        default=None, description="Read only the settings in this group (ignored when keys is set)"
    )
    exclude_keys: list[str] | None = Field(
        default=None,
        description=(
            "Setting keys to leave out, e.g. ones another pane just read; applied after keys/group"
        ),
    )


class RepeaterSettingsResponse(BaseModel):
    """Current values for the requested settings."""

    values: list[RepeaterSettingValue] = Field(default_factory=list)
    cli_responsive: bool = Field(
        description=(
            "True when at least one command was answered. The firmware routes no CLI text "
            "at all for a non-admin client, so False usually means this session is not "
            "logged in as admin (or the repeater is unreachable)."
        )
    )


class RepeaterSettingChange(BaseModel):
    """One requested change: a catalog key and the value to write."""

    key: str = Field(description="Catalog key")
    value: bool | int | float | str = Field(
        description="New value; radio tuples are sent as 'freq,bandwidth,sf,cr'"
    )


class RepeaterSettingsApplyRequest(BaseModel):
    """A batch of settings to write, applied in the order given."""

    changes: list[RepeaterSettingChange] = Field(default_factory=list)


class RepeaterSettingApplyResult(BaseModel):
    """What the repeater answered for one written setting."""

    key: str = Field(description="Catalog key")
    command: str = Field(description="The CLI command that was sent (passwords redacted)")
    value: str = Field(description="The formatted value that was sent (passwords redacted)")
    status: str = Field(description="ok | unsupported | error | no_reply")
    reply: str | None = Field(default=None, description="Raw firmware reply")


class RepeaterSettingsApplyResponse(BaseModel):
    """Per-setting results for an apply batch."""

    results: list[RepeaterSettingApplyResult] = Field(default_factory=list)


class ContactTelemetryResponse(BaseModel):
    """On-demand CayenneLPP telemetry snapshot from any contact."""

    sensors: list[LppSensor] = Field(default_factory=list, description="List of sensor readings")
    fetched_at: int = Field(description="Unix timestamp when this telemetry was fetched")
    telemetry_history: list[TelemetryHistoryEntry] = Field(
        default_factory=list, description="Recent telemetry history entries"
    )


class NeighborInfo(BaseModel):
    """Information about a neighbor seen by a repeater."""

    pubkey_prefix: str = Field(description="Public key prefix (4-12 chars)")
    name: str | None = Field(default=None, description="Resolved contact name if known")
    snr: float = Field(description="Signal-to-noise ratio in dB")
    last_heard_seconds: int = Field(description="Seconds since last heard")


class AclEntry(BaseModel):
    """Access control list entry for a repeater."""

    pubkey_prefix: str = Field(description="Public key prefix (12 chars)")
    name: str | None = Field(default=None, description="Resolved contact name if known")
    permission: int = Field(
        description="Permission level: 0=Guest, 1=Read-only, 2=Read-write, 3=Admin"
    )
    permission_name: str = Field(description="Human-readable permission name")


class RepeaterNeighborsResponse(BaseModel):
    """Neighbors list from a repeater."""

    neighbors: list[NeighborInfo] = Field(
        default_factory=list, description="List of neighbors seen by repeater"
    )
    reported_count: int | None = Field(
        default=None,
        description=(
            "Total neighbor count reported by the repeater firmware, independent of "
            "how many entries were actually returned. May exceed len(neighbors) when a "
            "multi-chunk fetch is incomplete (dropped follow-up query / duty-cycle throttle)."
        ),
    )


class RepeaterAclResponse(BaseModel):
    """ACL list from a repeater."""

    acl: list[AclEntry] = Field(default_factory=list, description="Access control list")


class TraceResponse(BaseModel):
    """Result of a direct (zero-hop) trace to a contact."""

    remote_snr: float | None = Field(
        default=None, description="SNR at which the target heard us (dB)"
    )
    local_snr: float | None = Field(
        default=None, description="SNR at which we heard the target on the bounce-back (dB)"
    )
    path_len: int = Field(description="Number of hops in the trace path")


class RadioTraceHopRequest(BaseModel):
    """One requested hop in a radio trace path."""

    public_key: str | None = Field(
        default=None,
        description="Full repeater public key when this hop maps to a known repeater",
    )
    hop_hex: str | None = Field(
        default=None,
        description="Raw hop hash hex when using a custom repeater prefix",
    )


class RadioTraceRequest(BaseModel):
    """Ordered trace path for a radio trace loop."""

    hop_hash_bytes: Literal[1, 2, 4] = Field(
        default=4,
        description="Hash width in bytes for every hop in this trace path",
    )
    hops: list[RadioTraceHopRequest] = Field(
        min_length=1,
        description="Ordered repeater hops, using either known repeater keys or custom hop hex",
    )


class RadioTraceNode(BaseModel):
    """One resolved node in a radio trace result."""

    role: Literal["repeater", "custom", "local"] = Field(description="Node role in the trace")
    public_key: str | None = Field(
        default=None,
        description="Resolved full public key for this node when known",
    )
    name: str | None = Field(default=None, description="Display name for this node when known")
    observed_hash: str | None = Field(
        default=None,
        description="Observed 4-byte trace hash for this node as hex",
    )
    snr: float | None = Field(default=None, description="Reported SNR for this node in dB")


class RadioTraceResponse(BaseModel):
    """Resolved multi-hop radio trace result."""

    path_len: int = Field(description="Number of hashed nodes returned by the trace response")
    timeout_seconds: float = Field(description="Timeout window used while waiting for the trace")
    nodes: list[RadioTraceNode] = Field(
        default_factory=list,
        description="Ordered trace nodes: repeater hops followed by the terminal local radio",
    )


class PathDiscoveryRoute(BaseModel):
    """One resolved route returned by contact path discovery."""

    path: str = Field(description="Hex-encoded path bytes")
    path_len: int = Field(description="Hop count for this route")
    path_hash_mode: int = Field(
        description="Path hash mode (0=1-byte, 1=2-byte, 2=3-byte hop identifiers)"
    )


class PathDiscoveryResponse(BaseModel):
    """Round-trip routing data for a contact path discovery request."""

    contact: Contact = Field(
        description="Updated contact row after saving the learned forward path"
    )
    forward_path: PathDiscoveryRoute = Field(
        description="Route used from the local radio to the target contact"
    )
    return_path: PathDiscoveryRoute = Field(
        description="Route used from the target contact back to the local radio"
    )


class CommandRequest(BaseModel):
    """Request to send a CLI command to a repeater."""

    command: str = Field(
        description=(
            "CLI command to send. May be empty: some interactive firmware commands "
            "(e.g. region setup) wait for an empty line to finish their input loop."
        ),
    )


class CommandResponse(BaseModel):
    """Response from a repeater CLI command."""

    command: str = Field(description="The command that was sent")
    response: str = Field(description="Response from the repeater")
    sender_timestamp: int | None = Field(
        default=None, description="Timestamp from the repeater's response"
    )


class HostClockStatus(BaseModel):
    """Whether this server's own wall clock can be trusted to push to repeaters.

    See ``app/host_clock.py``. ``offset_seconds`` is host minus reference:
    positive means this server is ahead. ``trusted`` is the only field the
    clock-push paths act on; the rest explains it.
    """

    checked_at: int = Field(description="Unix timestamp of this check (server clock)")
    trusted: bool = Field(description="Clock pushes to repeaters are allowed")
    verified: bool = Field(description="An external time reference was reachable")
    offset_seconds: float | None = Field(
        default=None,
        description="Host clock minus reference clock, seconds (positive = host ahead)",
    )
    source: Literal["ntp", "http", "none"] = Field(description="Which reference answered")
    reference: str = Field(default="", description="The server or URL that answered")
    step_seconds: float = Field(
        default=0.0,
        description=(
            "How far the wall clock moved against the monotonic clock since the last "
            "verified check (positive = jumped forward)"
        ),
    )
    threshold_seconds: int = Field(description="Largest |offset| still considered trusted")
    message: str = Field(description="Human-readable summary")


class RepeaterSyncClockResponse(BaseModel):
    """Outcome of pushing this server's time to a repeater (CLI ``time <epoch>``)."""

    status: str = Field(
        description=(
            "set | ahead | no_reply | send_error | unexpected_reply | failed | "
            "server_clock_untrusted"
        )
    )
    command: str = Field(default="", description="The CLI command sent, if any")
    reply: str | None = Field(default=None, description="The repeater's reply text, if any")
    repeater_clock: str | None = Field(
        default=None, description="The repeater's clock as it reported it, when read"
    )
    offset_seconds: int | None = Field(
        default=None,
        description="Repeater clock minus server clock (positive = repeater ahead), when known",
    )
    message: str = Field(description="Human-readable summary")
    host_clock: HostClockStatus = Field(description="The server clock check that gated this")


class RepeaterFixClockRequest(BaseModel):
    """Optional credential so the fix can log back in after the reboot."""

    password: str | None = Field(
        default=None,
        description=(
            "Admin password to re-login with if the repeater no longer answers CLI "
            "after rebooting. Omit to rely on the repeater's persisted ACL."
        ),
    )


class RepeaterFixClockResponse(BaseModel):
    """Outcome of resetting a repeater clock that is ahead: ``clkreboot`` then ``time``."""

    status: str = Field(
        description=(
            "fixed | not_ahead | still_ahead | rebooted_no_reply | login_failed | "
            "no_reply | send_error | failed | server_clock_untrusted"
        )
    )
    message: str = Field(description="Human-readable summary")
    steps: list[str] = Field(default_factory=list, description="What happened, in order")
    before_clock: str | None = Field(default=None, description="Repeater clock before the fix")
    before_offset_seconds: int | None = Field(
        default=None, description="Repeater minus server before the fix, when known"
    )
    after_clock: str | None = Field(default=None, description="Repeater clock after the fix")
    after_offset_seconds: int | None = Field(
        default=None, description="Repeater minus server after the fix, when known"
    )
    host_clock: HostClockStatus = Field(description="The server clock check that gated this")


class RadioDiscoveryRequest(BaseModel):
    """Request to discover nearby mesh nodes from the local radio."""

    target: Literal["repeaters", "sensors", "all"] = Field(
        default="all",
        description="Which node classes to discover over the mesh",
    )


class RadioDiscoveryResult(BaseModel):
    """One mesh node heard during a discovery sweep."""

    public_key: str = Field(description="Discovered node public key as hex")
    name: str | None = Field(
        default=None,
        description="Known name for this node from contacts DB, if any",
    )
    node_type: Literal["repeater", "sensor"] = Field(description="Discovered node class")
    heard_count: int = Field(default=1, description="How many responses were heard from this node")
    local_snr: float | None = Field(
        default=None,
        description="SNR at which the local radio heard the response (dB)",
    )
    local_rssi: int | None = Field(
        default=None,
        description="RSSI at which the local radio heard the response (dBm)",
    )
    remote_snr: float | None = Field(
        default=None,
        description="SNR reported by the remote node while hearing our discovery request (dB)",
    )


class RadioDiscoveryResponse(BaseModel):
    """Response payload for a mesh discovery sweep."""

    target: Literal["repeaters", "sensors", "all"] = Field(
        description="Which node classes were requested"
    )
    duration_seconds: float = Field(description="How long the sweep listened for responses")
    results: list[RadioDiscoveryResult] = Field(
        default_factory=list,
        description="Deduplicated discovery responses heard during the sweep",
    )


class RadioRegionDiscoveryRequest(BaseModel):
    """Request to sweep nearby repeaters for their flood-allowed region names.

    Uses the guest-accessible anon regions request (direct-routed, so only
    repeaters in range answer). When ``public_keys`` is omitted, the sweep
    targets the most recently seen repeater contacts.
    """

    public_keys: list[str] | None = Field(
        default=None,
        description="Specific repeater public keys to query; None = most recent repeater contacts",
    )
    max_repeaters: int = Field(
        default=8,
        ge=1,
        le=40,
        description="Maximum number of repeaters to query in one sweep",
    )


class RadioRegionDiscoveryRepeater(BaseModel):
    """One repeater's result from a region discovery sweep."""

    public_key: str = Field(description="Repeater public key")
    name: str | None = Field(default=None, description="Known contact name, if any")
    answered: bool = Field(description="True if the repeater answered the anon regions request")
    regions: list[str] = Field(
        default_factory=list,
        description="Flood-allowed region names reported by this repeater (wildcard excluded)",
    )


class RadioRegionDiscoveryResponse(BaseModel):
    """Aggregated result of a region discovery sweep across nearby repeaters.

    ``regions`` is the deduplicated union of every repeater's flood-allowed
    region names — the list an operator can merge into ``known_regions``. The
    anon request only reports flood-allowed names, so blocked regions and the
    hierarchy are not visible here (use the per-repeater admin regions pane for
    the full picture). See issue #309.
    """

    repeaters_queried: int = Field(description="How many repeaters were contacted")
    repeaters_answered: int = Field(description="How many repeaters answered the request")
    regions: list[str] = Field(
        default_factory=list,
        description="Deduplicated union of flood-allowed region names across all repeaters",
    )
    results: list[RadioRegionDiscoveryRepeater] = Field(
        default_factory=list,
        description="Per-repeater region results",
    )


class DecryptSweepTarget(BaseModel):
    """One key a sweep tried, and what it recovered."""

    kind: str = Field(description="'channel', 'contact' or 'identity'")
    key: str = Field(description="Channel key, or contact or identity public key")
    name: str = Field(description="Display name to credit the finds to")
    decrypted: int = Field(description="Messages recovered with this key so far")


class DecryptSweepProgress(BaseModel):
    """Live progress of one historical decrypt sweep."""

    job_id: str
    kind: str = Field(
        description="'channels' (extra identities may be included), 'contact' or 'identity'"
    )
    label: str = Field(description="What the sweep is for, as shown to the operator")
    status: str = Field(description="queued, running, complete or failed")
    total: int = Field(description="Undecrypted packets when the sweep was queued")
    processed: int = Field(description="Packets examined so far")
    decrypted: int = Field(description="Messages recovered so far")
    target_count: int = Field(description="How many keys this sweep tries per packet")
    targets: list[DecryptSweepTarget] = Field(
        default_factory=list,
        description=(
            "Per-key results, best first. Only keys that recovered something appear -- "
            "a sweep over every known room would otherwise be mostly zeroes."
        ),
    )
    started_at: int | None = None
    finished_at: int | None = None
    queued: int = Field(default=0, description="Sweeps waiting behind this one")


class DecryptSweepStatus(BaseModel):
    """Sweep state for a client that just loaded, or reconnected mid-sweep."""

    active: DecryptSweepProgress | None = None
    last: DecryptSweepProgress | None = Field(
        default=None, description="The most recently finished sweep, if any this uptime"
    )
    queued: int = 0


class UnreadCounts(BaseModel):
    """Aggregated unread counts, mention flags, and last message times for all conversations."""

    counts: dict[str, int] = Field(
        default_factory=dict, description="Map of stateKey -> unread count"
    )
    mentions: dict[str, bool] = Field(
        default_factory=dict, description="Map of stateKey -> has mention"
    )
    last_message_times: dict[str, int] = Field(
        default_factory=dict, description="Map of stateKey -> last message timestamp"
    )
    first_unread_ids: dict[str, int | None] = Field(
        default_factory=dict,
        description=(
            "Map of stateKey -> id of the oldest unread message. Lets the client place "
            "the unread divider (and jump to it) without paging back through history."
        ),
    )
    last_read_ats: dict[str, int | None] = Field(
        default_factory=dict, description="Map of stateKey -> server-side last_read_at boundary"
    )


class AppSettings(BaseModel):
    """Application settings stored in the database."""

    max_radio_contacts: int = Field(
        default=200,
        description=(
            "Configured radio contact capacity used for maintenance thresholds; "
            "favorites reload first, then background fill targets about 80% of this value"
        ),
    )
    auto_decrypt_dm_on_advert: bool = Field(
        default=True,
        description="Whether to attempt historical DM decryption on new contact advertisement",
    )
    last_message_times: dict[str, int] = Field(
        default_factory=dict,
        description="Map of conversation state keys to last message timestamps",
    )
    advert_interval: int = Field(
        default=0,
        description="Periodic advertisement interval in seconds (0 = disabled)",
    )
    last_advert_time: int = Field(
        default=0,
        description="Unix timestamp of last advertisement sent (0 = never)",
    )
    flood_scope: str = Field(
        default="",
        description="Outbound flood scope / region name (empty = disabled, no tagging)",
    )
    known_regions: list[str] = Field(
        default_factory=list,
        description=(
            "Region scope names used to resolve incoming TransportFlood/TransportDirect "
            "packets back to a readable region label (packet inspector + channel decoration)"
        ),
    )
    blocked_keys: list[str] = Field(
        default_factory=list,
        description="Public keys whose messages are hidden from the UI",
    )
    blocked_names: list[str] = Field(
        default_factory=list,
        description="Display names whose messages are hidden from the UI",
    )
    discovery_blocked_types: list[int] = Field(
        default_factory=list,
        description=(
            "Contact type codes (1=Client, 2=Repeater, 3=Room, 4=Sensor) whose "
            "advertisements should not create new contacts; existing contacts are still updated"
        ),
    )
    tracked_telemetry_repeaters: list[str] = Field(
        default_factory=list,
        description="Public keys of repeaters opted into periodic telemetry collection (max 8)",
    )
    tracked_telemetry_contacts: list[str] = Field(
        default_factory=list,
        description="Public keys of contacts opted into periodic LPP telemetry collection (max 8)",
    )
    clock_sync_repeaters: list[str] = Field(
        default_factory=list,
        description=(
            "Public keys of tracked repeaters that also have their clock synced "
            "(CLI 'time' command) during periodic telemetry collection. A repeater "
            "must be in tracked_telemetry_repeaters to appear here."
        ),
    )
    clock_autofix_repeaters: list[str] = Field(
        default_factory=list,
        description=(
            "Public keys of clock-synced repeaters that may also be rebooted "
            "(CLI 'clkreboot', which resets the clock) and re-synced when a sync is "
            "refused because the repeater's clock is ahead. A repeater must be in "
            "clock_sync_repeaters to appear here."
        ),
    )
    telemetry_interval_hours: int = Field(
        default=8,
        description=(
            "User-preferred telemetry collection interval in hours. The backend "
            "clamps this up to the shortest legal interval given the number of "
            "tracked repeaters and contacts so daily checks stay under a 24/day ceiling."
        ),
    )
    auto_discover_regions_hours: int = Field(
        default=0,
        description=(
            "Hours between automatic region discovery sweeps of nearby repeaters; newly "
            "found regions are merged into known_regions. 0 = disabled."
        ),
    )
    owner_info_refresh_days: int = Field(
        default=7,
        description=(
            "Days between owner-info refreshes of each recently heard repeater and room "
            "server (guest login + owner-info request, one node every few minutes). "
            "0 = disabled."
        ),
    )
    telemetry_routed_hourly: bool = Field(
        default=False,
        description=(
            "When enabled, tracked repeaters/contacts with a direct or routed (non-flood) "
            "path are polled every hour instead of on the normal scheduled interval."
        ),
    )
    auto_resend_channel: bool = Field(
        default=False,
        description=(
            "When enabled, outgoing channel messages that receive no echo within 2 seconds "
            "are automatically byte-perfect resent once (within the 30-second dedup window)"
        ),
    )
    max_message_retries: int = Field(
        default=DEFAULT_MAX_MESSAGE_RETRIES,
        ge=MIN_MESSAGE_RETRIES,
        le=MAX_MESSAGE_RETRIES,
        description=(
            "How many times a direct message may be transmitted before it is marked failed "
            "(1 = send once, never retry). Each retry waits out the firmware-suggested ACK "
            "window first, so a high cap costs airtime only on messages that go unacked. "
            "Channel messages are unaffected -- they keep the one-shot echo resend."
        ),
    )
    virtual_node_allow_admin_commands: bool = Field(
        default=False,
        description=(
            "Let apps connected to the virtual companion node change radio settings "
            "(name, location, frequency, TX power, tuning, flood scope, path hash mode, "
            "signing...). Off by default: those commands are refused with "
            "ERR_CODE_UNSUPPORTED_CMD. Read-only mode overrides this."
        ),
    )
    live_feed_enabled: bool = Field(
        default=False,
        description=(
            "Periodically mirror channel messages from a public CoreScope instance "
            "(live.meshcore.ca) so they can be compared with what this node heard"
        ),
    )
    live_feed_url: str = Field(
        default=DEFAULT_LIVE_FEED_URL,
        description="Base URL of the CoreScope instance to compare against",
    )
    live_feed_region: str = Field(
        default="",
        description=(
            "CoreScope region filter (observer IATA code, comma-separated for several; "
            "empty = every region the instance aggregates). Unrelated to MeshCore "
            "flood-scope regions."
        ),
    )
    live_feed_channels: list[str] = Field(
        default_factory=lambda: [ALL_LIVE_FEED_CHANNELS],
        description=(
            "Channels to compare: '*' for every channel this node knows (private ones "
            "included), or channel keys / 'Public' / '#hashtag' names. Remote packets are "
            "decrypted locally with these keys."
        ),
    )
    live_feed_poll_interval: int = Field(
        default=DEFAULT_LIVE_FEED_POLL_INTERVAL,
        description="Seconds between live feed polls",
    )


class BusyChannel(BaseModel):
    channel_key: str
    channel_name: str
    message_count: int


class ContactActivityCounts(BaseModel):
    last_hour: int
    last_24_hours: int
    last_week: int
    window: int = Field(
        default=0, description="Count over the selected statistics window (see StatisticsResponse)"
    )


class NoiseFloorSample(BaseModel):
    timestamp: int = Field(description="Unix timestamp at the start of the bucket")
    noise_floor_dbm: int = Field(description="Mean noise floor in the bucket, dBm")
    min_dbm: int | None = Field(default=None, description="Quietest reading in the bucket, dBm")
    max_dbm: int | None = Field(default=None, description="Noisiest reading in the bucket, dBm")


class NoiseFloorHistoryStats(BaseModel):
    sample_interval_seconds: int = Field(description="Expected spacing between raw samples")
    bucket_seconds: int = Field(
        default=60,
        description=(
            "Width of each returned bucket. Equal to sample_interval_seconds for short "
            "windows; wider windows are averaged down so the series stays chart-sized."
        ),
    )
    coverage_seconds: int = Field(
        description="How far back the stored series reaches within the window"
    )
    latest_noise_floor_dbm: int | None = Field(
        default=None, description="Most recent sampled noise floor in dBm"
    )
    latest_timestamp: int | None = Field(
        default=None, description="Unix timestamp of the most recent sample"
    )
    samples: list[NoiseFloorSample] = Field(default_factory=list)


class PacketBucket(BaseModel):
    timestamp: int = Field(description="Unix timestamp at the start of the bucket")
    count: int = Field(description="Number of packets received in that bucket")


class PacketsOverTime(BaseModel):
    """Packet arrivals bucketed across the selected window."""

    bucket_seconds: int = Field(description="Width of each bucket in seconds")
    buckets: list[PacketBucket] = Field(default_factory=list)


class RegionBreakdownEntry(BaseModel):
    """Channel messages attributed to one discovered region in the window."""

    region: str
    message_count: int
    pct: float = Field(description="Share of all channel messages in the window")


class RegionScopeStats(BaseModel):
    """Regional flood-scope adoption over the selected statistics window.

    Two independent views, deliberately not merged — they have different
    denominators and will not agree:

    - Traffic (``total_messages``/``scoped_messages``) counts flood-routed
      channel-message packets across all channels, including ones we cannot
      decrypt. Broad coverage, but corrupt RF captures contribute false
      positives, hence ``false_positive_floor``.
    - Senders (``total_senders``/``scoped_senders``) counts distinct message
      senders, which requires decryption and so only covers channels we hold
      keys for. Narrower, but noise-free and immune to one chatty node skewing
      the result.
    """

    total_messages: int = Field(
        description="Flood-routed channel-message packets heard in the window (unique payloads)"
    )
    scoped_messages: int = Field(description="Of those, how many carried a regional transport code")
    scoped_pct: float
    false_positive_floor: float = Field(
        description=(
            "Estimated false positives in scoped_messages, measured from transport-routed "
            "packets claiming a payload type the protocol does not define. A scoped_messages "
            "value at or below this is not evidence of regional adoption."
        )
    )
    total_senders: int = Field(
        description="Distinct channel-message senders in the window (decryptable channels only)"
    )
    scoped_senders: int = Field(description="Of those, how many sent at least one scoped message")
    scoped_senders_pct: float
    truncated: bool = Field(
        default=False,
        description="True when the packet scan hit its row cap — traffic counts are a sample",
    )
    regions: list[RegionBreakdownEntry] = Field(
        default_factory=list,
        description="Per-region stored channel-message counts, including zero-traffic known regions",
    )
    regions_total_messages: int = Field(
        default=0, description="Stored channel messages in the window (denominator for regions)"
    )


class MultibyteRolloutStats(BaseModel):
    """Contact-level multibyte path adoption (folded in from meshcore-bot's
    rollout monitor). Counts contacts by the hop width of their known direct
    route; packet-level shares live in ``path_hash_width``."""

    contacts_with_route: int = Field(description="Contacts with a known direct-route hop width")
    contacts_multibyte: int = Field(description="Of those, contacts using 2- or 3-byte hops")
    single_byte: int
    double_byte: int
    triple_byte: int
    repeaters_with_route: int
    repeaters_multibyte: int


class RepeaterClockDriftEntry(BaseModel):
    """One repeater in a clock-drift ranking."""

    public_key: str
    name: str | None = None
    drift_seconds: int = Field(description="Most recent measured offset in the window")
    observed_at: int = Field(description="When that reading was taken")
    sample_count: int = Field(description="Advert arrivals measured in the window")
    bucket_count: int = Field(description="Readings in the window")
    drift_rate_seconds_per_day: float | None = Field(
        default=None, description="Trend, or null when unprovable from the samples held"
    )
    severity: str = Field(description="in_sync/minor/major/severe")
    clock_unset: bool = Field(default=False, description="Clock was never set, not merely wrong")


class ClockDriftBucket(BaseModel):
    """Mesh-wide drift in one time bucket."""

    timestamp: int = Field(description="Unix timestamp for the start of the bucket")
    mean_abs_drift_seconds: float = Field(description="Mean |drift| across repeaters measured")
    max_abs_drift_seconds: int = Field(description="Worst |drift| in the bucket")
    repeater_count: int = Field(description="Distinct repeaters contributing to the bucket")


class ClockDriftHistogramBin(BaseModel):
    """One bar of the signed drift distribution."""

    label: str = Field(description="Range this bin covers, e.g. '-5m…-1m'")
    count: int = Field(description="Repeaters whose latest reading fell in the bin")


class RepeaterClockDriftStats(BaseModel):
    """Repeater clock drift over the selected statistics window.

    Measured passively from the timestamp inside every advert (see
    ``app/clock_drift.py``). Every figure is relative to this server's clock:
    one repeater far off is that repeater's problem, but a large
    ``median_drift_seconds`` across many of them points at this server instead.
    """

    repeaters_total: int = Field(description="Repeaters heard in the window")
    repeaters_with_samples: int = Field(description="Of those, how many had a drift reading")
    repeaters_unset_clock: int = Field(
        description="Repeaters whose clock was never set (advert timestamp predates 2001)"
    )
    sample_count: int = Field(description="Advert arrivals measured across all repeaters")
    oldest_sample_at: int | None = Field(
        default=None, description="Oldest reading in the window; null when there are none"
    )
    newest_sample_at: int | None = Field(default=None, description="Most recent reading")
    in_sync: int = Field(description="Repeaters within 1 minute")
    minor: int = Field(description="Repeaters 1 minute to 5 minutes off")
    major: int = Field(description="Repeaters 5 minutes to 1 hour off")
    severe: int = Field(description="Repeaters more than 1 hour off")
    mean_abs_drift_seconds: float = Field(
        description="Mean |drift| across repeaters whose clock is set (see unset_clocks)"
    )
    median_abs_drift_seconds: float
    median_drift_seconds: float = Field(
        description=(
            "Signed median across repeaters. Large in either direction is evidence this "
            "server's own clock is the outlier, not the mesh's"
        )
    )
    furthest_behind: RepeaterClockDriftEntry | None = Field(
        default=None, description="Repeater whose clock trails ours by the most"
    )
    furthest_ahead: RepeaterClockDriftEntry | None = Field(
        default=None, description="Repeater whose clock leads ours by the most"
    )
    worst_offenders: list[RepeaterClockDriftEntry] = Field(
        default_factory=list, description="Largest |drift| first"
    )
    fastest_rates: list[RepeaterClockDriftEntry] = Field(
        default_factory=list,
        description="Largest |trend| first -- clocks actively running away, not merely set wrong",
    )
    unset_clocks: list[RepeaterClockDriftEntry] = Field(
        default_factory=list,
        description=(
            "Repeaters whose clock was never set. Kept out of the mean and the rankings "
            "-- decades of apparent drift would monopolise both -- but still counted in "
            "the severity bands and the histogram"
        ),
    )
    histogram: list[ClockDriftHistogramBin] = Field(default_factory=list)
    over_time: list[ClockDriftBucket] = Field(default_factory=list)
    bucket_seconds: int = Field(default=3600, description="Width of each over_time bucket")


# ---------------------------------------------------------------------------
# Live feed comparison (live.meshcore.ca / CoreScope)
#
# A remote CoreScope instance aggregates what many observers heard. Mirroring
# its channel messages and joining them to ours on byte-identical plaintext
# answers "what did the mesh see that this node missed, and vice versa".
# ---------------------------------------------------------------------------


class LiveFeedStatus(BaseModel):
    """Configuration plus the sync loop's last known state."""

    enabled: bool
    url: str
    region: str = Field(description="CoreScope region filter in effect ('' = all)")
    channels: list[str] = Field(default_factory=list)
    poll_interval: int
    syncing: bool = False
    last_sync_started_at: int | None = None
    last_sync_completed_at: int | None = None
    last_success_at: int | None = None
    last_error: str | None = None
    last_warning: str | None = Field(
        default=None,
        description=(
            "Set when the last sync completed but degraded: the packet feed failed for "
            "some or all time slices, so the instance's own decryption was used or some "
            "hours may be missing"
        ),
    )
    last_fetched: int = Field(default=0, description="Messages checked by the last sync")
    last_changed: int = Field(default=0, description="Rows the last sync inserted or refreshed")
    last_sync_full: bool = Field(
        default=False,
        description=(
            "True when the last sync walked the whole lookback window (first sync, or the "
            "URL/region/channels changed) rather than only what was observed since the one before"
        ),
    )
    mirrored_messages: int = Field(default=0, description="Rows in the local mirror")
    unresolved_channels: list[str] = Field(
        default_factory=list,
        description="Configured entries that matched no channel key on this node",
    )
    recent_log: list[str] = Field(
        default_factory=list,
        description="The last few sync events (timestamped, oldest first), for live debugging",
    )
    source: str = Field(
        default="packets",
        description=(
            "'packets' when remote GRP_TXT packets are decrypted locally (any channel "
            "this node has a key for); 'channel_messages' when only the remote "
            "instance's own decryption of Public/hashtag channels was available; "
            "'beacon' for a MeshCore Beacon instance: its own decryption where it holds "
            "the key, its packet details decrypted locally for the other channels"
        ),
    )


class LiveCompareCounts(BaseModel):
    both: int = 0
    node_only: int = 0
    live_only: int = 0


class LiveCompareChannelCounts(LiveCompareCounts):
    channel_name: str
    channel_key: str | None = None


class LiveCompareBucket(LiveCompareCounts):
    timestamp: int = Field(description="Unix timestamp at the start of the bucket")


class LiveCompareStats(BaseModel):
    """How this node's channel reception lines up with the live feed."""

    status: LiveFeedStatus
    both: int
    node_only: int
    live_only: int
    node_coverage_pct: float | None = Field(
        default=None,
        description="Share of messages the live feed saw that this node also heard",
    )
    live_coverage_pct: float | None = Field(
        default=None,
        description="Share of messages this node heard that the live feed also saw",
    )
    channels: list[LiveCompareChannelCounts] = Field(default_factory=list)
    bucket_seconds: int = 3600
    over_time: list[LiveCompareBucket] = Field(default_factory=list)


LiveCompareSource = Literal["both", "node", "live"]


class LiveCompareMessage(BaseModel):
    """One message from the merged node + live view."""

    key: str = Field(description="Stable row key for the client (message id or packet hash)")
    source: LiveCompareSource
    packet_hash: str | None = Field(
        default=None, description="The remote packet hash when the live feed saw the message"
    )
    channel_key: str | None = None
    channel_name: str | None = None
    sender: str | None = None
    text: str = Field(description="Full stored text, including the 'Sender: ' prefix")
    sender_timestamp: int | None = None
    seen_at: int = Field(description="Earliest time either side saw the message")
    outgoing: bool = False
    message_id: int | None = None
    node_received_at: int | None = None
    node_path_count: int | None = None
    live_first_seen: int | None = None
    live_last_seen: int | None = None
    live_repeats: int | None = None
    live_observers: list[str] = Field(default_factory=list)
    live_hops: int | None = None
    live_snr: float | None = None


class LiveCompareMessagesResponse(BaseModel):
    window: str
    messages: list[LiveCompareMessage]
    total: int
    counts: LiveCompareCounts = Field(
        description="Totals for the same filters, across all pages and every source"
    )


class LiveFeedRegion(BaseModel):
    code: str
    label: str


class LiveFeedRegionsResponse(BaseModel):
    url: str
    regions: list[LiveFeedRegion]


class LiveTraceNode(BaseModel):
    """A node that took part in a message's journey: sender, relay, observer or this radio."""

    public_key: str | None = Field(default=None, description="Full 64-hex key when identified")
    name: str | None = None
    lat: float | None = None
    lon: float | None = None
    known_locally: bool = Field(
        default=False, description="This node holds the key as a contact (repeater or room)"
    )
    direct_neighbour: bool = Field(
        default=False, description="A contact this node has a learned zero-hop route to"
    )


class LiveTraceHop(BaseModel):
    """One relay hash from a packet's path, and who we think it was."""

    prefix: str = Field(description="The hop's hash bytes as hex, as carried in the packet")
    node: LiveTraceNode | None = Field(
        default=None, description="Best identity for the hop; null when nobody matches"
    )
    ambiguous: bool = Field(
        default=False, description="Several known nodes share this prefix; 'node' is a best guess"
    )
    candidates: list[LiveTraceNode] = Field(
        default_factory=list, description="Every plausible identity when ambiguous"
    )
    identified_by: Literal["live", "node"] | None = Field(
        default=None,
        description="'node' when this radio's own contacts named it, 'live' when the instance did",
    )


class LiveTraceRoute(BaseModel):
    """One reception of the message: by an observer feeding the instance, or by this node."""

    kind: Literal["observer", "node"]
    receiver: LiveTraceNode | None = Field(
        default=None, description="The observer that heard it, or this radio for kind='node'"
    )
    region: str | None = Field(default=None, description="Observer IATA region on the instance")
    heard_at: int | None = None
    snr: float | None = None
    rssi: float | None = None
    hops: list[LiveTraceHop] = Field(default_factory=list)
    live_url: str | None = Field(
        default=None,
        description="This observation's page on the instance; null for this node's own receptions",
    )


class LiveCompareTrace(BaseModel):
    """Everything known about how one channel message travelled: every path the
    live feed's observers recorded and every path this node heard, with the relay
    hashes resolved to nodes so the routes can be drawn on a map."""

    packet_hash: str | None = None
    live_url: str | None = Field(default=None, description="The packet's page on the instance")
    message_id: int | None = None
    heard_by_node: bool = False
    outgoing: bool = False
    sender: LiveTraceNode | None = Field(
        default=None, description="The sender when its name matches one contact"
    )
    self_node: LiveTraceNode | None = Field(default=None, description="This radio, for the map")
    live_first_seen: int | None = None
    live_last_seen: int | None = None
    live_repeats: int | None = None
    routes: list[LiveTraceRoute] = Field(
        default_factory=list, description="This node's receptions first, then the observers'"
    )
    live_error: str | None = Field(
        default=None, description="Why the instance's observations could not be fetched"
    )
    live_warning: str | None = Field(
        default=None, description="A lookup that failed without emptying the trace"
    )
    fetched_at: int


class StatisticsResponse(BaseModel):
    """Mesh statistics over one selectable time window.

    Every time-bounded field honours ``window``; the entity totals and
    ``multibyte_rollout`` are all-time by nature and ignore it.
    """

    window: str = Field(description="Window key the snapshot was built for (see STATS_WINDOWS)")
    window_seconds: int | None = Field(
        default=None, description="Seconds the window covers; null for the unbounded 'all'"
    )
    busiest_channels: list[BusyChannel]
    contact_count: int
    repeater_count: int
    channel_count: int
    total_packets: int
    decrypted_packets: int
    undecrypted_packets: int
    total_dms: int
    total_channel_messages: int
    total_outgoing: int
    contacts_heard: ContactActivityCounts
    repeaters_heard: ContactActivityCounts
    known_channels_active: ContactActivityCounts
    path_hash_width: PathHashWidthStats
    region_scope: RegionScopeStats
    multibyte_rollout: MultibyteRolloutStats
    packets_over_time: PacketsOverTime
    noise_floor: NoiseFloorHistoryStats
    repeater_clock_drift: RepeaterClockDriftStats
    live_compare: LiveCompareStats | None = Field(
        default=None,
        description=(
            "Node vs live-feed comparison; null until the live feed is enabled or has "
            "mirrored at least one message"
        ),
    )


# ---------------------------------------------------------------------------
# Node stats page
#
# One page, one node, one window selector. The response is a bag of independent
# optional sections rather than a fixed shape: adding a stat later means adding
# a field here and a component on the page, and never touching the sections
# already in it. A section that has nothing to say is ``None``, and the page
# omits it rather than rendering an empty box.
# ---------------------------------------------------------------------------


class ClockDriftBand(BaseModel):
    """One bucket of the detailed drift series, with the spread inside it."""

    bucket_start: int = Field(description="Unix timestamp for the start of the bucket")
    drift_seconds: int = Field(description="Best (largest, least-delayed) reading in the bucket")
    min_drift_seconds: int = Field(description="Lowest reading folded into the bucket")
    max_drift_seconds: int = Field(description="Highest reading folded into the bucket")
    sample_count: int = Field(description="Advert arrivals behind the bucket")
    reading_count: int = Field(description="Stored readings folded into the bucket")
    direct_reading_count: int = Field(description="Of those, how many came from a zero-hop arrival")


class ClockDriftStep(BaseModel):
    """A discontinuity between consecutive readings -- a clock being *set*."""

    at: int = Field(description="When the reading on the far side of the jump was taken")
    from_drift_seconds: int
    to_drift_seconds: int
    delta_seconds: int = Field(description="Signed change; positive means the clock moved forward")
    gap_seconds: int = Field(
        description=(
            "Time between the two readings. A large change across a long gap in the data "
            "is a weaker finding than the same change across an hour"
        )
    )


class ClockDriftHopBucket(BaseModel):
    """Readings grouped by the hop count of the arrival they came from.

    Propagation delay only ever biases a reading negative, so a mean that falls
    away as hops rise is that bias made visible -- and confirms the zero-hop
    readings are the ones to trust for this node.
    """

    path_len: int = Field(description="Hop count; 0 is a direct arrival")
    reading_count: int
    mean_drift_seconds: float
    min_drift_seconds: int
    max_drift_seconds: int


class NodeClockDriftStats(ClockDriftSummary):
    """The detailed clock-drift section of the node stats page."""

    series: list[ClockDriftBand] = Field(
        default_factory=list, description="Drift over the window, bucketed, with per-bucket spread"
    )
    steps: list[ClockDriftStep] = Field(
        default_factory=list, description="Largest discontinuities first"
    )
    histogram: list[ClockDriftHistogramBin] = Field(
        default_factory=list, description="Distribution of this node's own readings"
    )
    hop_breakdown: list[ClockDriftHopBucket] = Field(
        default_factory=list, description="Readings by hop count, ascending"
    )


class ContactOwnerHint(BaseModel):
    """One way to reach a node's owner, spotted in its name, owner.info or notes."""

    kind: Literal["callsign", "email", "handle", "url"]
    value: str
    source: Literal["name", "owner_info", "notes"]


class ContactOwnerInfo(BaseModel):
    """Who runs a node, as far as this server knows.

    ``firmware_*`` is what the node itself reported (repeater / room server
    ``owner.info``) and is only ever written by a fetch. ``notes`` is the
    operator's own free text and is only ever written by hand.
    """

    public_key: str
    firmware_owner_info: str | None = Field(
        default=None, description="owner.info the node reported on its last answered fetch"
    )
    firmware_version: str | None = None
    fetched_at: int | None = Field(
        default=None, description="Last time the node answered an owner-info request"
    )
    attempted_at: int | None = Field(
        default=None, description="Last time an owner-info request was tried, answered or not"
    )
    attempt_status: str | None = Field(
        default=None,
        description="Outcome of the last attempt: ok, no_reply, login_failed or error",
    )
    notes: str = Field(default="", description="Operator's own notes about the owner")
    notes_updated_at: int | None = None
    notified_at: int | None = Field(
        default=None, description="When the operator last marked the owner as contacted"
    )
    hints: list[ContactOwnerHint] = Field(default_factory=list)


class ContactOwnerUpdateRequest(BaseModel):
    notes: str | None = Field(
        default=None, max_length=2000, description="Replace the notes; omit to leave them"
    )
    notified: bool | None = Field(
        default=None,
        description="true stamps notified_at with now, false clears it; omit to leave it",
    )


class OwnerOutreachItem(BaseModel):
    public_key: str
    name: str | None = None
    type: int = 0
    issue: Literal["clock_drift", "unset_clock"]
    drift_seconds: int = Field(description="Newest reading; positive = node ahead of us")
    severity: Literal["in_sync", "minor", "major", "severe"]
    readings: int = Field(description="Recent readings that all agree on the problem")
    last_observed_at: int
    recently_notified: bool = Field(
        description="Owner was marked contacted within the lookback, so give them time"
    )
    owner: ContactOwnerInfo


class OwnerOutreachResponse(BaseModel):
    """Nodes with a problem worth telling their owner about."""

    generated_at: int
    lookback_seconds: int
    threshold_seconds: int = Field(description="A reading beyond this is a problem")
    min_readings: int
    nodes_measured: int = Field(description="Nodes with any clock reading in the lookback")
    median_drift_seconds: float | None = Field(
        default=None, description="Signed median of every node's newest reading (unset excluded)"
    )
    server_clock_suspect: bool = Field(
        description="The median itself is beyond the threshold, so this server's clock is the "
        "likelier culprit"
    )
    items: list[OwnerOutreachItem]


class NodeStatsResponse(BaseModel):
    """Everything the node stats page shows for one node over one window."""

    public_key: str
    name: str | None = None
    type: int = Field(description="Contact type (1=Chat, 2=Repeater, 3=Room, 4=Sensor)")
    window: str = Field(description="Window key the snapshot was built for (see STATS_WINDOWS)")
    window_seconds: int | None = Field(
        default=None, description="Seconds the window covers; null for the unbounded 'all'"
    )
    generated_at: int = Field(description="Server clock when the snapshot was built")
    clock_drift: NodeClockDriftStats | None = Field(
        default=None, description="Null when this node's clock has never been measured"
    )
    owner: ContactOwnerInfo | None = Field(
        default=None,
        description="Owner info and notes. Always present; the section edits it, so it "
        "exists even while empty",
    )


class TelemetryHistoryEntry(BaseModel):
    timestamp: int
    data: dict


# ---------------------------------------------------------------------------
# Bots workspace
# ---------------------------------------------------------------------------


class BotUiTrigger(BaseModel):
    """A trigger added on the bot's Triggers tab (not declared in code).

    ``kind`` is one of ``keyword`` / ``cron``; ``spec`` is the keyword text or
    the cron expression. Code-declared triggers are derived from the source at
    load time and are not stored here.
    """

    kind: str
    spec: str


class LlmDownload(BaseModel):
    """One model file the tinyllm bot has downloaded."""

    folder: str
    filename: str
    name: str
    size_bytes: int
    # An unfinished download left behind by a restart or a network failure.
    partial: bool = False
    loaded: bool = False
    # Being downloaded or loaded right now.
    active: bool = False
    # Enabled bots set to this model; it cannot be deleted while there are any.
    used_by: list[str] = Field(default_factory=list)


class LlmDownloads(BaseModel):
    models: list[LlmDownload]
    free_bytes: int | None = None


class Bot(BaseModel):
    id: str
    name: str
    category: str = "Custom"
    description: str = ""
    # The few lines under the one-liner: what it answers, what it needs.
    long_description: str = ""
    code: str = ""
    enabled: bool = False
    admin_only: bool = False
    respond_to_dms: bool = True
    # Private: still answers, but help / bots and the tinyllm notes never list it.
    private: bool = False
    # ``{"channels": ..., "rooms": ...}``, each ``"all"`` / ``"none"`` /
    # ``{"only"|"except": [keys]}``. Rooms are opt-in: a new bot starts with an
    # empty pick list, and a missing ``rooms`` key means no room at all (scopes
    # written before rooms existed say nothing about them).
    scope: dict = Field(default_factory=default_bot_scope)
    cooldown_seconds: float = 0
    per_user_cooldown_seconds: float = 0
    queue_threshold_seconds: float = 0
    # How long one run may take before the engine stops it (1-120 s).
    timeout_seconds: float = 10
    settings_schema: list[dict] = Field(default_factory=list)
    settings: dict = Field(default_factory=dict)
    ui_triggers: list[dict] = Field(default_factory=list)
    builtin_key: str | None = None
    builtin_version: str | None = None
    modified: bool = False
    last_error: str | None = None
    sort_order: int = 0
    created_at: int = 0
    updated_at: int = 0
    # Derived at load time from the code (not stored):
    declared_keywords: list[str] = Field(default_factory=list)
    declared_crons: list[str] = Field(default_factory=list)
    declared_events: list[str] = Field(default_factory=list)
    declared_webhooks: list[str] = Field(default_factory=list)
    # True when the bot runs on every in-scope message (on_message, or a legacy
    # bot), so its run count says nothing about how often anyone used it.
    listens_to_all_messages: bool = False
    is_legacy: bool = False
    load_error: str | None = None
    runs_24h: int = 0
    # False for the built-ins the operator may disable but not delete.
    deletable: bool = True


class BotCreateRequest(BaseModel):
    name: str
    category: str = "Custom"
    description: str = ""
    long_description: str = ""
    code: str = ""
    enabled: bool = False
    from_builtin_key: str | None = None


class BotUpdateRequest(BaseModel):
    name: str | None = None
    category: str | None = None
    description: str | None = None
    long_description: str | None = None
    code: str | None = None
    enabled: bool | None = None
    admin_only: bool | None = None
    respond_to_dms: bool | None = None
    private: bool | None = None
    scope: dict | None = None
    cooldown_seconds: float | None = None
    per_user_cooldown_seconds: float | None = None
    queue_threshold_seconds: float | None = None
    timeout_seconds: float | None = Field(default=None, ge=1, le=120)
    settings: dict | None = None
    ui_triggers: list[dict] | None = None


class BotTestTranscriptMessage(BaseModel):
    text: str
    outgoing: bool = False


class BotTestRequest(BaseModel):
    text: str
    is_dm: bool = False
    is_room: bool = False
    sender_name: str = "TestUser"
    sender_key: str | None = None
    channel_key: str | None = None
    channel_name: str | None = None
    room_key: str | None = None
    room_name: str | None = None
    # The Test tab's earlier exchanges in this conversation, oldest first (the
    # panel's own messages; test runs store nothing). Bots that read a
    # conversation's history use it in place of the stored messages.
    transcript: list[BotTestTranscriptMessage] = Field(default_factory=list, max_length=200)


class BotTestResponse(BaseModel):
    matched: bool
    trigger: str | None = None
    duration_ms: int = 0
    replies: list[dict] = Field(default_factory=list)
    error: str | None = None
    logs: list[str] = Field(default_factory=list)


class BotRun(BaseModel):
    id: int
    bot_id: str
    bot_name: str = ""
    started_at: int
    duration_ms: int | None = None
    trigger: str
    sender_name: str | None = None
    sender_key: str | None = None
    channel_key: str | None = None
    channel_name: str | None = None
    is_dm: bool = False
    result: str
    replies: int = 0
    error: str | None = None
    test_run: bool = False


class BotSchedule(BaseModel):
    id: str
    label: str
    cron: str
    channel_key: str
    flood_scope: str | None = None
    message: str
    enabled: bool = True
    last_run_at: int | None = None
    last_result: str | None = None
    created_at: int = 0
    next_run_at: int | None = None
    channel_name: str | None = None


class BotScheduleCreateRequest(BaseModel):
    label: str
    cron: str
    channel_key: str
    message: str
    flood_scope: str | None = None
    enabled: bool = True


class BotScheduleUpdateRequest(BaseModel):
    label: str | None = None
    cron: str | None = None
    channel_key: str | None = None
    message: str | None = None
    flood_scope: str | None = None
    enabled: bool | None = None


class BotFeed(BaseModel):
    id: str
    name: str
    feed_type: str = "rss"
    url: str
    channel_key: str
    interval_seconds: int = 1800
    format: str
    items_path: str | None = None
    enabled: bool = True
    last_item_id: str | None = None
    last_check_at: int | None = None
    last_error: str | None = None
    error_count: int = 0
    items_posted: int = 0
    max_posts_per_check: int = 3
    created_at: int = 0
    channel_name: str | None = None


class BotFeedCreateRequest(BaseModel):
    name: str
    feed_type: str = "rss"
    url: str
    channel_key: str
    interval_seconds: int = 1800
    format: str = "{title|truncate:120}\n{link}"
    items_path: str | None = None
    max_posts_per_check: int = 3
    enabled: bool = True


class BotFeedUpdateRequest(BaseModel):
    name: str | None = None
    feed_type: str | None = None
    url: str | None = None
    channel_key: str | None = None
    interval_seconds: int | None = None
    format: str | None = None
    items_path: str | None = None
    max_posts_per_check: int | None = None
    enabled: bool | None = None


class BotFeedTestRequest(BaseModel):
    url: str
    feed_type: str = "rss"
    items_path: str | None = None
    format: str = "{title|truncate:120}\n{link}"


class BotAdminUser(BaseModel):
    public_key: str
    name: str = ""


class BotEngineSettings(BaseModel):
    command_prefix: str = "!"
    require_prefix: bool = False
    mention_mode: str = "also"
    global_reply_seconds: float = 10
    per_user_seconds: float = 30
    tx_spacing_seconds: float = 2.0
    max_response_hops: int = 64
    default_language: str = "en"
    auto_detect_language: bool = True
    banned_users: list[str] = Field(default_factory=list)
    profanity_mode: str = "off"
    admin_users: list[BotAdminUser] = Field(default_factory=list)
    # How to reach whoever runs these bots; `!author` / `!source` answer with it.
    author_contact: str = ""


class BotEngineSettingsUpdate(BaseModel):
    command_prefix: str | None = None
    require_prefix: bool | None = None
    mention_mode: str | None = None
    global_reply_seconds: float | None = None
    per_user_seconds: float | None = None
    tx_spacing_seconds: float | None = None
    max_response_hops: int | None = None
    default_language: str | None = None
    auto_detect_language: bool | None = None
    banned_users: list[str] | None = None
    profanity_mode: str | None = None
    admin_users: list[BotAdminUser] | None = None
    author_contact: str | None = None


class BotEngineStatus(BaseModel):
    settings: BotEngineSettings
    disabled_until_restart: bool = False
    disabled_by_env: bool = False
    total_bots: int = 0
    enabled_bots: int = 0
    erroring_bots: int = 0
    runs_24h: int = 0


class BotLogEntry(BaseModel):
    timestamp: float
    level: str
    source: str
    message: str


# ---------------------------------------------------------------------------
# AI assistant (app/assistant/, see app/assistant/AGENTS_assistant.md)
# ---------------------------------------------------------------------------

AssistantProvider = Literal["claude", "deepseek", "gemini"]
AssistantDeepSeekAuth = Literal["account", "api_key"]
AssistantEffort = Literal["low", "medium", "high", "xhigh", "max"]


class AssistantSettings(BaseModel):
    provider: AssistantProvider = "claude"
    model: str = Field(default="claude-opus-5-5", description="Claude model")
    effort: AssistantEffort = Field(default="medium", description="Claude effort level")
    require_approval: bool = Field(
        default=True,
        description=(
            "When true, every tool call that changes something (sends, settings, bots, "
            "schedules) waits for the operator to approve it in the chat"
        ),
    )
    max_tool_rounds: int = Field(default=25, ge=1, le=100)
    custom_instructions: str = ""
    api_key_set: bool = Field(
        default=False, description="Whether an API key is stored (the key itself is never returned)"
    )
    api_key_from_env: bool = Field(
        default=False, description="Whether ANTHROPIC_API_KEY is set in the server environment"
    )
    deepseek_model: str = "deepseek-v4-pro"
    deepseek_auth: AssistantDeepSeekAuth = Field(
        default="account",
        description=(
            "How DeepSeek is reached: 'account' spends the signed-in DeepSeek account's "
            "balance, 'api_key' uses a DeepSeek API key"
        ),
    )
    deepseek_api_key_set: bool = False
    deepseek_api_key_from_env: bool = Field(
        default=False, description="Whether DEEPSEEK_API_KEY is set in the server environment"
    )
    deepseek_account_signed_in: bool = False
    deepseek_account_label: str = Field(
        default="", description="Name, email or phone of the signed-in DeepSeek account"
    )
    gemini_model: str = "gemini-3.8-flash"
    gemini_api_key_set: bool = False
    gemini_api_key_from_env: bool = Field(
        default=False,
        description="Whether GEMINI_API_KEY (or GOOGLE_API_KEY) is set in the server environment",
    )
    ready: bool = Field(
        default=False, description="Whether the selected provider has a credential to call with"
    )


class AssistantSettingsUpdate(BaseModel):
    provider: AssistantProvider | None = None
    model: str | None = Field(default=None, min_length=1, max_length=100)
    effort: AssistantEffort | None = None
    require_approval: bool | None = None
    max_tool_rounds: int | None = Field(default=None, ge=1, le=100)
    custom_instructions: str | None = Field(default=None, max_length=8000)
    api_key: str | None = Field(
        default=None, description="New Claude API key; empty string clears the stored key"
    )
    deepseek_model: str | None = Field(default=None, min_length=1, max_length=100)
    deepseek_auth: AssistantDeepSeekAuth | None = None
    deepseek_api_key: str | None = Field(
        default=None, description="New DeepSeek API key; empty string clears the stored key"
    )
    gemini_model: str | None = Field(default=None, min_length=1, max_length=100)
    gemini_api_key: str | None = Field(
        default=None, description="New Gemini API key; empty string clears the stored key"
    )


class AssistantDeepSeekLoginStart(BaseModel):
    locale: str | None = Field(default=None, max_length=20, description="Browser language")


class AssistantDeepSeekLoginComplete(BaseModel):
    callback_url: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "The address the browser ended on after approving (http://127.0.0.1:…/oauth/"
            "callback?code=…&state=…), pasted when this server could not receive it itself"
        ),
    )


class AssistantDeepSeekLoginStatus(BaseModel):
    status: Literal["idle", "pending", "signed_in", "failed", "expired"]
    authorize_url: str | None = None
    redirect_uri: str | None = None
    expires_at: int | None = None
    error: str | None = None
    account_label: str = ""


class AssistantConversationSummary(BaseModel):
    id: str
    title: str
    origin: Literal["chat", "task"] = "chat"
    task_id: str | None = None
    created_at: int
    updated_at: int


class AssistantMessageRecord(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: list[dict] = Field(description="Provider-format content blocks, stored verbatim")
    created_at: int
    provider: str | None = Field(
        default=None, description="Provider that wrote an assistant turn (null for user turns)"
    )


class AssistantPendingToolCall(BaseModel):
    id: str
    name: str
    input: dict
    summary: str
    needs_approval: bool


class AssistantConversation(AssistantConversationSummary):
    messages: list[AssistantMessageRecord] = Field(default_factory=list)
    pending_tool_calls: list[AssistantPendingToolCall] = Field(default_factory=list)
    busy: bool = False
    can_continue: bool = Field(
        default=False,
        description="The last answer failed or was cut short and can be retried",
    )


class AssistantCreateConversationRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class AssistantRenameConversationRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class AssistantRunRequest(BaseModel):
    """Retry or regenerate: only the operator's time zone is needed."""

    timezone: str | None = None


class AssistantEditMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    timezone: str | None = None


class AssistantSendRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    timezone: str | None = Field(
        default=None, description="The operator's IANA time zone (e.g. America/Toronto)"
    )


class AssistantApprovalRequest(BaseModel):
    approve: bool
    timezone: str | None = None


class AssistantTask(BaseModel):
    id: str
    name: str
    kind: Literal["message", "prompt"]
    cron: str | None = None
    run_at: int | None = None
    timezone: str = "UTC"
    target_type: Literal["channel", "contact"] | None = None
    target_key: str | None = None
    target_name: str | None = None
    text: str | None = None
    prompt: str | None = None
    enabled: bool = True
    next_run_at: int | None = None
    last_run_at: int | None = None
    last_result: str | None = None
    last_conversation_id: str | None = None
    created_at: int = 0


class AssistantTaskCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["message", "prompt"]
    cron: str | None = None
    run_at: int | None = Field(default=None, description="Unix time of a one-shot run")
    timezone: str = "UTC"
    target_type: Literal["channel", "contact"] | None = None
    target_key: str | None = None
    text: str | None = Field(default=None, max_length=1000)
    prompt: str | None = Field(default=None, max_length=8000)
    enabled: bool = True


class AssistantTaskUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    cron: str | None = None
    run_at: int | None = None
    timezone: str | None = None
    target_type: Literal["channel", "contact"] | None = None
    target_key: str | None = None
    text: str | None = Field(default=None, max_length=1000)
    prompt: str | None = Field(default=None, max_length=8000)
    enabled: bool | None = None


class Identity(BaseModel):
    """An extra MeshCore identity this server receives direct messages for."""

    public_key: str
    name: str
    enabled: bool
    listen_only: bool = Field(
        default=False,
        description="Receive without acknowledging or advertising: another node holds this key",
    )
    created_at: int
    last_advert_at: int | None = None
    message_count: int = 0
    unread_count: int = 0


class IdentityMessage(BaseModel):
    """A direct message to or from an extra identity (never one of the radio's own).

    ``contact_key`` and ``sender_name`` are the other party in both directions.
    """

    id: int
    identity_key: str
    contact_key: str
    sender_name: str | None = None
    text: str
    sender_timestamp: int
    received_at: int
    path: str | None = None
    path_len: int | None = None
    rssi: int | None = None
    snr: float | None = None
    outgoing: bool = False
    ack_state: Literal[
        "pending",
        "sent",
        "failed",
        "unsupported",
        "listen_only",
        "recovered",
        "waiting",
        "delivered",
        "undelivered",
    ] = Field(
        description="Incoming: whether the radio accepted our acknowledgement (pending, sent, "
        "failed, unsupported, listen_only), or recovered later from a stored packet and never "
        "acknowledged. Outgoing: pending, waiting (transmitted, not yet "
        "acknowledged), delivered, undelivered, failed (never transmitted) or unsupported"
    )
    read: bool = False
