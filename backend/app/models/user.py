from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Identity, SmallInteger, String, Text
from backend.app.database import Base


class AppSettings(Base):
    __tablename__ = "app_settings"

    id = Column(SmallInteger, primary_key=True, default=1)
    require_approval = Column(Boolean, default=False, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class User(Base):
    __tablename__ = "users"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    spotify_user_id = Column(Text, unique=True, nullable=False, index=True)
    email = Column(Text, nullable=True)
    display_name = Column(Text, nullable=False)
    avatar_url = Column(Text, nullable=True)
    role = Column(String(20), default="member", nullable=False)       # 'admin' | 'member'
    status = Column(String(20), default="approved", nullable=False)   # 'approved' | 'pending' | 'revoked'
    auto_sync_enabled = Column(Boolean, default=False, nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(BigInteger, Identity(), primary_key=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(Text, unique=True, nullable=False)
    user_agent = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
