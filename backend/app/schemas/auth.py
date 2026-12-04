from typing import Optional
from pydantic import BaseModel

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

class PlatformStatusResponse(BaseModel):
    spotify_connected: bool
    spotify_user: Optional[str] = None
    ytmusic_connected: bool
    ytmusic_user: Optional[str] = None
    auto_sync_interval: int
