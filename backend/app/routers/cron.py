import hmac
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.user import User, UserSession
from backend.app.services.sync_engine import sync_engine

router = APIRouter(prefix="/api/cron", tags=["cron"])


def verify_cron_secret(request: Request):
    """Valida Authorization: Bearer <CRON_SECRET> em tempo constante."""
    expected = (settings.CRON_SECRET or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="CRON_SECRET não configurado no servidor.")

    auth_header = (request.headers.get("authorization") or "").strip()
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Cabeçalho Authorization Bearer ausente.")

    provided = auth_header[len("Bearer "):].strip()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="CRON_SECRET inválido.")


async def _run_daily_sync(db: AsyncSession, time_budget_sec: float = 220.0) -> Dict[str, Any]:
    """Executa keep-alive no Supabase, limpa sessões expiradas e sincroniza contas opt-in."""
    started_at = time.monotonic()

    # 1. Keep-alive garantido no Supabase Postgres
    await db.execute(text("SELECT 1"))

    # 2. Higiene de sessões expiradas
    now = datetime.now(timezone.utc)
    del_res = await db.execute(delete(UserSession).where(UserSession.expires_at < now))
    expired_cleaned = int(del_res.rowcount or 0)
    await db.commit()

    # 3. Sincronização automática apenas para usuários aprovados com opt-in ativo
    users_stmt = select(User).where(
        User.status == "approved",
        User.auto_sync_enabled == True,
    )
    opt_in_users = (await db.execute(users_stmt)).scalars().all()

    users_processed = 0
    playlists_synced = 0
    errors: List[Dict[str, Any]] = []
    budget_reached = False

    for user in opt_in_users:
        if (time.monotonic() - started_at) >= time_budget_sec:
            budget_reached = True
            break

        try:
            await sync_engine.ensure_liked_mirrors(db, user.id)
        except Exception as e:
            errors.append({"user_id": user.id, "stage": "ensure_liked_mirrors", "error": str(e)})

        pls_stmt = select(LinkedPlaylist).where(
            LinkedPlaylist.user_id == user.id,
            LinkedPlaylist.sync_enabled == True,
            LinkedPlaylist.is_unlinked == False,
        )
        playlists = (await db.execute(pls_stmt)).scalars().all()

        users_processed += 1
        for lp in playlists:
            if (time.monotonic() - started_at) >= time_budget_sec:
                budget_reached = True
                break
            try:
                await sync_engine.sync_playlist_pair(user.id, lp.id, force=False)
                playlists_synced += 1
            except Exception as e:
                errors.append({"user_id": user.id, "playlist_id": lp.id, "error": str(e)})

        if budget_reached:
            break

    return {
        "status": "ok",
        "keep_alive": True,
        "expired_sessions_cleaned": expired_cleaned,
        "users_processed": users_processed,
        "playlists_synced": playlists_synced,
        "errors": errors,
        "budget_reached": budget_reached,
        "elapsed_sec": round(time.monotonic() - started_at, 2),
    }


@router.post("/daily-sync")
async def trigger_daily_sync_post(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Endpoint diário acionado pelo Vercel Schedules (POST)."""
    verify_cron_secret(request)
    return await _run_daily_sync(db)


@router.get("/daily-sync")
async def trigger_daily_sync_get(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Compatibilidade GET para acionamento autenticado do cron diário."""
    verify_cron_secret(request)
    return await _run_daily_sync(db)
