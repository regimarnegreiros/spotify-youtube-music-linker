from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict


class SpotifyAuthUrlResponse(BaseModel):
    auth_url: str


class SpotifyCallbackRequest(BaseModel):
    code: str


class YTMAuthDeviceStartResponse(BaseModel):
    device_code: str
    user_code: str
    verification_url: str
    expires_in: int
    interval: int


class YTMAuthDeviceCheckRequest(BaseModel):
    device_code: str


class YTMHeadersAuthRequest(BaseModel):
    headers_raw: str


class UserSummary(BaseModel):
    id: int
    spotify_user_id: str
    email: Optional[str] = None
    display_name: str
    avatar_url: Optional[str] = None
    role: str
    status: str
    auto_sync_enabled: bool = False

    model_config = ConfigDict(from_attributes=True)


class PlatformStatusResponse(BaseModel):
    authenticated: bool = False
    user: Optional[UserSummary] = None
    spotify_connected: bool = False
    spotify_user: Optional[str] = None
    ytmusic_connected: bool = False
    ytmusic_user: Optional[str] = None
    auto_sync_interval: int = 1440


class UserPreferencesRequest(BaseModel):
    auto_sync_enabled: bool


class AdminSettingsUpdateRequest(BaseModel):
    require_approval: bool


class AdminUserStatusUpdateRequest(BaseModel):
    status: Literal["approved", "revoked"]


class AdminUserItem(BaseModel):
    id: int
    spotify_user_id: str
    email: Optional[str] = None
    display_name: str
    avatar_url: Optional[str] = None
    role: str
    status: str
    auto_sync_enabled: bool
    playlist_count: int = 0
    last_login_at: Optional[datetime] = None
    created_at: datetime


class AdminOverviewResponse(BaseModel):
    require_approval: bool
    users: List[AdminUserItem]
