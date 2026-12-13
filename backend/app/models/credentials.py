from datetime import datetime, timezone
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Identity, String, Text, UniqueConstraint
from backend.app.database import Base


class PlatformCredential(Base):
    __tablename__ = "platform_credentials"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    service = Column(String(50), nullable=False)                     # 'spotify' ou 'ytmusic'
    auth_type = Column(String(50), default="oauth", nullable=False)   # 'oauth' ou 'headers'
    access_token_enc = Column(Text, nullable=True)
    refresh_token_enc = Column(Text, nullable=True)
    raw_data_enc = Column(Text, nullable=True)                        # JSON criptografado com Fernet
    token_type = Column(String(50), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("user_id", "service", name="uq_platform_credentials_user_service"),
    )
