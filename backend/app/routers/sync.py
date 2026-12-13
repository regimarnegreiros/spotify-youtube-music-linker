import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.core.security import require_approved_user, verify_csrf_origin
from backend.app.database import get_db
from backend.app.models.log import SyncLog
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.user import User
from backend.app.services.sync_engine import event_subscribers, sync_engine

router = APIRouter(prefix="/api/sync", tags=["sync"])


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


@router.get("/events")
async def sync_event_stream(current_user: User = Depends(require_approved_user)):
    """Endpoint SSE para transmissão de logs em tempo real do usuário atual."""
    queue: asyncio.Queue = asyncio.Queue()
    entry = (current_user.id, queue)
    event_subscribers.append(entry)

    async def event_generator():
        try:
            yield f"event: connected\ndata: {json.dumps({'status': 'connected'})}\n\n"
            while True:
                item = await queue.get()
                event_name = item.get("event", "message")
                data_str = json.dumps(item.get("data", {}))
                yield f"event: {event_name}\ndata: {data_str}\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            if entry in event_subscribers:
                event_subscribers.remove(entry)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/logs")
async def get_sync_logs(
    playlist_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_approved_user),
    db: AsyncSession = Depends(get_db),
):
    """Retorna os logs recentes de auditoria de sincronização do usuário atual."""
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
    stmt = stmt.order_by(SyncLog.created_at.desc()).limit(limit)

    result = await db.execute(stmt)
    return result.scalars().all()
