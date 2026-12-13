from datetime import datetime, timezone
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Identity, Index, Text
from backend.app.database import Base


class SyncLog(Base):
    """Log de auditoria e eventos de sincronização."""
    __tablename__ = "sync_logs"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    linked_playlist_id = Column(BigInteger, ForeignKey("linked_playlists.id", ondelete="SET NULL"), nullable=True, index=True)
    level = Column(Text, default="INFO", nullable=False)           # 'INFO', 'WARN', 'ERROR', 'SUCCESS'
    action = Column(Text, nullable=False)                          # 'TRACK_ADDED', 'TRACK_REMOVED', etc.
    platform = Column(Text, nullable=True)                         # 'spotify', 'ytmusic', 'both'
    track_name = Column(Text, nullable=True)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("idx_sync_logs_user_created", "user_id", "created_at"),
    )
