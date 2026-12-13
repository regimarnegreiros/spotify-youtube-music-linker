import json
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.database import get_db
from backend.app.config import settings
from backend.app.models.credentials import PlatformCredential
from backend.app.schemas.auth import (
    SpotifyAuthUrlResponse,
    YTMAuthDeviceStartResponse,
    YTMAuthDeviceCheckRequest,
    YTMHeadersAuthRequest,
    PlatformStatusResponse
)
from backend.app.services.spotify_service import spotify_service
from backend.app.services.ytmusic_service import ytmusic_service

router = APIRouter(prefix="/api/auth", tags=["auth"])

@router.get("/status", response_model=PlatformStatusResponse)
async def get_status(db: AsyncSession = Depends(get_db)):
    """Verifica se Spotify e YouTube Music estão conectados."""
    # Status Spotify
    sp_token = await spotify_service.get_valid_token()
    sp_connected = sp_token is not None
    sp_user = None
    if sp_connected:
        try:
            profile = await spotify_service.get_current_user()
            sp_user = profile.get("display_name") or profile.get("id")
        except Exception:
            sp_connected = False

    # Status YouTube Music
    ytm_status = await ytmusic_service.verify_auth()
    ytm_connected = bool(ytm_status.get("authenticated"))
    ytm_user = ytm_status.get("user") if ytm_connected else None

    return PlatformStatusResponse(
        spotify_connected=sp_connected,
        spotify_user=sp_user,
        ytmusic_connected=ytm_connected,
        ytmusic_user=ytm_user,
        auto_sync_interval=15
    )

@router.get("/spotify/login", response_model=SpotifyAuthUrlResponse)
async def spotify_login():
    """Gera a URL de login do Spotify."""
    url = spotify_service.get_authorize_url()
    return SpotifyAuthUrlResponse(auth_url=url)

@router.get("/spotify/callback")
async def spotify_callback(code: str = Query(None), error: str = Query(None)):
    """Recebe o retorno OAuth do Spotify."""
    if error:
        raise HTTPException(status_code=400, detail=f"Erro de autenticação do Spotify: {error}")
    if not code:
        raise HTTPException(status_code=400, detail="Código de autorização não fornecido.")

    try:
        await spotify_service.exchange_code(code)
        # Redirecionar para o frontend raiz
        return RedirectResponse(url="/?auth=spotify_success")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Falha ao trocar código: {str(e)}")

@router.post("/ytmusic/device-flow/start", response_model=YTMAuthDeviceStartResponse)
async def ytm_start_device():
    """Inicia o fluxo Google Device Code para o YouTube Music."""
    try:
        data = await ytmusic_service.start_device_flow()
        return YTMAuthDeviceStartResponse(
            device_code=data["device_code"],
            user_code=data["user_code"],
            verification_url=data.get("verification_url", "https://www.google.com/device"),
            expires_in=data.get("expires_in", 1800),
            interval=data.get("interval", 5)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao iniciar Device Flow: {str(e)}")

@router.post("/ytmusic/device-flow/poll")
async def ytm_poll_device(req: YTMAuthDeviceCheckRequest):
    """Consulta se o usuário já digitou o código no Google."""
    try:
        data = await ytmusic_service.poll_device_flow(req.device_code)
        if "access_token" in data:
            return {"status": "success", "message": "YouTube Music conectado com sucesso!"}
        elif data.get("error") == "authorization_pending":
            return {"status": "pending", "message": "Aguardando autorização no navegador..."}
        else:
            return {"status": "error", "error": data.get("error_description", data.get("error"))}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/ytmusic/headers")
async def ytm_save_headers(req: YTMHeadersAuthRequest):
    """Salva os cabeçalhos de requisição do YouTube Music colados pelo usuário."""
    try:
        await ytmusic_service.save_headers(req.headers_raw)
        return {"status": "success", "message": "Cabeçalhos do YouTube Music salvos com sucesso!"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Cabeçalhos inválidos: {str(e)}")
