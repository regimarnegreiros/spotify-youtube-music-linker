from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime
from backend.app.database import Base

class LinkedPlaylist(Base):
    __tablename__ = "linked_playlists"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    spotify_id = Column(String(255), nullable=False, index=True)      # ID da playlist ou 'LIKED_SONGS'
    ytmusic_id = Column(String(255), nullable=False, index=True)      # ID da playlist ou 'LM'
    is_liked_mirror = Column(Boolean, default=False)                  # True para espelho de curtidas
    sync_enabled = Column(Boolean, default=True, nullable=False)      # Toggle individual On/Off
    is_unlinked = Column(Boolean, default=False, nullable=False)       # True se excluída em apenas uma plataforma
    unlinked_reason = Column(String(255), nullable=True)              # Motivo da desvinculação
    spotify_track_count = Column(Integer, default=0)
    ytmusic_track_count = Column(Integer, default=0)
    last_synced_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
