from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.database import get_db
from backend.app.models.track_mapping import TrackMapping
from backend.app.models.playlist import LinkedPlaylist
from backend.app.schemas.playlist import TrackItem
from backend.app.schemas.track import (
    ManualSearchResult,
    ManualLinkRequest,
    ManualLinkResponse
)
from backend.app.services.spotify_service import spotify_service
from backend.app.services.ytmusic_service import ytmusic_service
from backend.app.services.sync_engine import sync_engine

router = APIRouter(prefix="/api/tracks", tags=["tracks"])

@router.get("/search", response_model=ManualSearchResult)
async def search_tracks(
    query: str = Query(..., min_length=2),
    target_platform: str = Query(..., pattern="^(ytmusic|spotify)$"),
    limit: int = Query(10, ge=1, le=25)
):
    """Busca manual no catálogo do YouTube Music ou do Spotify para resolução de faixas."""
    try:
        if target_platform == "ytmusic":
            items = await ytmusic_service.search_songs(query, limit=limit)
        else:
            items = await spotify_service.search_tracks(query, limit=limit)
        return ManualSearchResult(items=items)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na busca: {str(e)}")

@router.post("/manual-link", response_model=ManualLinkResponse)
async def manual_link_track(
    req: ManualLinkRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Estabelece uma vinculação manual definitiva entre uma faixa do Spotify e uma do YouTube Music.
    Salva no banco como MANUAL_OVERRIDE e insere a música na playlist correspondente.
    """
    # 1. Obter a playlist vinculada
    stmt = select(LinkedPlaylist).where(LinkedPlaylist.id == req.linked_playlist_id)
    res = await db.execute(stmt)
    lp = res.scalar_one_or_none()
    if not lp:
        raise HTTPException(status_code=404, detail="Playlist vinculada não encontrada.")

    # 2. Atualizar ou criar o mapeamento no banco
    stmt_m = select(TrackMapping).where(
        (TrackMapping.spotify_track_id == req.spotify_track_id) |
        (TrackMapping.ytmusic_video_id == req.ytmusic_video_id)
    )
    res_m = await db.execute(stmt_m)
    mapping = res_m.scalar_one_or_none()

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
            spotify_track_id=req.spotify_track_id,
            ytmusic_video_id=req.ytmusic_video_id,
            title=title,
            artist=artist,
            match_status="MANUAL_OVERRIDE"
        )
        db.add(mapping)

    await db.commit()

    # 3. Inserir a faixa na playlist da plataforma de destino
    try:
        # Se veio do Spotify -> Adicionar ao YouTube Music
        if req.ytmusic_video_id:
            await ytmusic_service.add_tracks_to_playlist(lp.ytmusic_id, [req.ytmusic_video_id])
        # Se veio do YouTube -> Adicionar ao Spotify
        if req.spotify_track_id:
            await spotify_service.add_tracks_to_playlist(lp.spotify_id, [req.spotify_track_id])
    except Exception as e:
        print(f"Aviso ao adicionar faixa após vínculo manual: {e}")

    await sync_engine.log_action(
        db, "TRACK_ADDED",
        f"Música '{title}' vinculada manualmente com sucesso!",
        level="SUCCESS", playlist_id=lp.id, track_name=title
    )

    return ManualLinkResponse(
        success=True,
        message=f"Faixa '{title}' vinculada com sucesso!"
    )

@router.get("/unmatched")
async def list_unmatched_tracks(db: AsyncSession = Depends(get_db)):
    """Lista todas as faixas que falharam na correspondência exata."""
    stmt = select(TrackMapping).where(
        TrackMapping.match_status == "UNMATCHED",
        TrackMapping.is_ignored == False
    ).order_by(TrackMapping.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()
