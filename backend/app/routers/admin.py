from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.core.security import (
    require_admin,
    revoke_all_user_sessions,
    verify_csrf_origin,
)
from backend.app.database import get_db
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.user import AppSettings, User
from backend.app.schemas.auth import (
    AdminOverviewResponse,
    AdminSettingsUpdateRequest,
    AdminUserItem,
    AdminUserStatusUpdateRequest,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview", response_model=AdminOverviewResponse)
async def get_admin_overview(
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Retorna configurações de acesso global e lista de usuários para o painel /admin."""
    settings_row = (await db.execute(select(AppSettings).where(AppSettings.id == 1))).scalar_one_or_none()
    require_approval = bool(settings_row.require_approval) if settings_row else False

    users_res = await db.execute(select(User).order_by(User.created_at.asc()))
    users = users_res.scalars().all()

    counts_res = await db.execute(
        select(LinkedPlaylist.user_id, func.count(LinkedPlaylist.id)).group_by(LinkedPlaylist.user_id)
    )
    counts_map = {uid: int(cnt) for uid, cnt in counts_res.all()}

    items = [
        AdminUserItem(
            id=u.id,
            spotify_user_id=u.spotify_user_id,
            email=u.email,
            display_name=u.display_name,
            avatar_url=u.avatar_url,
            role=u.role,
            status=u.status,
            auto_sync_enabled=u.auto_sync_enabled,
            playlist_count=counts_map.get(u.id, 0),
            last_login_at=u.last_login_at,
            created_at=u.created_at,
        )
        for u in users
    ]

    return AdminOverviewResponse(require_approval=require_approval, users=items)


@router.patch("/settings")
async def update_admin_settings(
    req: AdminSettingsUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Alterna entre modo aberto (require_approval=False) e privado (require_approval=True)."""
    verify_csrf_origin(request)
    settings_row = (await db.execute(select(AppSettings).where(AppSettings.id == 1))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not settings_row:
        settings_row = AppSettings(id=1, require_approval=req.require_approval, updated_at=now)
        db.add(settings_row)
    else:
        settings_row.require_approval = req.require_approval
        settings_row.updated_at = now
    await db.commit()
    return {"status": "success", "require_approval": settings_row.require_approval}


@router.patch("/users/{target_user_id}")
async def update_user_status(
    target_user_id: int,
    req: AdminUserStatusUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Aprova ou revoga o acesso de um usuário. Revogação invalida sessões na hora."""
    verify_csrf_origin(request)

    if target_user_id == admin_user.id and req.status == "revoked":
        raise HTTPException(status_code=400, detail="Você não pode revogar seu próprio acesso de administrador.")

    target = (await db.execute(select(User).where(User.id == target_user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")

    target.status = req.status
    target.updated_at = datetime.now(timezone.utc)
    await db.commit()

    if req.status == "revoked":
        await revoke_all_user_sessions(db, target.id)

    return {"status": "success", "user_id": target.id, "user_status": target.status}
