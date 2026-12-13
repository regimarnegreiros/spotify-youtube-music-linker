from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy import delete
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.database import get_db
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.track_mapping import PlaylistSnapshot
from backend.app.schemas.playlist import (
    LinkedPlaylistResponse,
    LinkedPlaylistToggleRequest,
    SideBySideComparisonResponse
)
from backend.app.services.sync_engine import sync_engine
from backend.app.services.spotify_service import spotify_service
from backend.app.services.ytmusic_service import ytmusic_service

router = APIRouter(prefix="/api/playlists", tags=["playlists"])

@router.get("", response_model=List[LinkedPlaylistResponse])
async def list_linked_playlists(db: AsyncSession = Depends(get_db)):
    """Lista todos os pares de playlists cadastrados e remove automaticamente as que foram excluídas no Spotify ou YouTube Music."""
    # 1. Garantir que os espelhos de curtidas estejam criados e válidos
    try:
        await sync_engine.ensure_liked_mirrors(db)
    except Exception as e:
        print(f"Aviso ao verificar espelhos de curtidas: {e}")

    # 2. Obter playlists vinculadas no banco
    stmt = select(LinkedPlaylist).order_by(LinkedPlaylist.is_liked_mirror.desc(), LinkedPlaylist.name)
    result = await db.execute(stmt)
    playlists = result.scalars().all()

    # 3. Verificar existência de playlists de usuário em lote
    try:
        sp_user_playlists = await spotify_service.get_user_playlists()
        sp_ids = {p["id"] for p in sp_user_playlists}
    except Exception:
        sp_ids = None

    try:
        ytm_user_playlists = await ytmusic_service.get_user_playlists()
        ytm_ids = {p["id"] for p in ytm_user_playlists}
    except Exception:
        ytm_ids = None

    valid_playlists = []
    to_delete_ids = []
    updated_in_db = False

    for lp in playlists:
        if lp.is_liked_mirror:
            valid_playlists.append(lp)
            continue

        sp_exists: Optional[bool] = None
        ytm_exists: Optional[bool] = None

        # Checagem Spotify (tri-estado: True=existe, False=excluída, None=indeterminado)
        if sp_ids is not None:
            if lp.spotify_id in sp_ids:
                sp_exists = True
            else:
                sp_exists = await spotify_service.playlist_exists(lp.spotify_id)

        # Checagem YouTube Music (tri-estado: True=existe, False=excluída, None=indeterminado)
        if ytm_ids is not None:
            if lp.ytmusic_id in ytm_ids:
                ytm_exists = True
            else:
                ytm_exists = await ytmusic_service.playlist_exists(lp.ytmusic_id)

        # 1. Removida em AMBAS as plataformas (confirmado) -> TIRA DO SITE!
        if sp_exists is False and ytm_exists is False:
            to_delete_ids.append(lp.id)
            print(f"Playlist '{lp.name}' (ID {lp.id}) foi excluída em AMBAS as plataformas. Tirando do site...")
            await sync_engine.log_action(
                db, "PLAYLIST_REMOVED",
                f"Playlist '{lp.name}' foi removida do site pois foi excluída no Spotify e no YouTube Music.",
                level="INFO"
            )
        # 2. Excluída em APENAS UMA das plataformas (confirmado) -> SIMPLESMENTE DESVINCULA!
        elif sp_exists is False or ytm_exists is False:
            missing = "Spotify" if sp_exists is False else "YouTube Music"
            surviving = "YouTube Music" if sp_exists is False else "Spotify"
            if not lp.is_unlinked:
                lp.is_unlinked = True
                lp.sync_enabled = False
                lp.unlinked_reason = f"Excluída no {missing}"
                updated_in_db = True
                print(f"Playlist '{lp.name}' (ID {lp.id}) excluída no {missing}. Desvinculando (mantida intacta no {surviving})...")
                await sync_engine.log_action(
                    db, "PLAYLIST_UNLINKED",
                    f"Playlist '{lp.name}' foi desvinculada pois foi excluída no {missing}. A playlist no {surviving} foi preservada intacta.",
                    level="WARN", playlist_id=lp.id
                )
            valid_playlists.append(lp)
        elif sp_exists is True and ytm_exists is True:
            # Ambas existem! Se estava marcada como desvinculada, restaura vínculo
            if lp.is_unlinked:
                lp.is_unlinked = False
                lp.unlinked_reason = None
                lp.sync_enabled = True
                updated_in_db = True
            valid_playlists.append(lp)
        else:
            # Pelo menos uma plataforma está indisponível/desconectada (None): manter intacta
            valid_playlists.append(lp)

    if to_delete_ids:
        await db.execute(delete(PlaylistSnapshot).where(PlaylistSnapshot.linked_playlist_id.in_(to_delete_ids)))
        await db.execute(delete(LinkedPlaylist).where(LinkedPlaylist.id.in_(to_delete_ids)))
        await db.commit()
    elif updated_in_db:
        await db.commit()

    return valid_playlists

@router.delete("/{playlist_id}")
async def unlink_playlist(playlist_id: int, db: AsyncSession = Depends(get_db)):
    """Desvincula manualmente um par de playlists."""
    stmt = select(LinkedPlaylist).where(LinkedPlaylist.id == playlist_id)
    result = await db.execute(stmt)
    lp = result.scalar_one_or_none()

    if not lp:
        raise HTTPException(status_code=404, detail="Playlist vinculada não encontrada.")

    if lp.is_liked_mirror:
        raise HTTPException(status_code=400, detail="Espelhos de curtidas não podem ser excluídos manualmente.")

    await db.execute(delete(PlaylistSnapshot).where(PlaylistSnapshot.linked_playlist_id == lp.id))
    await db.delete(lp)
    await db.commit()

    await sync_engine.log_action(
        db, "PLAYLIST_UNLINKED",
        f"Playlist '{lp.name}' foi desvinculada manualmente.",
        level="INFO"
    )

    return {"status": "success", "message": f"Playlist '{lp.name}' desvinculada com sucesso."}

@router.patch("/{playlist_id}/toggle", response_model=LinkedPlaylistResponse)
async def toggle_playlist_sync(
    playlist_id: int,
    req: LinkedPlaylistToggleRequest,
    db: AsyncSession = Depends(get_db)
):
    """Ativa ou desativa a sincronização individual da playlist."""
    stmt = select(LinkedPlaylist).where(LinkedPlaylist.id == playlist_id)
    result = await db.execute(stmt)
    lp = result.scalar_one_or_none()

    if not lp:
        raise HTTPException(status_code=404, detail="Playlist vinculada não encontrada.")

    lp.sync_enabled = req.sync_enabled
    await db.commit()
    await db.refresh(lp)
    return lp

@router.get("/{playlist_id}/compare", response_model=SideBySideComparisonResponse)
async def compare_playlist(playlist_id: int):
    """Retorna os dados comparativos lado a lado de uma playlist."""
    try:
        return await sync_engine.build_side_by_side_view(playlist_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao comparar playlist: {str(e)}")

@router.post("/discover")
async def discover_and_match_playlists(db: AsyncSession = Depends(get_db)):
    """
    Descobre playlists no Spotify e YouTube Music.
    Se encontrar nomes idênticos, sugere a vinculação ou cria espelho.
    """
    try:
        sp_playlists = await spotify_service.get_user_playlists()
    except Exception:
        sp_playlists = []

    try:
        ytm_playlists = await ytmusic_service.get_user_playlists()
    except Exception:
        ytm_playlists = []

    # Carregar playlists já vinculadas
    stmt = select(LinkedPlaylist)
    res = await db.execute(stmt)
    existing = res.scalars().all()
    linked_sp_ids = {lp.spotify_id for lp in existing}
    linked_ytm_ids = {lp.ytmusic_id for lp in existing}

    matches_found = []
    unlinked_sp = []
    unlinked_ytm = []

    ytm_by_name = {p["name"].strip().lower(): p for p in ytm_playlists if p["id"] not in linked_ytm_ids}

    for sp in sp_playlists:
        if sp["id"] in linked_sp_ids:
            continue
        norm_name = sp["name"].strip().lower()
        if norm_name in ytm_by_name:
            matches_found.append({
                "name": sp["name"],
                "spotify_playlist": sp,
                "ytmusic_playlist": ytm_by_name[norm_name]
            })
        else:
            unlinked_sp.append(sp)

    for ytm in ytm_playlists:
        if ytm["id"] not in linked_ytm_ids and not any(m["ytmusic_playlist"]["id"] == ytm["id"] for m in matches_found):
            unlinked_ytm.append(ytm)

    return {
        "matches_found": matches_found,
        "unlinked_spotify": unlinked_sp,
        "unlinked_ytmusic": unlinked_ytm
    }

@router.post("/link-pair", response_model=LinkedPlaylistResponse)
async def link_playlist_pair(
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db)
):
    """Vincula manualmente uma playlist do Spotify com uma do YouTube Music (ou cria nova)."""
    name = payload.get("name")
    sp_id = payload.get("spotify_id")
    ytm_id = payload.get("ytmusic_id")
    create_on_ytm = payload.get("create_on_ytm", False)
    create_on_sp = payload.get("create_on_sp", False)

    if create_on_ytm and sp_id:
        # Criar playlist no YouTube Music
        try:
            ytm_id = await ytmusic_service.create_playlist(name, "Criada automaticamente para vincular ao Spotify")
        except Exception as e:
            err_lower = str(e).lower()
            if isinstance(e, PermissionError) or any(k in err_lower for k in ("401", "unauthorized", "must be signed in")):
                raise HTTPException(
                    status_code=401,
                    detail="Sessão do YouTube Music expirada. Reconecte o YouTube Music para continuar."
                )
            raise HTTPException(status_code=502, detail=f"Falha ao criar playlist no YouTube Music: {str(e)}")

    if create_on_sp and ytm_id:
        # Criar playlist no Spotify
        try:
            sp_id = await spotify_service.create_playlist(name, "Criada automaticamente para vincular ao YouTube Music")
        except Exception as e:
            err_lower = str(e).lower()
            if any(k in err_lower for k in ("401", "unauthorized")):
                raise HTTPException(
                    status_code=401,
                    detail="Sessão do Spotify expirada. Reconecte o Spotify para continuar."
                )
            raise HTTPException(status_code=502, detail=f"Falha ao criar playlist no Spotify: {str(e)}")

    if not sp_id or not ytm_id:
        raise HTTPException(status_code=400, detail="Identificadores de Spotify e YouTube Music são obrigatórios.")

    stmt = select(LinkedPlaylist).where(
        (LinkedPlaylist.spotify_id == sp_id) | (LinkedPlaylist.ytmusic_id == ytm_id)
    )
    res = await db.execute(stmt)
    existing = res.scalar_one_or_none()
    if existing:
        existing.name = name
        existing.spotify_id = sp_id
        existing.ytmusic_id = ytm_id
        existing.sync_enabled = True
        existing.is_unlinked = False
        existing.unlinked_reason = None
        await db.commit()
        await db.refresh(existing)
        return existing

    new_pair = LinkedPlaylist(
        name=name,
        spotify_id=sp_id,
        ytmusic_id=ytm_id,
        sync_enabled=True
    )
    db.add(new_pair)
    await db.commit()
    await db.refresh(new_pair)
    return new_pair
