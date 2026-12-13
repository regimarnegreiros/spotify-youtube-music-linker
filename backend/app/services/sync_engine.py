import asyncio
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete
from sqlalchemy.future import select

from backend.app.database import AsyncSessionLocal
from backend.app.models.log import SyncLog
from backend.app.models.playlist import LinkedPlaylist
from backend.app.models.track_mapping import PlaylistSnapshot, TrackMapping
from backend.app.schemas.playlist import SideBySideTrackPair, TrackItem
from backend.app.services.matcher import clean_title, match_tracks
from backend.app.services.spotify_service import spotify_service
from backend.app.services.ytmusic_service import ytmusic_service

# Fila em memória para eventos em tempo real (SSE - mantida até migração para polling no PR 3)
event_subscribers: List[tuple[int, asyncio.Queue]] = []


async def broadcast_event(user_id: int, event_type: str, data: Dict[str, Any]):
    """Transmite um evento SSE apenas para os assinantes do mesmo user_id."""
    dead_subs = []
    for sub_uid, queue in event_subscribers:
        if sub_uid != user_id:
            continue
        try:
            await queue.put({"event": event_type, "data": data})
        except Exception:
            dead_subs.append((sub_uid, queue))
    for item in dead_subs:
        if item in event_subscribers:
            event_subscribers.remove(item)


class SyncEngine:
    async def log_action(
        self,
        session,
        user_id: int,
        action: str,
        message: str,
        level: str = "INFO",
        playlist_id: Optional[int] = None,
        platform: Optional[str] = None,
        track_name: Optional[str] = None,
    ):
        """Registra um log de auditoria no PostgreSQL e emite via SSE para o usuário."""
        now = datetime.now(timezone.utc)
        log = SyncLog(
            user_id=user_id,
            linked_playlist_id=playlist_id,
            level=level,
            action=action,
            platform=platform,
            track_name=track_name,
            message=message,
            created_at=now,
        )
        session.add(log)
        await session.commit()
        await broadcast_event(
            user_id,
            "sync_log",
            {
                "level": level,
                "action": action,
                "platform": platform,
                "track_name": track_name,
                "message": message,
                "time": now.strftime("%H:%M:%S"),
            },
        )

    async def ensure_liked_mirrors(self, session, user_id: int) -> List[LinkedPlaylist]:
        """Garante a existência das duas playlists espelho de curtidas para user_id."""
        # 1. Curtidas no Spotify -> Playlist 'Curtidas no Spotify' no YouTube Music
        stmt_ytm = select(LinkedPlaylist).where(
            LinkedPlaylist.user_id == user_id,
            LinkedPlaylist.is_liked_mirror == True,
            LinkedPlaylist.spotify_id == "LIKED_SONGS",
        )
        res_ytm = await session.execute(stmt_ytm)
        mirror_ytm = res_ytm.scalar_one_or_none()

        if mirror_ytm:
            if await ytmusic_service.playlist_exists(user_id, mirror_ytm.ytmusic_id) is False:
                print(f"Playlist espelho YTM '{mirror_ytm.name}' não existe mais no YouTube Music. Recriando...")
                await session.execute(delete(PlaylistSnapshot).where(PlaylistSnapshot.linked_playlist_id == mirror_ytm.id))
                await session.delete(mirror_ytm)
                await session.commit()
                mirror_ytm = None

        if not mirror_ytm and await ytmusic_service.is_authenticated(user_id):
            try:
                ytm_playlists = await ytmusic_service.get_user_playlists(user_id)
                target_ytm_id = None
                for p in ytm_playlists:
                    if p["name"].strip().lower() == "curtidas no spotify":
                        target_ytm_id = p["id"]
                        break
                if not target_ytm_id:
                    target_ytm_id = await ytmusic_service.create_playlist(
                        user_id,
                        "Curtidas no Spotify",
                        "Músicas curtidas no Spotify sincronizadas automaticamente",
                    )

                mirror_ytm = LinkedPlaylist(
                    user_id=user_id,
                    name="Curtidas no Spotify",
                    spotify_id="LIKED_SONGS",
                    ytmusic_id=target_ytm_id,
                    is_liked_mirror=True,
                    sync_enabled=True,
                )
                session.add(mirror_ytm)
                await session.commit()
            except Exception as e:
                print(f"Erro ao inicializar espelho de curtidas YTM: {e}")

        # 2. Curtidas no YouTube -> Playlist 'Curtidas no YouTube' no Spotify
        stmt_sp = select(LinkedPlaylist).where(
            LinkedPlaylist.user_id == user_id,
            LinkedPlaylist.is_liked_mirror == True,
            LinkedPlaylist.ytmusic_id == "LM",
        )
        res_sp = await session.execute(stmt_sp)
        mirror_sp = res_sp.scalar_one_or_none()

        if mirror_sp:
            if await spotify_service.playlist_exists(user_id, mirror_sp.spotify_id) is False:
                print(f"Playlist espelho Spotify '{mirror_sp.name}' não existe mais no Spotify. Recriando...")
                await session.execute(delete(PlaylistSnapshot).where(PlaylistSnapshot.linked_playlist_id == mirror_sp.id))
                await session.delete(mirror_sp)
                await session.commit()
                mirror_sp = None

        if not mirror_sp and await spotify_service.get_valid_token(user_id) is not None:
            try:
                sp_playlists = await spotify_service.get_user_playlists(user_id)
                target_sp_id = None
                for p in sp_playlists:
                    if p["name"].strip().lower() == "curtidas no youtube":
                        target_sp_id = p["id"]
                        break
                if not target_sp_id:
                    target_sp_id = await spotify_service.create_playlist(
                        user_id,
                        "Curtidas no YouTube",
                        "Músicas curtidas no YouTube Music sincronizadas automaticamente",
                    )

                mirror_sp = LinkedPlaylist(
                    user_id=user_id,
                    name="Curtidas no YouTube",
                    spotify_id=target_sp_id,
                    ytmusic_id="LM",
                    is_liked_mirror=True,
                    sync_enabled=True,
                )
                session.add(mirror_sp)
                await session.commit()
            except Exception as e:
                print(f"Erro ao inicializar espelho de curtidas Spotify: {e}")

        stmt = select(LinkedPlaylist).where(
            LinkedPlaylist.user_id == user_id,
            LinkedPlaylist.is_liked_mirror == True,
        )
        res = await session.execute(stmt)
        return res.scalars().all()

    async def get_or_match_ytm_track(self, session, user_id: int, sp_track: TrackItem) -> Optional[str]:
        """Verifica cache do usuário ou procura correspondência exata no YouTube Music."""
        stmt = select(TrackMapping).where(
            TrackMapping.user_id == user_id,
            TrackMapping.spotify_track_id == sp_track.id,
        )
        res = await session.execute(stmt)
        mapping = res.scalars().first()

        if mapping and mapping.match_status in ("EXACT", "MANUAL_OVERRIDE") and mapping.ytmusic_video_id:
            return mapping.ytmusic_video_id

        clean = clean_title(sp_track.title)
        clean_artist = re.sub(
            r",\s*(Continental|Som Livre|Warner Music|Sony Music|Universal Music)\b",
            "",
            sp_track.artist,
            flags=re.IGNORECASE,
        ).strip()
        primary_artist = clean_artist.split(",")[0].strip()
        queries = [
            f"{clean_artist} {clean}",
            f"{primary_artist} {clean}",
            f"{clean} {primary_artist}",
        ]

        candidates = []
        seen_cand_ids = set()
        for q in queries:
            try:
                cands = await ytmusic_service.search_songs(q, limit=10)
                for c in cands:
                    if c.id not in seen_cand_ids:
                        seen_cand_ids.add(c.id)
                        candidates.append(c)
            except Exception as e:
                print(f"Aviso ao buscar '{q}' no YouTube Music: {e}")
            if len(candidates) >= 15:
                break

        matched_cand = None
        matched_diff = 0.0
        for cand in candidates:
            is_match, score, diff, reason = match_tracks(
                sp_track.title, sp_track.artist, sp_track.duration_ms,
                cand.title, cand.artist, cand.duration_ms,
                allow_live_variance=False,
            )
            if is_match:
                matched_cand = cand
                matched_diff = diff
                break

        if not matched_cand:
            for cand in candidates:
                is_match, score, diff, reason = match_tracks(
                    sp_track.title, sp_track.artist, sp_track.duration_ms,
                    cand.title, cand.artist, cand.duration_ms,
                    allow_live_variance=True,
                )
                if is_match and diff <= 3.5:
                    matched_cand = cand
                    matched_diff = diff
                    break

        if matched_cand:
            if mapping:
                mapping.ytmusic_video_id = matched_cand.id
                mapping.title = sp_track.title
                mapping.artist = sp_track.artist
                mapping.album = sp_track.album
                mapping.duration_diff_sec = matched_diff
                mapping.match_status = "EXACT"
                mapping.updated_at = datetime.now(timezone.utc)
            else:
                new_map = TrackMapping(
                    user_id=user_id,
                    spotify_track_id=sp_track.id,
                    ytmusic_video_id=matched_cand.id,
                    title=sp_track.title,
                    artist=sp_track.artist,
                    album=sp_track.album,
                    duration_diff_sec=matched_diff,
                    match_status="EXACT",
                )
                session.add(new_map)
            await session.commit()
            return matched_cand.id

        if not mapping:
            unmatched = TrackMapping(
                user_id=user_id,
                spotify_track_id=sp_track.id,
                ytmusic_video_id=None,
                title=sp_track.title,
                artist=sp_track.artist,
                album=sp_track.album,
                duration_diff_sec=0.0,
                match_status="UNMATCHED",
            )
            session.add(unmatched)
            await session.commit()
        return None

    async def get_or_match_spotify_track(self, session, user_id: int, ytm_track: TrackItem) -> Optional[str]:
        """Verifica cache do usuário ou procura correspondência exata no Spotify."""
        stmt = select(TrackMapping).where(
            TrackMapping.user_id == user_id,
            TrackMapping.ytmusic_video_id == ytm_track.id,
        )
        res = await session.execute(stmt)
        mapping = res.scalars().first()

        if mapping and mapping.match_status in ("EXACT", "MANUAL_OVERRIDE") and mapping.spotify_track_id:
            return mapping.spotify_track_id

        clean = clean_title(ytm_track.title)
        clean_artist = re.sub(
            r",\s*(Continental|Som Livre|Warner Music|Sony Music|Universal Music)\b",
            "",
            ytm_track.artist,
            flags=re.IGNORECASE,
        ).strip()
        primary_artist = clean_artist.split(",")[0].strip()
        queries = [
            f"{clean_artist} {clean}",
            f"{primary_artist} {clean}",
        ]
        parts = re.split(r"\s+[-–—]\s+", clean)
        if len(parts) >= 2:
            queries.append(f"{parts[0]} {parts[1]}")
            queries.append(f"{parts[1]} {parts[0]}")
        queries.append(clean)

        candidates = []
        seen_cand_ids = set()
        for q in queries:
            try:
                cands = await spotify_service.search_tracks(user_id, q, limit=5)
                for c in cands:
                    if c.id not in seen_cand_ids:
                        seen_cand_ids.add(c.id)
                        candidates.append(c)
            except Exception as e:
                print(f"Aviso ao buscar '{q}' no Spotify: {e}")
            if len(candidates) >= 12:
                break

        matched_cand = None
        matched_diff = 0.0
        for cand in candidates:
            is_match, score, diff, reason = match_tracks(
                cand.title, cand.artist, cand.duration_ms,
                ytm_track.title, ytm_track.artist, ytm_track.duration_ms,
                allow_live_variance=False,
            )
            if not is_match and len(parts) >= 2:
                is_m1, s1, d1, _ = match_tracks(
                    cand.title, cand.artist, cand.duration_ms,
                    parts[1], parts[0], ytm_track.duration_ms,
                    allow_live_variance=False,
                )
                is_m2, s2, d2, _ = match_tracks(
                    cand.title, cand.artist, cand.duration_ms,
                    parts[0], parts[1], ytm_track.duration_ms,
                    allow_live_variance=False,
                )
                if is_m1 or is_m2:
                    is_match = True
                    diff = d1 if is_m1 else d2

            if is_match:
                matched_cand = cand
                matched_diff = diff
                break

        if not matched_cand:
            for cand in candidates:
                is_match, score, diff, reason = match_tracks(
                    cand.title, cand.artist, cand.duration_ms,
                    ytm_track.title, ytm_track.artist, ytm_track.duration_ms,
                    allow_live_variance=True,
                )
                if is_match and diff <= 3.5:
                    matched_cand = cand
                    matched_diff = diff
                    break

        if matched_cand:
            if mapping:
                mapping.spotify_track_id = matched_cand.id
                mapping.title = ytm_track.title
                mapping.artist = ytm_track.artist
                mapping.album = ytm_track.album
                mapping.duration_diff_sec = matched_diff
                mapping.match_status = "EXACT"
                mapping.updated_at = datetime.now(timezone.utc)
            else:
                new_map = TrackMapping(
                    user_id=user_id,
                    spotify_track_id=matched_cand.id,
                    ytmusic_video_id=ytm_track.id,
                    title=ytm_track.title,
                    artist=ytm_track.artist,
                    album=ytm_track.album,
                    duration_diff_sec=matched_diff,
                    match_status="EXACT",
                )
                session.add(new_map)
            await session.commit()
            return matched_cand.id

        if not mapping:
            unmatched = TrackMapping(
                user_id=user_id,
                spotify_track_id=None,
                ytmusic_video_id=ytm_track.id,
                title=ytm_track.title,
                artist=ytm_track.artist,
                album=ytm_track.album,
                duration_diff_sec=0.0,
                match_status="UNMATCHED",
            )
            session.add(unmatched)
            await session.commit()
        return None

    async def sync_playlist_pair(self, user_id: int, playlist_id: int, force: bool = False) -> Dict[str, Any]:
        """Sincroniza um par específico de playlists pertencente a user_id (3-way merge snapshot)."""
        async with AsyncSessionLocal() as session:
            stmt = select(LinkedPlaylist).where(
                LinkedPlaylist.id == playlist_id,
                LinkedPlaylist.user_id == user_id,
            )
            res = await session.execute(stmt)
            lp = res.scalar_one_or_none()

            if not lp:
                raise ValueError("Playlist não encontrada.")

            if not lp.sync_enabled and not force:
                return {"status": "skipped", "reason": "Sincronização desativada para esta playlist."}

            await self.log_action(
                session, user_id, "SYNC_STARTED", f"Iniciando sincronização de '{lp.name}'...",
                playlist_id=lp.id
            )

            # 0. Verificar se as playlists continuam existindo nas plataformas (tri-estado)
            if not lp.is_liked_mirror:
                sp_exists = await spotify_service.playlist_exists(user_id, lp.spotify_id)
                ytm_exists = await ytmusic_service.playlist_exists(user_id, lp.ytmusic_id)

                if sp_exists is None or ytm_exists is None:
                    msg = (
                        "Não foi possível verificar as playlists nas plataformas. "
                        "Verifique se Spotify e YouTube Music estão conectados (a sessão pode ter expirado)."
                    )
                    await self.log_action(session, user_id, "SYNC_WARNING", msg, level="WARN", playlist_id=lp.id)
                    raise ValueError(msg)

                if sp_exists is False and ytm_exists is False:
                    msg = f"Playlist '{lp.name}' foi removida do site pois foi excluída no Spotify e no YouTube Music."
                    await session.execute(delete(PlaylistSnapshot).where(PlaylistSnapshot.linked_playlist_id == lp.id))
                    await session.delete(lp)
                    await session.commit()
                    await self.log_action(session, user_id, "PLAYLIST_REMOVED", msg, level="INFO")
                    return {"status": "removed", "reason": msg}

                if sp_exists is False or ytm_exists is False:
                    missing = "Spotify" if sp_exists is False else "YouTube Music"
                    surviving = "YouTube Music" if sp_exists is False else "Spotify"
                    lp.is_unlinked = True
                    lp.sync_enabled = False
                    lp.unlinked_reason = f"Excluída no {missing}"
                    await session.commit()
                    msg = f"Playlist '{lp.name}' foi desvinculada pois foi excluída no {missing}. A playlist no {surviving} foi preservada intacta."
                    await self.log_action(session, user_id, "PLAYLIST_UNLINKED", msg, level="WARN", playlist_id=lp.id)
                    return {"status": "unlinked", "reason": msg}

            # 1. Obter faixas atuais de cada lado
            if lp.is_liked_mirror:
                if lp.spotify_id == "LIKED_SONGS":
                    sp_current = await spotify_service.get_liked_songs(user_id)
                    ytm_current = await ytmusic_service.get_playlist_tracks(user_id, lp.ytmusic_id)
                else:
                    sp_current = await spotify_service.get_playlist_tracks(user_id, lp.spotify_id)
                    ytm_current = await ytmusic_service.get_liked_songs(user_id)
            else:
                sp_current = await spotify_service.get_playlist_tracks(user_id, lp.spotify_id)
                ytm_current = await ytmusic_service.get_playlist_tracks(user_id, lp.ytmusic_id)

            sp_map = {t.id: t for t in sp_current}
            ytm_map = {t.id: t for t in ytm_current}

            # 2. Carregar snapshots anteriores
            stmt_snap_sp = select(PlaylistSnapshot).where(
                PlaylistSnapshot.linked_playlist_id == lp.id,
                PlaylistSnapshot.platform == "spotify",
            )
            snap_sp_rows = {row.track_id: row for row in (await session.execute(stmt_snap_sp)).scalars().all()}

            stmt_snap_ytm = select(PlaylistSnapshot).where(
                PlaylistSnapshot.linked_playlist_id == lp.id,
                PlaylistSnapshot.platform == "ytmusic",
            )
            snap_ytm_rows = {row.track_id: row for row in (await session.execute(stmt_snap_ytm)).scalars().all()}

            # 3. Detectar Adições e Remoções
            sp_added_ids = set(sp_map.keys()) - set(snap_sp_rows.keys())
            sp_removed_ids = set(snap_sp_rows.keys()) - set(sp_map.keys())
            ytm_added_ids = set(ytm_map.keys()) - set(snap_ytm_rows.keys())
            ytm_removed_ids = set(snap_ytm_rows.keys()) - set(ytm_map.keys())

            sp_track_ids = list(sp_map.keys())
            existing_sp_to_ytm = {}
            if sp_track_ids:
                stmt_mappings = select(TrackMapping).where(
                    TrackMapping.user_id == user_id,
                    TrackMapping.spotify_track_id.in_(sp_track_ids),
                    TrackMapping.match_status.in_(("EXACT", "MANUAL_OVERRIDE")),
                    TrackMapping.ytmusic_video_id.isnot(None),
                )
                existing_sp_to_ytm = {
                    m.spotify_track_id: m.ytmusic_video_id
                    for m in (await session.execute(stmt_mappings)).scalars().all()
                }

            missing_on_ytm_ids = {
                sp_tid for sp_tid in sp_map.keys()
                if sp_tid not in existing_sp_to_ytm or existing_sp_to_ytm[sp_tid] not in ytm_map
            }
            to_match_sp_ids = sp_added_ids.union(missing_on_ytm_ids)

            ytm_track_ids = list(ytm_map.keys())
            existing_ytm_to_sp = {}
            if ytm_track_ids:
                stmt_ytm_mappings = select(TrackMapping).where(
                    TrackMapping.user_id == user_id,
                    TrackMapping.ytmusic_video_id.in_(ytm_track_ids),
                    TrackMapping.match_status.in_(("EXACT", "MANUAL_OVERRIDE")),
                    TrackMapping.spotify_track_id.isnot(None),
                )
                existing_ytm_to_sp = {
                    m.ytmusic_video_id: m.spotify_track_id
                    for m in (await session.execute(stmt_ytm_mappings)).scalars().all()
                }

            missing_on_sp_ids = {
                ytm_vid for ytm_vid in ytm_map.keys()
                if ytm_vid not in existing_ytm_to_sp or existing_ytm_to_sp[ytm_vid] not in sp_map
            }
            to_match_ytm_ids = ytm_added_ids.union(missing_on_sp_ids)

            # 4. Processar Adições do Spotify -> YTM com matching concorrente
            sem = asyncio.Semaphore(4)

            async def match_sp_track(tid):
                track = sp_map[tid]
                async with sem:
                    async with AsyncSessionLocal() as local_session:
                        vid = await self.get_or_match_ytm_track(local_session, user_id, track)
                        return (track, vid)

            matched_sp_to_ytm = await asyncio.gather(*[match_sp_track(tid) for tid in to_match_sp_ids])

            ytm_to_add = []
            for track, ytm_vid in matched_sp_to_ytm:
                if ytm_vid:
                    if ytm_vid not in ytm_map and ytm_vid not in ytm_to_add:
                        ytm_to_add.append(ytm_vid)
                        await self.log_action(
                            session, user_id, "TRACK_ADDED",
                            f"Música '{track.title}' adicionada ao YouTube Music",
                            level="SUCCESS", playlist_id=lp.id, platform="ytmusic", track_name=track.title,
                        )
                else:
                    await self.log_action(
                        session, user_id, "MATCH_FAILED",
                        f"Correspondência exata não encontrada para '{track.title}' - {track.artist}",
                        level="WARN", playlist_id=lp.id, platform="ytmusic", track_name=track.title,
                    )

            if ytm_to_add:
                await ytmusic_service.add_tracks_to_playlist(user_id, lp.ytmusic_id, ytm_to_add)

            # 5. Processar Adições do YTM -> Spotify com matching concorrente
            async def match_ytm_track(vid):
                track = ytm_map[vid]
                async with sem:
                    async with AsyncSessionLocal() as local_session:
                        sp_id = await self.get_or_match_spotify_track(local_session, user_id, track)
                        return (track, sp_id)

            matched_ytm_to_sp = await asyncio.gather(*[match_ytm_track(vid) for vid in to_match_ytm_ids])

            sp_to_add = []
            for track, sp_tid in matched_ytm_to_sp:
                if sp_tid:
                    if sp_tid not in sp_map and sp_tid not in sp_to_add:
                        sp_to_add.append(sp_tid)
                        await self.log_action(
                            session, user_id, "TRACK_ADDED",
                            f"Música '{track.title}' adicionada ao Spotify",
                            level="SUCCESS", playlist_id=lp.id, platform="spotify", track_name=track.title,
                        )
                else:
                    await self.log_action(
                        session, user_id, "MATCH_FAILED",
                        f"Correspondência exata não encontrada para '{track.title}' - {track.artist}",
                        level="WARN", playlist_id=lp.id, platform="spotify", track_name=track.title,
                    )

            if sp_to_add:
                await spotify_service.add_tracks_to_playlist(user_id, lp.spotify_id, sp_to_add)

            if lp.spotify_id != "LIKED_SONGS":
                try:
                    await spotify_service.deduplicate_playlist(user_id, lp.spotify_id)
                except Exception as e:
                    print(f"Aviso ao deduplicar playlist do Spotify: {e}")

            # 6. Processar Remoções
            for tid in sp_removed_ids:
                stmt_m = select(TrackMapping).where(
                    TrackMapping.user_id == user_id,
                    TrackMapping.spotify_track_id == tid,
                )
                m = (await session.execute(stmt_m)).scalars().first()
                if m and m.ytmusic_video_id and m.ytmusic_video_id in ytm_map:
                    try:
                        await ytmusic_service.remove_tracks_from_playlist(
                            user_id, lp.ytmusic_id, [{"videoId": m.ytmusic_video_id}]
                        )
                        await self.log_action(
                            session, user_id, "TRACK_REMOVED",
                            f"Música '{m.title}' removida do YouTube Music (propagação de remoção do Spotify)",
                            playlist_id=lp.id, platform="ytmusic", track_name=m.title,
                        )
                    except Exception as e:
                        print(f"Erro ao remover do YTM: {e}")

            for vid in ytm_removed_ids:
                stmt_m = select(TrackMapping).where(
                    TrackMapping.user_id == user_id,
                    TrackMapping.ytmusic_video_id == vid,
                )
                m = (await session.execute(stmt_m)).scalars().first()
                if m and m.spotify_track_id and m.spotify_track_id in sp_map:
                    try:
                        await spotify_service.remove_tracks_from_playlist(
                            user_id, lp.spotify_id, [m.spotify_track_id]
                        )
                        await self.log_action(
                            session, user_id, "TRACK_REMOVED",
                            f"Música '{m.title}' removida do Spotify (propagação de remoção do YouTube)",
                            playlist_id=lp.id, platform="spotify", track_name=m.title,
                        )
                    except Exception as e:
                        print(f"Erro ao remover do Spotify: {e}")

            if ytm_to_add or sp_to_add or sp_removed_ids or ytm_removed_ids:
                try:
                    if lp.is_liked_mirror:
                        if lp.spotify_id == "LIKED_SONGS":
                            sp_current = await spotify_service.get_liked_songs(user_id)
                            ytm_current = await ytmusic_service.get_playlist_tracks(user_id, lp.ytmusic_id)
                        else:
                            ytm_current = await ytmusic_service.get_liked_songs(user_id)
                            sp_current = await spotify_service.get_playlist_tracks(user_id, lp.spotify_id)
                    else:
                        sp_current = await spotify_service.get_playlist_tracks(user_id, lp.spotify_id)
                        ytm_current = await ytmusic_service.get_playlist_tracks(user_id, lp.ytmusic_id)
                except Exception as e:
                    print(f"Aviso ao recarregar faixas para snapshot final: {e}")

            # 7. Atualizar snapshots atômicos no PostgreSQL
            await session.execute(
                delete(PlaylistSnapshot).where(PlaylistSnapshot.linked_playlist_id == lp.id)
            )

            for idx, track in enumerate(sp_current):
                session.add(PlaylistSnapshot(
                    linked_playlist_id=lp.id,
                    platform="spotify",
                    track_id=track.id,
                    position=idx,
                    title=track.title,
                    artist=track.artist,
                    album=track.album,
                    duration_ms=track.duration_ms,
                    preview_url=track.preview_url,
                    image_url=track.image_url,
                ))

            for idx, track in enumerate(ytm_current):
                session.add(PlaylistSnapshot(
                    linked_playlist_id=lp.id,
                    platform="ytmusic",
                    track_id=track.id,
                    position=idx,
                    title=track.title,
                    artist=track.artist,
                    album=track.album,
                    duration_ms=track.duration_ms,
                    preview_url=track.preview_url,
                    image_url=track.image_url,
                ))

            lp.spotify_track_count = len(sp_current)
            lp.ytmusic_track_count = len(ytm_current)
            lp.last_synced_at = datetime.now(timezone.utc)
            await session.commit()

            await self.log_action(
                session, user_id, "SYNC_COMPLETED",
                f"Sincronização de '{lp.name}' concluída com sucesso! (Spotify: {len(sp_current)}, YTM: {len(ytm_current)})",
                level="SUCCESS", playlist_id=lp.id,
            )

            return {
                "status": "success",
                "playlist_id": lp.id,
                "name": lp.name,
                "spotify_count": len(sp_current),
                "ytmusic_count": len(ytm_current),
            }

    async def sync_all_active(self, user_id: int) -> List[Dict[str, Any]]:
        """Sincroniza todas as playlists ativas de user_id."""
        results = []
        async with AsyncSessionLocal() as session:
            await self.ensure_liked_mirrors(session, user_id)

            stmt = select(LinkedPlaylist).where(
                LinkedPlaylist.user_id == user_id,
                LinkedPlaylist.sync_enabled == True,
                LinkedPlaylist.is_unlinked == False,
            )
            playlists = (await session.execute(stmt)).scalars().all()

        for p in playlists:
            try:
                res = await self.sync_playlist_pair(user_id, p.id, force=False)
                results.append(res)
            except Exception as e:
                print(f"Erro ao sincronizar playlist {p.name}: {e}")
                results.append({"status": "error", "playlist_id": p.id, "error": str(e)})

        return results

    async def build_side_by_side_view(self, user_id: int, playlist_id: int) -> Dict[str, Any]:
        """Gera a visualização de comparação lado a lado para uma playlist do usuário."""
        async with AsyncSessionLocal() as session:
            stmt = select(LinkedPlaylist).where(
                LinkedPlaylist.id == playlist_id,
                LinkedPlaylist.user_id == user_id,
            )
            lp = (await session.execute(stmt)).scalar_one_or_none()

            if not lp:
                raise ValueError("Playlist não encontrada.")

            stmt_sp = select(PlaylistSnapshot).where(
                PlaylistSnapshot.linked_playlist_id == lp.id,
                PlaylistSnapshot.platform == "spotify",
            ).order_by(PlaylistSnapshot.position)
            sp_snapshots = (await session.execute(stmt_sp)).scalars().all()

            stmt_ytm = select(PlaylistSnapshot).where(
                PlaylistSnapshot.linked_playlist_id == lp.id,
                PlaylistSnapshot.platform == "ytmusic",
            ).order_by(PlaylistSnapshot.position)
            ytm_snapshots = (await session.execute(stmt_ytm)).scalars().all()

            if not sp_snapshots and not ytm_snapshots:
                try:
                    if lp.is_liked_mirror:
                        if lp.spotify_id == "LIKED_SONGS":
                            sp_current = await spotify_service.get_liked_songs(user_id)
                            ytm_current = await ytmusic_service.get_playlist_tracks(user_id, lp.ytmusic_id)
                        else:
                            ytm_current = await ytmusic_service.get_liked_songs(user_id)
                            sp_current = await spotify_service.get_playlist_tracks(user_id, lp.spotify_id)
                    else:
                        sp_current = await spotify_service.get_playlist_tracks(user_id, lp.spotify_id)
                        ytm_current = await ytmusic_service.get_playlist_tracks(user_id, lp.ytmusic_id)

                    for idx, track in enumerate(sp_current):
                        session.add(PlaylistSnapshot(
                            linked_playlist_id=lp.id,
                            platform="spotify",
                            track_id=track.id,
                            position=idx,
                            title=track.title,
                            artist=track.artist,
                            album=track.album,
                            duration_ms=track.duration_ms,
                            preview_url=track.preview_url,
                            image_url=track.image_url,
                        ))
                    for idx, track in enumerate(ytm_current):
                        session.add(PlaylistSnapshot(
                            linked_playlist_id=lp.id,
                            platform="ytmusic",
                            track_id=track.id,
                            position=idx,
                            title=track.title,
                            artist=track.artist,
                            album=track.album,
                            duration_ms=track.duration_ms,
                            preview_url=track.preview_url,
                            image_url=track.image_url,
                        ))
                    lp.spotify_track_count = len(sp_current)
                    lp.ytmusic_track_count = len(ytm_current)
                    await session.commit()

                    sp_snapshots = (await session.execute(stmt_sp)).scalars().all()
                    ytm_snapshots = (await session.execute(stmt_ytm)).scalars().all()
                except Exception as e:
                    print(f"Aviso ao inicializar faixas para o comparador: {e}")

            stmt_maps = select(TrackMapping).where(TrackMapping.user_id == user_id)
            mappings = (await session.execute(stmt_maps)).scalars().all()

            sp_to_ytm_map = defaultdict(list)
            for m in mappings:
                if m.spotify_track_id and m.ytmusic_video_id and m.match_status in ("EXACT", "MANUAL_OVERRIDE"):
                    sp_to_ytm_map[m.spotify_track_id].append(m)

            ytm_dict = {
                snap.track_id: TrackItem(
                    id=snap.track_id,
                    title=snap.title,
                    artist=snap.artist,
                    album=snap.album,
                    duration_ms=snap.duration_ms,
                    duration_str=f"{snap.duration_ms // 60000}:{(snap.duration_ms % 60000) // 1000:02d}",
                    preview_url=None,
                    image_url=snap.image_url,
                    external_url=f"https://music.youtube.com/watch?v={snap.track_id}",
                )
                for snap in ytm_snapshots
            }

            matched_ytm_ids = set()
            pairs: List[SideBySideTrackPair] = []
            matched_count = 0
            unmatched_count = 0

            for sp_snap in sp_snapshots:
                sp_item = TrackItem(
                    id=sp_snap.track_id,
                    title=sp_snap.title,
                    artist=sp_snap.artist,
                    album=sp_snap.album,
                    duration_ms=sp_snap.duration_ms,
                    duration_str=f"{sp_snap.duration_ms // 60000}:{(sp_snap.duration_ms % 60000) // 1000:02d}",
                    preview_url=sp_snap.preview_url,
                    image_url=sp_snap.image_url,
                    external_url=f"https://open.spotify.com/track/{sp_snap.track_id}",
                )

                ytm_item = None
                status = "UNMATCHED_SPOTIFY"
                diff_sec = None

                maps = sp_to_ytm_map.get(sp_snap.track_id, [])
                prioritized_map = next((m for m in maps if m.ytmusic_video_id in ytm_dict), None)

                if prioritized_map and prioritized_map.ytmusic_video_id in ytm_dict:
                    ytm_item = ytm_dict[prioritized_map.ytmusic_video_id]
                    matched_ytm_ids.add(prioritized_map.ytmusic_video_id)
                    status = "EXACT_MATCH" if prioritized_map.match_status == "EXACT" else "MANUAL_LINK"
                    diff_sec = round(abs(sp_item.duration_ms - ytm_item.duration_ms) / 1000.0, 1)
                    matched_count += 1
                else:
                    for ytm_vid, potential_ytm in ytm_dict.items():
                        if ytm_vid not in matched_ytm_ids:
                            ok, _, m_diff, _ = match_tracks(
                                sp_item.title, sp_item.artist, sp_item.duration_ms,
                                potential_ytm.title, potential_ytm.artist, potential_ytm.duration_ms,
                                allow_live_variance=True,
                            )
                            if ok:
                                ytm_item = potential_ytm
                                matched_ytm_ids.add(ytm_vid)
                                status = "EXACT_MATCH"
                                diff_sec = round(m_diff, 1)
                                matched_count += 1
                                break

                    if not ytm_item:
                        unmatched_count += 1

                pairs.append(SideBySideTrackPair(
                    pair_id=f"pair_{sp_snap.track_id}",
                    spotify_track=sp_item,
                    ytmusic_track=ytm_item,
                    status=status,
                    duration_diff_sec=diff_sec,
                ))

            for ytm_vid, ytm_item in ytm_dict.items():
                if ytm_vid not in matched_ytm_ids:
                    unmatched_count += 1
                    pairs.append(SideBySideTrackPair(
                        pair_id=f"pair_ytm_{ytm_vid}",
                        spotify_track=None,
                        ytmusic_track=ytm_item,
                        status="UNMATCHED_YTM",
                        duration_diff_sec=None,
                    ))

            return {
                "playlist_id": lp.id,
                "playlist_name": lp.name,
                "is_liked_mirror": lp.is_liked_mirror,
                "sync_enabled": lp.sync_enabled,
                "total_pairs": len(pairs),
                "matched_count": matched_count,
                "unmatched_count": unmatched_count,
                "pairs": pairs,
            }


sync_engine = SyncEngine()
