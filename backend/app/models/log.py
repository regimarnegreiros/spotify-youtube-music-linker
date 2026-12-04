from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from backend.app.database import Base

class SyncLog(Base):
    """Log de auditoria e eventos de sincronização."""
    __tablename__ = "sync_logs"

    id = Column(Integer, primary_key=True, index=True)
    linked_playlist_id = Column(Integer, ForeignKey("linked_playlists.id", ondelete="SET NULL"), nullable=True)
    level = Column(String(20), default="INFO")           # 'INFO', 'WARN', 'ERROR', 'SUCCESS'
    action = Column(String(50), nullable=False)          # 'TRACK_ADDED', 'TRACK_REMOVED', 'PLAYLIST_CREATED', 'SYNC_COMPLETED', etc.
    platform = Column(String(50), nullable=True)         # 'spotify', 'ytmusic', 'both'
    track_name = Column(String(500), nullable=True)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
