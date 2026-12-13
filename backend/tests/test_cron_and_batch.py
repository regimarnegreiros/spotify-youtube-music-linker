import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from backend.app.config import settings
from backend.app.routers.cron import _run_daily_sync, verify_cron_secret
from backend.app.schemas.playlist import TrackItem
from backend.app.services.sync_engine import SyncEngine


def test_verify_cron_secret(monkeypatch):
    monkeypatch.setattr(settings, "CRON_SECRET", "")
    req_empty = SimpleNamespace(headers={"authorization": "Bearer abc"})
    with pytest.raises(HTTPException) as exc_503:
        verify_cron_secret(req_empty)
    assert exc_503.value.status_code == 503

    monkeypatch.setattr(settings, "CRON_SECRET", "super-cron-secret-123456")

    with pytest.raises(HTTPException) as exc_missing:
        verify_cron_secret(SimpleNamespace(headers={}))
    assert exc_missing.value.status_code == 401

    with pytest.raises(HTTPException) as exc_wrong:
        verify_cron_secret(SimpleNamespace(headers={"authorization": "Bearer wrong-secret"}))
    assert exc_wrong.value.status_code == 401

    # Deve passar sem exceção com segredo exato
    verify_cron_secret(SimpleNamespace(headers={"authorization": "Bearer super-cron-secret-123456"}))


def test_run_daily_sync_respects_opt_in_and_keepalive(monkeypatch):
    class FakeResult:
        def __init__(self, rows=None, rowcount=0):
            self._rows = rows or []
            self.rowcount = rowcount

        def scalars(self):
            return self

        def all(self):
            return self._rows

    class FakeDB:
        def __init__(self):
            self.calls = 0
            self.executed_sql = []

        async def execute(self, stmt):
            self.calls += 1
            self.executed_sql.append(str(stmt))
            if self.calls == 1:
                return FakeResult()
            if self.calls == 2:
                return FakeResult(rowcount=3)
            if self.calls == 3:
                # Apenas usuário 1 (approved + auto_sync_enabled=True) retornado pela query filtrada
                return FakeResult(rows=[SimpleNamespace(id=1, status="approved", auto_sync_enabled=True)])
            if self.calls == 4:
                return FakeResult(rows=[SimpleNamespace(id=10, name="Rock", sync_enabled=True, is_unlinked=False)])
            return FakeResult()

        async def commit(self):
            pass

    synced_pairs = []

    async def fake_ensure(db, uid):
        return []

    async def fake_sync(uid, pid, force=False):
        synced_pairs.append((uid, pid, force))
        return {"status": "success"}

    from backend.app.services import sync_engine as engine_module
    monkeypatch.setattr(engine_module.sync_engine, "ensure_liked_mirrors", fake_ensure)
    monkeypatch.setattr(engine_module.sync_engine, "sync_playlist_pair", fake_sync)

    fake_db = FakeDB()
    res = asyncio.run(_run_daily_sync(fake_db))

    assert res["status"] == "ok"
    assert res["keep_alive"] is True
    assert "SELECT 1" in fake_db.executed_sql[0]
    assert res["expired_sessions_cleaned"] == 3
    assert res["users_processed"] == 1
    assert res["playlists_synced"] == 1
    assert synced_pairs == [(1, 10, False)]


def test_sync_playlist_step_pagination(monkeypatch):
    from backend.app.services import sync_engine as engine_module

    engine = SyncEngine()
    fake_lp = SimpleNamespace(
        id=99,
        user_id=1,
        name="Favoritas",
        spotify_id="sp_pl",
        ytmusic_id="ytm_pl",
        is_liked_mirror=False,
        sync_enabled=True,
        is_unlinked=False,
    )

    class FakeExecRes:
        def __init__(self, scalar=None):
            self._scalar = scalar

        def scalar_one_or_none(self):
            return self._scalar

    class FakeSession:
        async def execute(self, stmt):
            return FakeExecRes(fake_lp)

        async def commit(self):
            pass

        def add(self, obj):
            pass

    @asynccontextmanager
    async def fake_session_ctx():
        yield FakeSession()

    monkeypatch.setattr(engine_module, "AsyncSessionLocal", fake_session_ctx)

    tracks = [
        TrackItem(id="sp1", title="Song 1", artist="Artist 1", duration_ms=180000, duration_str="3:00"),
        TrackItem(id="sp2", title="Song 2", artist="Artist 2", duration_ms=190000, duration_str="3:10"),
        TrackItem(id="sp3", title="Song 3", artist="Artist 3", duration_ms=200000, duration_str="3:20"),
    ]
    sp_map = {t.id: t for t in tracks}

    engine.log_action = AsyncMock()
    engine._check_playlist_existence = AsyncMock(return_value=None)
    engine._fetch_platform_tracks = AsyncMock(return_value=(tracks, []))
    engine._compute_sync_diff = AsyncMock(return_value={
        "sp_map": sp_map,
        "ytm_map": {},
        "sp_removed_ids": set(),
        "ytm_removed_ids": set(),
        "to_match_sp_ordered": ["sp1", "sp2", "sp3"],
        "to_match_ytm_ordered": [],
    })
    engine._process_match_batch = AsyncMock(return_value={"added_sp": 0, "added_ytm": 1, "unmatched": 0})
    engine._finalize_playlist_sync = AsyncMock(return_value=(3, 3))

    async def run():
        # Lote 1: processa 2 de 3 -> done=False
        step1 = await engine.sync_playlist_step(user_id=1, playlist_id=99, batch_size=2)
        assert step1["done"] is False
        assert step1["processed"] == 2
        assert step1["total"] == 3
        assert step1["skip_sp_ids"] == ["sp1", "sp2"]

        # Lote 2: processa o 3º item -> done=True e finaliza snapshot
        step2 = await engine.sync_playlist_step(
            user_id=1,
            playlist_id=99,
            batch_size=2,
            skip_sp_ids=step1["skip_sp_ids"],
            skip_ytm_ids=step1["skip_ytm_ids"],
            processed=step1["processed"],
            total=step1["total"],
        )
        assert step2["done"] is True
        assert step2["processed"] == 3
        assert step2["total"] == 3
        assert step2["spotify_count"] == 3
        assert step2["ytmusic_count"] == 3
        engine._finalize_playlist_sync.assert_awaited_once()

    asyncio.run(run())


def test_health_and_cron_auth_before_db(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    monkeypatch.setattr(settings, "DATABASE_URL", "")
    monkeypatch.setattr(settings, "CRON_SECRET", "test-secret")

    client = TestClient(app)

    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok", "database_configured": False}

    cron_resp = client.post("/api/cron/daily-sync")
    assert cron_resp.status_code == 401

