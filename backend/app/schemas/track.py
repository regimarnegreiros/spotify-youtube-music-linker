from typing import List, Optional
from pydantic import BaseModel
from backend.app.schemas.playlist import TrackItem

class ManualSearchQuery(BaseModel):
    query: str
    target_platform: str  # 'ytmusic' ou 'spotify'
    limit: int = 10

class ManualSearchResult(BaseModel):
    items: List[TrackItem]

class ManualLinkRequest(BaseModel):
    linked_playlist_id: int
    spotify_track_id: str
    ytmusic_video_id: str
    spotify_title: Optional[str] = None
    spotify_artist: Optional[str] = None
    ytmusic_title: Optional[str] = None
    ytmusic_artist: Optional[str] = None

class ManualLinkResponse(BaseModel):
    success: bool
    message: str
