from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from backend.app.core.security import require_approved_user, verify_csrf_origin
from backend.app.database import get_db
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.track_mapping import TrackMapping
from backend.app.models.user import User
from backend.app.schemas.track import (
    ManualLinkRequest,
    ManualLinkResponse,
    ManualSearchResult,
)
from backend.app.services.spotify_service import spotify_service
from backend.app.services.sync_engine import sync_engine
from backend.app.services.ytmusic_service import ytmusic_service

router = APIRouter(prefix="/api/tracks", tags=["tracks"])


@router.get("/search", response_model=ManualSearchResult)
async def search_tracks(
    query: str = Query(..., min_length=2),
    target_platform: str = Query(..., pattern="^(ytmusic|spotify)$"),
    limit: int = Query(10, ge=1, le=25),
    current_user: User = Depends(require_approved_user),
):
    """Busca manual no catálogo do YouTube Music ou do Spotify para resolução de faixas."""
    try:
        if target_platform == "ytmusic":
            items = await ytmusic_service.search_songs(query, limit=limit)
        else:
            items = await spotify_service.search_tracks(current_user.id, query, limit=limit)
        return ManualSearchResult(items=items)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na busca: {str(e)}")


@router.post("/manual-link", response_model=ManualLinkResponse)
async def manual_link_track(
    req: ManualLinkRequest,
    request: Request,
    current_user: User = Depends(require_approved_user),
    db: AsyncSession = Depends(get_db),
):
    """Estabelece uma vinculação manual definitiva entre uma faixa do Spotify e uma do YTM."""
    verify_csrf_origin(request)
    stmt = select(LinkedPlaylist).where(
        LinkedPlaylist.id == req.linked_playlist_id,
        LinkedPlaylist.user_id == current_user.id,
    )
    lp = (await db.execute(stmt)).scalar_one_or_none()
    if not lp:
        raise HTTPException(status_code=404, detail="Playlist vinculada não encontrada.")

    stmt_m = select(TrackMapping).where(
        TrackMapping.user_id == current_user.id,
        (TrackMapping.spotify_track_id == req.spotify_track_id)
        | (TrackMapping.ytmusic_video_id == req.ytmusic_video_id),
    )
    mapping = (await db.execute(stmt_m)).scalars().first()

    title = req.spotify_title or req.ytmusic_title or "Faixa Vinculada Manualmente"
    artist = req.spotify_artist or req.ytmusic_artist or "Artista"

    if mapping:
        mapping.spotify_track_id = req.spotify_track_id
        mapping.ytmusic_video_id = req.ytmusic_video_id
        mapping.title = title
        mapping.artist = artist
        mapping.match_status = "MANUAL_OVERRIDE"
    else:
        mapping = TrackMapping(
            user_id=current_user.id,
            spotify_track_id=req.spotify_track_id,
            ytmusic_video_id=req.ytmusic_video_id,
            title=title,
            artist=artist,
            match_status="MANUAL_OVERRIDE",
        )
        db.add(mapping)

    await db.commit()

    try:
        if req.ytmusic_video_id and lp.ytmusic_id != "LM":
            await ytmusic_service.add_tracks_to_playlist(current_user.id, lp.ytmusic_id, [req.ytmusic_video_id])
        if req.spotify_track_id and lp.spotify_id != "LIKED_SONGS":
            await spotify_service.add_tracks_to_playlist(current_user.id, lp.spotify_id, [req.spotify_track_id])
    except Exception as e:
        print(f"Aviso ao adicionar faixa após vínculo manual: {e}")

    await sync_engine.log_action(
        db,
        current_user.id,
        "TRACK_ADDED",
        f"Música '{title}' vinculada manualmente com sucesso!",
        level="SUCCESS",
        playlist_id=lp.id,
        track_name=title,
    )

    return ManualLinkResponse(
        success=True,
        message=f"Faixa '{title}' vinculada com sucesso!",
    )


@router.get("/unmatched")
async def list_unmatched_tracks(
    current_user: User = Depends(require_approved_user),
    db: AsyncSession = Depends(get_db),
):
    """Lista todas as faixas do usuário atual que falharam na correspondência exata."""
    stmt = (
        select(TrackMapping)
        .where(
            TrackMapping.user_id == current_user.id,
            TrackMapping.match_status == "UNMATCHED",
            TrackMapping.is_ignored == False,
        )
        .order_by(TrackMapping.created_at.desc())
    )
    res = await db.execute(stmt)
    return res.scalars().all()
