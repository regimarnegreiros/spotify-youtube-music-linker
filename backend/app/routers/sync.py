import asyncio
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.database import get_db
from backend.app.models.log import SyncLog
from backend.app.services.sync_engine import sync_engine, event_subscribers

router = APIRouter(prefix="/api/sync", tags=["sync"])

@router.post("/all")
async def sync_all_active_playlists():
    """Dispara a sincronização de todas as playlists com sync_enabled == True."""
    try:
        results = await sync_engine.sync_all_active()
        return {"status": "success", "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na sincronização: {str(e)}")

@router.post("/playlist/{playlist_id}")
async def sync_individual_playlist(playlist_id: int):
    """Sincroniza uma playlist individual (mesmo se estiver pausada para o sync geral)."""
    try:
        result = await sync_engine.sync_playlist_pair(playlist_id, force=True)
        return {"status": "success", "result": result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na sincronização: {str(e)}")

@router.get("/events")
async def sync_event_stream():
    """Endpoint SSE (Server-Sent Events) para transmissão de logs e progresso em tempo real."""
    queue = asyncio.Queue()
    event_subscribers.append(queue)

    async def event_generator():
        try:
            # Enviar ping inicial de conexão estabelecida
            yield f"event: connected\ndata: {json.dumps({'status': 'connected'})}\n\n"
            while True:
                item = await queue.get()
                event_name = item.get("event", "message")
                data_str = json.dumps(item.get("data", {}))
                yield f"event: {event_name}\ndata: {data_str}\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            if queue in event_subscribers:
                event_subscribers.remove(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.get("/logs")
async def get_sync_logs(
    playlist_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db)
):
    """Retorna os logs recentes de auditoria de sincronização."""
    stmt = select(SyncLog)
    if playlist_id:
        stmt = stmt.where(SyncLog.linked_playlist_id == playlist_id)
    stmt = stmt.order_by(SyncLog.created_at.desc()).limit(limit)

    result = await db.execute(stmt)
    logs = result.scalars().all()
    return logs
