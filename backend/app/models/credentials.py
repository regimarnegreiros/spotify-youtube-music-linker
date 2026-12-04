from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime
from backend.app.database import Base

class PlatformCredential(Base):
    __tablename__ = "platform_credentials"

    id = Column(Integer, primary_key=True, index=True)
    service = Column(String(50), unique=True, index=True, nullable=False)  # 'spotify' ou 'ytmusic'
    auth_type = Column(String(50), default="oauth")                        # 'oauth' ou 'headers'
    access_token = Column(Text, nullable=True)
    refresh_token = Column(Text, nullable=True)
    token_type = Column(String(50), nullable=True)
    expires_at = Column(DateTime, nullable=True)
    raw_data = Column(Text, nullable=True)                                 # JSON com cabeçalhos ou dados brutos
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
