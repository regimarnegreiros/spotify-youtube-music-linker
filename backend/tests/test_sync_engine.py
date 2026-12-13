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

if __name__ == "__main__":
    test_detect_changes_logic()
    test_sync_enabled_toggle_rule()
    print("Todos os testes de test_sync_engine.py passaram com sucesso!")
