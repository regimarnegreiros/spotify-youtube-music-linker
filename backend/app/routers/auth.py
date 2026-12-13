from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.config import settings
from backend.app.core.security import (
    OAUTH_CTX_COOKIE_NAME,
    OAUTH_CTX_TTL_SECONDS,
    SESSION_COOKIE_NAME,
    clear_session_cookie,
    create_user_session,
    generate_oauth_state,
    generate_pkce_pair,
    get_optional_user,
    require_approved_user,
    resolve_user_role_and_status,
    revoke_session_by_token,
    set_session_cookie,
    sign_oauth_context,
    verify_csrf_origin,
    verify_oauth_context,
)
from backend.app.database import get_db
from backend.app.models.user import AppSettings, User
from backend.app.schemas.auth import (
    PlatformStatusResponse,
    SpotifyAuthUrlResponse,
    UserPreferencesRequest,
    UserSummary,
    YTMAuthDeviceCheckRequest,
    YTMAuthDeviceStartResponse,
    YTMHeadersAuthRequest,
)
from backend.app.services.spotify_service import spotify_service
from backend.app.services.ytmusic_service import ytmusic_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def _build_status_response(user: Optional[User]) -> PlatformStatusResponse:
    if not user:
        return PlatformStatusResponse(authenticated=False)

    user_summary = UserSummary.model_validate(user)
    if user.status != "approved":
        return PlatformStatusResponse(
            authenticated=True,
            user=user_summary,
            spotify_connected=False,
            ytmusic_connected=False,
        )

    sp_token = await spotify_service.get_valid_token(user.id)
    sp_connected = sp_token is not None
    sp_user = user.display_name if sp_connected else None
    if sp_connected:
        try:
            profile = await spotify_service.get_current_user(user.id)
            sp_user = profile.get("display_name") or profile.get("id") or user.display_name
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                sp_connected = False
                sp_user = None
            else:
                print(f"Aviso HTTP transitório ao consultar perfil Spotify (user={user.id}): {e}")
        except Exception as e:
            print(f"Aviso transitório ao consultar perfil Spotify (user={user.id}): {e}")

    ytm_status = await ytmusic_service.verify_auth(user.id)
    ytm_connected = bool(ytm_status.get("authenticated"))
    ytm_user = ytm_status.get("user") if ytm_connected else None

    return PlatformStatusResponse(
        authenticated=True,
        user=user_summary,
        spotify_connected=sp_connected,
        spotify_user=sp_user,
        ytmusic_connected=ytm_connected,
        ytmusic_user=ytm_user,
        auto_sync_interval=1440,
    )


@router.get("/status", response_model=PlatformStatusResponse)
async def get_status(response: Response, user: Optional[User] = Depends(get_optional_user)):
    """Retorna o estado de autenticação do usuário e das conexões Spotify / YouTube Music."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return await _build_status_response(user)


@router.get("/me", response_model=PlatformStatusResponse)
async def get_me(response: Response, user: Optional[User] = Depends(get_optional_user)):
    """Alias para /api/auth/status com os dados do usuário logado."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return await _build_status_response(user)


@router.get("/spotify/login", response_model=SpotifyAuthUrlResponse)
async def spotify_login(response: Response):
    """Gera a URL de login OAuth 2.0 + PKCE do Spotify com state anti-CSRF."""
    state = generate_oauth_state()
    code_verifier, code_challenge = generate_pkce_pair()
    signed_ctx = sign_oauth_context(state, code_verifier)

    response.set_cookie(
        key=OAUTH_CTX_COOKIE_NAME,
        value=signed_ctx,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=OAUTH_CTX_TTL_SECONDS,
        path="/",
    )
    url = spotify_service.get_authorize_url(state=state, code_challenge=code_challenge)
    return SpotifyAuthUrlResponse(auth_url=url)


@router.get("/spotify/callback")
async def spotify_callback(
    request: Request,
    code: str = Query(None),
    state: str = Query(None),
    error: str = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Recebe o retorno OAuth do Spotify, valida PKCE/state, cria usuário/sessão e seta cookie HttpOnly."""
    if error:
        return RedirectResponse(url=f"/?auth_error={error}")
    if not code:
        raise HTTPException(status_code=400, detail="Código de autorização não fornecido.")

    oauth_cookie = request.cookies.get(OAUTH_CTX_COOKIE_NAME)
    code_verifier = verify_oauth_context(oauth_cookie, state)

    try:
        token_data = await spotify_service.exchange_code(code, code_verifier)
        profile = await spotify_service.get_profile_with_token(token_data["access_token"])
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Falha ao autenticar no Spotify: {str(e)}")

    sp_user_id = profile["id"]
    email = profile.get("email")
    display_name = profile.get("display_name") or sp_user_id
    images = profile.get("images") or []
    avatar_url = images[0].get("url") if images else None

    # Ler configuração global (modo aberto vs privado)
    settings_row = (await db.execute(select(AppSettings).where(AppSettings.id == 1))).scalar_one_or_none()
    require_approval = bool(settings_row.require_approval) if settings_row else False

    existing_user = (
        await db.execute(select(User).where(User.spotify_user_id == sp_user_id))
    ).scalar_one_or_none()

    role, status = resolve_user_role_and_status(
        spotify_user_id=sp_user_id,
        email=email,
        existing_role=existing_user.role if existing_user else None,
        existing_status=existing_user.status if existing_user else None,
        require_approval=require_approval,
    )

    now = datetime.now(timezone.utc)
    if existing_user:
        user = existing_user
        user.email = email or user.email
        user.display_name = display_name
        user.avatar_url = avatar_url
        user.role = role
        user.status = status
        user.last_login_at = now
        user.updated_at = now
        await db.commit()
        await db.refresh(user)
    else:
        user = User(
            spotify_user_id=sp_user_id,
            email=email,
            display_name=display_name,
            avatar_url=avatar_url,
            role=role,
            status=status,
            auto_sync_enabled=False,
            last_login_at=now,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    await spotify_service.save_user_tokens(db, user.id, token_data)
    raw_session_token = await create_user_session(db, user.id, request.headers.get("user-agent"))

    redirect = RedirectResponse(url="/?auth=spotify_success")
    redirect.delete_cookie(
        key=OAUTH_CTX_COOKIE_NAME,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    set_session_cookie(redirect, raw_session_token)
    return redirect


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Encerra e revoga a sessão atual do usuário."""
    verify_csrf_origin(request)
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    await revoke_session_by_token(db, raw_token)
    clear_session_cookie(response)
    return {"status": "success"}


@router.patch("/preferences", response_model=UserSummary)
async def update_preferences(
    req: UserPreferencesRequest,
    request: Request,
    current_user: User = Depends(require_approved_user),
    db: AsyncSession = Depends(get_db),
):
    """Atualiza preferência individual de sincronização automática diária do usuário."""
    verify_csrf_origin(request)
    current_user.auto_sync_enabled = req.auto_sync_enabled
    current_user.updated_at = datetime.now(timezone.utc)
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return UserSummary.model_validate(current_user)


@router.post("/ytmusic/device-flow/start", response_model=YTMAuthDeviceStartResponse)
async def ytm_start_device(
    request: Request,
    current_user: User = Depends(require_approved_user),
):
    """Inicia o fluxo Google Device Code para o YouTube Music."""
    verify_csrf_origin(request)
    try:
        data = await ytmusic_service.start_device_flow()
        return YTMAuthDeviceStartResponse(
            device_code=data["device_code"],
            user_code=data["user_code"],
            verification_url=data.get("verification_url", "https://www.google.com/device"),
            expires_in=data.get("expires_in", 1800),
            interval=data.get("interval", 5),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao iniciar Device Flow: {str(e)}")


@router.post("/ytmusic/device-flow/poll")
async def ytm_poll_device(
    req: YTMAuthDeviceCheckRequest,
    request: Request,
    current_user: User = Depends(require_approved_user),
):
    """Consulta se o usuário já autorizou o código no Google."""
    verify_csrf_origin(request)
    try:
        data = await ytmusic_service.poll_device_flow(current_user.id, req.device_code)
        if "access_token" in data:
            return {"status": "success", "message": "YouTube Music conectado com sucesso!"}
        if data.get("error") == "authorization_pending":
            return {"status": "pending", "message": "Aguardando autorização no navegador..."}
        return {"status": "error", "error": data.get("error_description", data.get("error"))}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ytmusic/headers")
async def ytm_save_headers(
    req: YTMHeadersAuthRequest,
    request: Request,
    current_user: User = Depends(require_approved_user),
):
    """Salva os cabeçalhos de requisição do YouTube Music criptografados para o usuário atual."""
    verify_csrf_origin(request)
    try:
        await ytmusic_service.save_headers(current_user.id, req.headers_raw)
        return {"status": "success", "message": "Cabeçalhos do YouTube Music salvos com sucesso!"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Cabeçalhos inválidos: {str(e)}")
