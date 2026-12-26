"""Pytest configuration and shared fixtures."""

import asyncio
import os
import shutil
import tempfile
from pathlib import Path

import httpx
import pytest

from app.database import Database

# Use an isolated file-backed SQLite DB for tests that import app.main/TestClient.
# This must be set before app.config/app.database are imported, otherwise the global
# Database instance will bind to the default runtime DB (data/meshcore.db).
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="meshcore-pytest-"))
_TEST_DB_PATH = _TEST_DB_DIR / "meshcore.db"
os.environ.setdefault("MESHCORE_DATABASE_PATH", str(_TEST_DB_PATH))


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_db_dir():
    """Clean up temporary pytest DB directory after the test session."""
    yield
    shutil.rmtree(_TEST_DB_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def fresh_radio_operation_lock():
    """Give every test its own radio operation lock.

    ``radio_manager`` is a process-wide singleton, but each async test runs on a
    new event loop. An asyncio.Lock binds to the loop that first waits on it, and
    a background task torn down with an earlier test's loop can leave it held,
    so a later test would fail with "bound to a different event loop".
    """
    from app.radio import radio_manager

    radio_manager._operation_lock = None
    yield
    radio_manager._operation_lock = None


@pytest.fixture
async def test_db():
    """Create an in-memory test database with schema + migrations."""
    from app.repository import (
        aeic_image,
        assistant,
        channels,
        contact_owner,
        contact_telemetry,
        contacts,
        identities,
        live_feed,
        messages,
        noise_floor,
        raw_packets,
        repeater_telemetry,
        room_poll,
        settings,
        unsupported_media,
        virtual_node_channel_slots,
        virtual_node_clients,
    )
    from app.repository import bots as bots_repo
    from app.repository import fanout as fanout_repo

    db = Database(":memory:")
    await db.connect()

    submodules = [
        assistant,
        contacts,
        channels,
        messages,
        raw_packets,
        noise_floor,
        settings,
        fanout_repo,
        bots_repo,
        repeater_telemetry,
        contact_telemetry,
        room_poll,
        aeic_image,
        unsupported_media,
        virtual_node_channel_slots,
        virtual_node_clients,
        live_feed,
        contact_owner,
        identities,
    ]
    originals = [(mod, mod.db) for mod in submodules]

    for mod in submodules:
        mod.db = db

    # Also patch the db reference used by the packets router for VACUUM
    import app.routers.packets as packets_module

    original_packets_db = packets_module.db
    packets_module.db = db

    try:
        yield db
    finally:
        # A historical decrypt sweep is a background task over this database.
        # Left running, it would keep scanning into the next test -- or into a
        # closed connection -- so the queue is dropped before the DB goes away.
        from app.services import historical_decrypt

        historical_decrypt.stop_sweeps()
        await asyncio.sleep(0)

        for mod, original in originals:
            mod.db = original
        packets_module.db = original_packets_db
        await db.disconnect()


@pytest.fixture
def client():
    """Create an httpx AsyncClient for testing the app."""
    from app.main import app

    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.fixture
def captured_broadcasts():
    """Capture WebSocket broadcasts for verification."""
    broadcasts = []

    def mock_broadcast(event_type: str, data: dict, **kwargs):
        broadcasts.append({"type": event_type, "data": data})

    return broadcasts, mock_broadcast
