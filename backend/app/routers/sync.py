from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.core.security import require_approved_user, verify_csrf_origin
from backend.app.database import get_db
from backend.app.models.log import SyncLog
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.user import User
from backend.app.services.sync_engine import sync_engine

router = APIRouter(prefix="/api/sync", tags=["sync"])


class SyncStepRequest(BaseModel):
    batch_size: int = Field(20, ge=1, le=50)
    skip_sp_ids: List[str] = Field(default_factory=list)
    skip_ytm_ids: List[str] = Field(default_factory=list)
    processed: int = Field(0, ge=0)
    total: Optional[int] = Field(None, ge=0)
    force: bool = True


@router.post("/all")
async def sync_all_active_playlists(
    request: Request,
    current_user: User = Depends(require_approved_user),
):
    """Dispara a sincronização de todas as playlists ativas do usuário atual."""
    verify_csrf_origin(request)
    try:
        results = await sync_engine.sync_all_active(current_user.id)
        return {"status": "success", "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na sincronização: {str(e)}")


@router.post("/playlist/{playlist_id}")
async def sync_individual_playlist(
    playlist_id: int,
    request: Request,
    current_user: User = Depends(require_approved_user),
):
    """Sincroniza uma playlist individual pertencente ao usuário atual."""
    verify_csrf_origin(request)
    try:
        result = await sync_engine.sync_playlist_pair(current_user.id, playlist_id, force=True)
        return {"status": "success", "result": result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na sincronização: {str(e)}")


@router.post("/playlist/{playlist_id}/step")
async def sync_playlist_step(
    playlist_id: int,
    req: SyncStepRequest,
    request: Request,
    current_user: User = Depends(require_approved_user),
):
    """Executa um lote paginado (stateless) da sincronização da playlist para o usuário atual."""
    verify_csrf_origin(request)
    try:
        return await sync_engine.sync_playlist_step(
            user_id=current_user.id,
            playlist_id=playlist_id,
            batch_size=req.batch_size,
            skip_sp_ids=req.skip_sp_ids,
            skip_ytm_ids=req.skip_ytm_ids,
            processed=req.processed,
            total=req.total,
            force=req.force,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na sincronização em lote: {str(e)}")


@router.get("/logs")
async def get_sync_logs(
    playlist_id: Optional[int] = Query(None),
    since_id: Optional[int] = Query(None, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_approved_user),
    db: AsyncSession = Depends(get_db),
):
    """Retorna os logs recentes de auditoria do usuário atual (com suporte a polling via since_id)."""
    stmt = select(SyncLog).where(SyncLog.user_id == current_user.id)
    if playlist_id is not None:
        owned = (
            await db.execute(
                select(LinkedPlaylist.id).where(
                    LinkedPlaylist.id == playlist_id,
                    LinkedPlaylist.user_id == current_user.id,
                )
            )
        ).scalar_one_or_none()
        if owned is None:
            return []
        stmt = stmt.where(SyncLog.linked_playlist_id == playlist_id)
    if since_id is not None:
        stmt = stmt.where(SyncLog.id > since_id)

    stmt = stmt.order_by(SyncLog.id.desc()).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()
