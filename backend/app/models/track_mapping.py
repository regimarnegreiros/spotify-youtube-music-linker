from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Index
from backend.app.database import Base

class TrackMapping(Base):
    """Mapeamento e cache de faixas entre Spotify e YouTube Music."""
    __tablename__ = "track_mappings"

    id = Column(Integer, primary_key=True, index=True)
    spotify_track_id = Column(String(255), index=True, nullable=True)
    ytmusic_video_id = Column(String(255), index=True, nullable=True)
    title = Column(String(500), nullable=False)
    artist = Column(String(500), nullable=False)
    album = Column(String(500), nullable=True)
    duration_diff_sec = Column(Float, default=0.0)
    match_status = Column(String(50), default="EXACT")   # 'EXACT', 'MANUAL_OVERRIDE', 'UNMATCHED'
    is_ignored = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("idx_track_mapping_pair", "spotify_track_id", "ytmusic_video_id"),
    )

class PlaylistSnapshot(Base):
    """Instantâneo da playlist na última sincronização para detecção de adições e remoções (3-way merge)."""
    __tablename__ = "playlist_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    linked_playlist_id = Column(Integer, ForeignKey("linked_playlists.id", ondelete="CASCADE"), index=True, nullable=False)
    platform = Column(String(20), nullable=False)        # 'spotify' ou 'ytmusic'
    track_id = Column(String(255), nullable=False)       # Spotify URI/ID ou YTM videoId
    position = Column(Integer, default=0)
    title = Column(String(500), nullable=False)
    artist = Column(String(500), nullable=False)
    album = Column(String(500), nullable=True)
    duration_ms = Column(Integer, default=0)
    preview_url = Column(String(1000), nullable=True)
    image_url = Column(String(1000), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_snapshot_lookup", "linked_playlist_id", "platform", "track_id"),
    )
