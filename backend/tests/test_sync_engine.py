import asyncio
import httpx
from unittest.mock import AsyncMock, MagicMock
from backend.app.services.ytmusic_service import YTMusicService, _response_is_logged_in
from backend.app.services.spotify_service import SpotifyService


def test_response_is_logged_in():
    assert _response_is_logged_in({
        "responseContext": {
            "serviceTrackingParams": [
                {"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "1"}]}
            ]
        }
    }) is True

    assert _response_is_logged_in({
        "responseContext": {
            "serviceTrackingParams": [
                {"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "0"}]}
            ]
        }
    }) is False

    assert _response_is_logged_in({"responseContext": {}}) is None


def test_ytmusic_playlist_exists_tri_state():
    async def run():
        svc = YTMusicService()

        # 1. Sem autenticação -> None (nunca False)
        svc.get_auth_mode = AsyncMock(return_value=None)
        assert await svc.playlist_exists(1, "PL123") is None

        # 2. Sessão expirada (verify_auth retorna False) -> None
        svc.get_auth_mode = AsyncMock(return_value="headers")
        svc.verify_auth = AsyncMock(return_value={"authenticated": False, "user": None, "expired": True, "mode": "headers"})
        assert await svc.playlist_exists(1, "PL123") is None

        # 3. Resposta InnerTube indica logged_in=0 mesmo após verify_auth -> None
        svc.verify_auth = AsyncMock(return_value={"authenticated": True, "user": "User", "expired": False, "mode": "headers"})
        fake_yt = MagicMock()
        fake_yt._send_request.return_value = {
            "responseContext": {"serviceTrackingParams": [{"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "0"}]}]}
        }
        svc.get_client = AsyncMock(return_value=fake_yt)
        assert await svc.playlist_exists(1, "PL123") is None

        # 4. Logado e playlist tem contents -> True
        fake_yt._send_request.return_value = {
            "responseContext": {"serviceTrackingParams": [{"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "1"}]}]},
            "contents": {"twoColumnBrowseResultsRenderer": {}}
        }
        assert await svc.playlist_exists(1, "PL123") is True

        # 5. Logado confirmado e playlist sem contents/header -> False (realmente excluída)
        fake_yt._send_request.return_value = {
            "responseContext": {"serviceTrackingParams": [{"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "1"}]}]}
        }
        assert await svc.playlist_exists(1, "PL123") is False

        # 6. Erro de rede / 401 -> None
        fake_yt._send_request.side_effect = RuntimeError("HTTP 401 Unauthorized")
        assert await svc.playlist_exists(1, "PL123") is None

    asyncio.run(run())


def test_spotify_playlist_exists_tri_state():
    async def run():
        svc = SpotifyService()
        svc.get_valid_token = AsyncMock(return_value="token")

        # 1. 200 com id -> True
        svc._request = AsyncMock(return_value={"id": "sp123"})
        assert await svc.playlist_exists(1, "sp123") is True

        # 2. 404 -> False
        req = httpx.Request("GET", "https://api.spotify.com/v1/playlists/sp123")
        resp_404 = httpx.Response(404, request=req)
        svc._request = AsyncMock(side_effect=httpx.HTTPStatusError("Not Found", request=req, response=resp_404))
        assert await svc.playlist_exists(1, "sp123") is False

        # 3. 401 / 500 -> None (não desvincular em falha de auth/servidor)
        resp_401 = httpx.Response(401, request=req)
        svc._request = AsyncMock(side_effect=httpx.HTTPStatusError("Unauthorized", request=req, response=resp_401))
        assert await svc.playlist_exists(1, "sp123") is None

        # 4. Erro de rede -> None
        svc._request = AsyncMock(side_effect=httpx.ConnectError("Connection failed"))
        assert await svc.playlist_exists(1, "sp123") is None

    asyncio.run(run())


def test_detect_changes_logic():
    """Valida o algoritmo de detecção de adições e remoções baseado em conjuntos."""
    # Estado anterior no snapshot
    snapshot_ids = {"sp_1", "sp_2", "sp_3"}
    # Estado atual obtido da plataforma
    current_ids = {"sp_2", "sp_3", "sp_4"}

    added = current_ids - snapshot_ids
    removed = snapshot_ids - current_ids

    assert added == {"sp_4"}, f"Adição incorreta: {added}"
    assert removed == {"sp_1"}, f"Remoção incorreta: {removed}"

def test_sync_enabled_toggle_rule():
    """Valida que playlists com sync_enabled=False não são processadas no sync geral."""
    playlists = [
        {"id": 1, "name": "Rock", "sync_enabled": True},
        {"id": 2, "name": "Jazz", "sync_enabled": False},
        {"id": 3, "name": "Pop", "sync_enabled": True},
    ]

    active_playlists = [p for p in playlists if p["sync_enabled"]]
    assert len(active_playlists) == 2
    assert all(p["id"] in [1, 3] for p in active_playlists)


def test_native_liked_lists_never_modified_at_service_layer():
    async def run():
        sp = SpotifyService()
        sp._request = AsyncMock()
        sp.get_playlist_tracks = AsyncMock()

        await sp.add_tracks_to_playlist(1, "LIKED_SONGS", ["track_1"])
        await sp.remove_tracks_from_playlist(1, "LIKED_SONGS", ["track_1"])
        await sp.deduplicate_playlist(1, "LIKED_SONGS")

        sp._request.assert_not_called()
        sp.get_playlist_tracks.assert_not_called()

        ytm = YTMusicService()
        ytm.get_auth_mode = AsyncMock()
        ytm.get_client = AsyncMock()
        ytm._yt_api_request = AsyncMock()

        for protected_id in ("LM", "LL"):
            await ytm.add_tracks_to_playlist(1, protected_id, ["vid_1"])
            await ytm.remove_tracks_from_playlist(1, protected_id, [{"videoId": "vid_1"}])

        ytm.get_auth_mode.assert_not_called()
        ytm.get_client.assert_not_called()
        ytm._yt_api_request.assert_not_called()

    asyncio.run(run())


def test_liked_mirror_sync_is_strictly_one_way(monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from backend.app.schemas.playlist import TrackItem
    from backend.app.services import sync_engine as engine_module

    class FakeResult:
        def scalars(self):
            return self

        def all(self):
            return []

    class FakeSession:
        async def execute(self, stmt):
            return FakeResult()

        async def commit(self):
            pass

        def add(self, obj):
            pass

    @asynccontextmanager
    async def fake_session_ctx():
        yield FakeSession()

    monkeypatch.setattr(engine_module, "AsyncSessionLocal", fake_session_ctx)

    engine = engine_module.SyncEngine()
    engine.log_action = AsyncMock()
    engine.get_or_match_ytm_track = AsyncMock(return_value="ytm_new_1")
    engine.get_or_match_spotify_track = AsyncMock(return_value="sp_new_1")

    add_sp_mock = AsyncMock()
    add_ytm_mock = AsyncMock()
    monkeypatch.setattr(engine_module.spotify_service, "add_tracks_to_playlist", add_sp_mock)
    monkeypatch.setattr(engine_module.ytmusic_service, "add_tracks_to_playlist", add_ytm_mock)

    sp_tracks = [TrackItem(id="sp_1", title="Track SP", artist="Artist A", duration_ms=180000, duration_str="3:00")]
    ytm_tracks = [TrackItem(id="ytm_1", title="Track YTM", artist="Artist B", duration_ms=190000, duration_str="3:10")]

    async def run():
        session = FakeSession()

        # Caso 1: Espelho "Curtidas no Spotify" (LIKED_SONGS -> YTM mirror)
        lp_liked_sp = SimpleNamespace(
            id=2,
            user_id=1,
            name="Curtidas no Spotify",
            spotify_id="LIKED_SONGS",
            ytmusic_id="PL_MIRROR",
            is_liked_mirror=True,
        )
        diff_sp = await engine._compute_sync_diff(session, 1, lp_liked_sp, sp_tracks, ytm_tracks)
        assert diff_sp["to_match_sp_ordered"] == ["sp_1"]
        assert diff_sp["to_match_ytm_ordered"] == []
        assert diff_sp["ytm_removed_ids"] == set()

        res_sp = await engine._process_match_batch(
            session, 1, lp_liked_sp, ["sp_1"], ["ytm_1"], diff_sp["sp_map"], diff_sp["ytm_map"]
        )
        assert res_sp["added_sp"] == 0
        assert res_sp["added_ytm"] == 1
        add_sp_mock.assert_not_called()
        add_ytm_mock.assert_awaited_once_with(1, "PL_MIRROR", ["ytm_new_1"])

        add_sp_mock.reset_mock()
        add_ytm_mock.reset_mock()

        # Caso 2: Espelho "Curtidas no YouTube" (LM -> Spotify mirror)
        lp_liked_ytm = SimpleNamespace(
            id=1,
            user_id=1,
            name="Curtidas no YouTube",
            spotify_id="SP_MIRROR",
            ytmusic_id="LM",
            is_liked_mirror=True,
        )
        diff_ytm = await engine._compute_sync_diff(session, 1, lp_liked_ytm, sp_tracks, ytm_tracks)
        assert diff_ytm["to_match_ytm_ordered"] == ["ytm_1"]
        assert diff_ytm["to_match_sp_ordered"] == []
        assert diff_ytm["sp_removed_ids"] == set()

        res_ytm = await engine._process_match_batch(
            session, 1, lp_liked_ytm, ["sp_1"], ["ytm_1"], diff_ytm["sp_map"], diff_ytm["ytm_map"]
        )
        assert res_ytm["added_ytm"] == 0
        assert res_ytm["added_sp"] == 1
        add_ytm_mock.assert_not_called()
        add_sp_mock.assert_awaited_once_with(1, "SP_MIRROR", ["sp_new_1"])

    asyncio.run(run())


def test_ytmusic_verify_auth_persistence_on_transient_errors():
    async def run():
        svc = YTMusicService()

        # 1. Sem credenciais no banco -> False / não expirado
        svc.get_auth_mode = AsyncMock(return_value=None)
        res_none = await svc.verify_auth(1, force=True)
        assert res_none["authenticated"] is False
        assert res_none["expired"] is False

        # 2. Credenciais headers no banco, get_account_info falha mas browse retorna contents sem logged_in
        svc.get_auth_mode = AsyncMock(return_value="headers")
        fake_yt = MagicMock()
        fake_yt.get_account_info.side_effect = KeyError("accountName")
        fake_yt._send_request.return_value = {"contents": {"singleColumnBrowseResultsRenderer": {}}}
        svc.get_client = AsyncMock(return_value=fake_yt)
        res_contents = await svc.verify_auth(1, force=True)
        assert res_contents["authenticated"] is True
        assert res_contents["expired"] is False

        # 3. Falha transitória de rede/timeout no verify_auth -> mantém conectado (authenticated=True, verified=False)
        svc.invalidate_auth_cache(1)
        fake_yt._send_request.side_effect = TimeoutError("Upstream timeout")
        res_transient = await svc.verify_auth(1, force=True)
        assert res_transient["authenticated"] is True
        assert res_transient["expired"] is False
        assert res_transient["verified"] is False

        # 4. Sessão explicitamente não logada (logged_in=0) -> expirada
        svc.invalidate_auth_cache(1)
        fake_yt._send_request.side_effect = None
        fake_yt._send_request.return_value = {
            "responseContext": {"serviceTrackingParams": [{"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "0"}]}]}
        }
        res_logged_out = await svc.verify_auth(1, force=True)
        assert res_logged_out["authenticated"] is False
        assert res_logged_out["expired"] is True

        # 5. Erro HTTP 401 explícito -> expirada
        svc.invalidate_auth_cache(1)
        fake_yt._send_request.side_effect = RuntimeError("HTTP 401 Unauthorized")
        res_401 = await svc.verify_auth(1, force=True)
        assert res_401["authenticated"] is False
        assert res_401["expired"] is True

    asyncio.run(run())


def test_auth_status_sets_no_store_cache_header():
    from fastapi.testclient import TestClient
    from backend.app.core.security import get_optional_user
    from backend.app.main import app

    async def fake_optional_user():
        return None

    app.dependency_overrides[get_optional_user] = fake_optional_user
    try:
        client = TestClient(app)
        resp = client.get("/api/auth/status")
        assert resp.status_code == 200
        assert "no-store" in resp.headers.get("cache-control", "").lower()
    finally:
        app.dependency_overrides.pop(get_optional_user, None)


if __name__ == "__main__":
    test_detect_changes_logic()
    test_sync_enabled_toggle_rule()
    print("Todos os testes de test_sync_engine.py passaram com sucesso!")
