from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Identity, Index, Integer, Text
from backend.app.database import Base


class LinkedPlaylist(Base):
    __tablename__ = "linked_playlists"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(Text, nullable=False)
    spotify_id = Column(Text, nullable=False)        # ID da playlist ou 'LIKED_SONGS'
    ytmusic_id = Column(Text, nullable=False)        # ID da playlist ou 'LM'
    is_liked_mirror = Column(Boolean, default=False, nullable=False)
    sync_enabled = Column(Boolean, default=True, nullable=False)
    is_unlinked = Column(Boolean, default=False, nullable=False)
    unlinked_reason = Column(Text, nullable=True)
    spotify_track_count = Column(Integer, default=0, nullable=False)
    ytmusic_track_count = Column(Integer, default=0, nullable=False)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        Index("idx_linked_playlists_sp_ytm", "user_id", "spotify_id", "ytmusic_id"),
    )
