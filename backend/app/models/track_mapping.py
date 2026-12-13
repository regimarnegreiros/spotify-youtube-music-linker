from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Identity, Index, Integer, Text
from backend.app.database import Base


class TrackMapping(Base):
    """Mapeamento e cache de faixas entre Spotify e YouTube Music."""
    __tablename__ = "track_mappings"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    spotify_track_id = Column(Text, nullable=True)
    ytmusic_video_id = Column(Text, nullable=True)
    title = Column(Text, nullable=False)
    artist = Column(Text, nullable=False)
    album = Column(Text, nullable=True)
    duration_diff_sec = Column(Float, default=0.0, nullable=False)
    match_status = Column(Text, default="EXACT", nullable=False)   # 'EXACT', 'MANUAL_OVERRIDE', 'UNMATCHED'
    is_ignored = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        Index("idx_track_mappings_user_sp", "user_id", "spotify_track_id"),
        Index("idx_track_mappings_user_ytm", "user_id", "ytmusic_video_id"),
    )


class PlaylistSnapshot(Base):
    """Instantâneo da playlist na última sincronização para detecção de adições e remoções (3-way merge)."""
    __tablename__ = "playlist_snapshots"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    linked_playlist_id = Column(BigInteger, ForeignKey("linked_playlists.id", ondelete="CASCADE"), index=True, nullable=False)
    platform = Column(Text, nullable=False)        # 'spotify' ou 'ytmusic'
    track_id = Column(Text, nullable=False)        # Spotify URI/ID ou YTM videoId
    position = Column(Integer, default=0, nullable=False)
    title = Column(Text, nullable=False)
    artist = Column(Text, nullable=False)
    album = Column(Text, nullable=True)
    duration_ms = Column(Integer, default=0, nullable=False)
    preview_url = Column(Text, nullable=True)
    image_url = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("idx_snapshot_lookup", "linked_playlist_id", "platform", "track_id"),
    )
