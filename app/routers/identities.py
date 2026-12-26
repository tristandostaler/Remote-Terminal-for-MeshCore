"""Extra MeshCore identities: keys, adverts and their inboxes. See ``app/identities.py``."""

import logging
import time

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app import identities
from app.config import settings as server_settings
from app.models import Identity, IdentityMessage
from app.repository import ContactRepository, IdentityRepository
from app.services.radio_runtime import radio_runtime as radio_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/identities", tags=["identities"])

_FIRMWARE_TOO_OLD = (
    "This radio's firmware cannot send for extra identities. "
    "Update it to companion firmware v1.16.0 or newer."
)


class IdentitiesResponse(BaseModel):
    identities: list[Identity]
    raw_packet_unsupported: bool = Field(
        description="The connected radio refused to send for extra identities (firmware < v1.16.0)"
    )
    key_export_enabled: bool


class IdentityCreate(BaseModel):
    name: str
    private_key: str | None = Field(
        default=None, description="128 hex characters. Left out, a new key is generated."
    )
    listen_only: bool = False


class IdentityUpdate(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    listen_only: bool | None = Field(
        default=None, description="Keep receiving, but stop acknowledging and advertising"
    )


class IdentityAdvertise(BaseModel):
    flood: bool = True


class IdentitySend(BaseModel):
    contact_key: str = Field(description="Full public key of the recipient, a known contact")
    text: str


class IdentityMarkRead(BaseModel):
    up_to_id: int


async def _require(public_key: str) -> Identity:
    identity = await IdentityRepository.get(public_key)
    if identity is None:
        raise HTTPException(status_code=404, detail="Unknown identity")
    return identity


def _valid_name(name: str) -> str:
    try:
        return identities.validate_name(name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=IdentitiesResponse)
async def list_identities() -> IdentitiesResponse:
    return IdentitiesResponse(
        identities=await IdentityRepository.list_all(),
        raw_packet_unsupported=radio_manager.raw_packet_unsupported,
        key_export_enabled=server_settings.enable_local_private_key_export,
    )


@router.post("", response_model=Identity)
async def create_identity(request: IdentityCreate) -> Identity:
    name = _valid_name(request.name)
    own = identities.radio_public_key()
    existing = await IdentityRepository.list_all()
    if request.private_key:
        try:
            private_key = identities.parse_private_key(request.private_key)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    else:
        used = {int(i.public_key[:2], 16) for i in existing} | ({own[0]} if own else set())
        private_key = identities.generate_private_key(used)
    public_key = identities.derive_public_key(private_key)
    if public_key == own:
        raise HTTPException(status_code=409, detail="This is already the radio's own identity")
    if public_key.hex() in {i.public_key for i in existing}:
        raise HTTPException(status_code=409, detail="This identity was already added")
    await IdentityRepository.create(
        public_key=public_key.hex(),
        private_key=private_key.hex(),
        name=name,
        now=int(time.time()),
        listen_only=request.listen_only,
    )
    await identities.reload()
    logger.info("Added identity %s (%s...)", name, public_key.hex()[:12])
    return await _require(public_key.hex())


@router.patch("/{public_key}", response_model=Identity)
async def update_identity(public_key: str, request: IdentityUpdate) -> Identity:
    identity = await _require(public_key)
    await IdentityRepository.update(
        identity.public_key,
        name=None if request.name is None else _valid_name(request.name),
        enabled=request.enabled,
        listen_only=request.listen_only,
    )
    await identities.reload()
    return await _require(identity.public_key)


@router.delete("/{public_key}")
async def delete_identity(public_key: str) -> dict:
    """Delete an identity, its private key and every message received for it."""
    identity = await _require(public_key)
    await IdentityRepository.delete(identity.public_key)
    await identities.reload()
    logger.info("Deleted identity %s (%s...)", identity.name, identity.public_key[:12])
    return {"status": "ok"}


@router.get("/{public_key}/private-key")
async def get_identity_private_key(public_key: str) -> dict:
    """Gated behind MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT=true, like the radio's key."""
    if not server_settings.enable_local_private_key_export:
        raise HTTPException(
            status_code=403,
            detail="Private key export is disabled "
            "(set MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT=true)",
        )
    key = identities.get_key((await _require(public_key)).public_key)
    if key is None:
        raise HTTPException(status_code=404, detail="Unknown identity")
    return {"private_key": key.private_key.hex()}


@router.post("/{public_key}/advertise", response_model=Identity)
async def advertise_identity(public_key: str, request: IdentityAdvertise) -> Identity:
    """Announce this identity on the mesh so others can add it as a contact."""
    radio_manager.require_connected()
    identity = await _require(public_key)
    key = identities.get_key(identity.public_key)
    if key is None or not identity.enabled:
        raise HTTPException(status_code=409, detail="Turn this identity on first")
    if identity.listen_only:
        raise HTTPException(status_code=409, detail="This identity is set to listen only")
    try:
        await identities.send_advert(key, flood=request.flood)
    except identities.RawPacketUnsupportedError as exc:
        raise HTTPException(
            status_code=422,
            detail=_FIRMWARE_TOO_OLD,
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=f"Advert not sent: {exc}") from exc
    return await _require(identity.public_key)


@router.post("/{public_key}/messages", response_model=IdentityMessage)
async def send_identity_message(public_key: str, request: IdentitySend) -> IdentityMessage:
    """Send a direct message as this identity.

    Returns once it is queued; progress arrives as ``identity_message`` events.
    """
    identity = await _require(public_key)
    contact = await ContactRepository.get_by_key(request.contact_key.lower())
    if contact is None or len(contact.public_key) != 64:
        raise HTTPException(status_code=404, detail="Unknown contact")
    radio_manager.require_connected()
    if identity.listen_only:
        raise HTTPException(status_code=409, detail="This identity is set to listen only")
    if not identities.may_transmit(identity.public_key):
        raise HTTPException(status_code=409, detail="This identity is turned off")
    if radio_manager.raw_packet_unsupported:
        raise HTTPException(status_code=422, detail=_FIRMWARE_TOO_OLD)
    try:
        return await identities.send_message(identity.public_key, contact, request.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{public_key}/messages", response_model=list[IdentityMessage])
async def list_identity_messages(
    public_key: str,
    limit: int = Query(default=100, ge=1, le=500),
    before_id: int | None = Query(default=None),
) -> list[IdentityMessage]:
    """Messages to and from this identity, newest first."""
    identity = await _require(public_key)
    return await IdentityRepository.list_messages(
        identity.public_key, limit=limit, before_id=before_id
    )


@router.post("/{public_key}/mark-read")
async def mark_identity_read(public_key: str, request: IdentityMarkRead) -> dict:
    identity = await _require(public_key)
    await IdentityRepository.mark_read(identity.public_key, up_to_id=request.up_to_id)
    return {"status": "ok"}
