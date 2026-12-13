from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class LinkedPlaylistResponse(BaseModel):
    id: int
    name: str
    spotify_id: str
    ytmusic_id: str
    is_liked_mirror: bool
    sync_enabled: bool
    is_unlinked: bool = False
    unlinked_reason: Optional[str] = None
    spotify_track_count: int
    ytmusic_track_count: int
    last_synced_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class LinkedPlaylistToggleRequest(BaseModel):
    sync_enabled: bool


class TrackItem(BaseModel):
    id: str
    title: str
    artist: str
    album: Optional[str] = None
    duration_ms: int
    duration_str: str
    preview_url: Optional[str] = None
    image_url: Optional[str] = None
    external_url: Optional[str] = None


class SideBySideTrackPair(BaseModel):
    pair_id: str
    spotify_track: Optional[TrackItem] = None
    ytmusic_track: Optional[TrackItem] = None
    status: str  # 'EXACT_MATCH', 'MANUAL_LINK', 'UNMATCHED_SPOTIFY', 'UNMATCHED_YTM'
    duration_diff_sec: Optional[float] = None
    is_playing: bool = False


class SideBySideComparisonResponse(BaseModel):
    playlist_id: int
    playlist_name: str
    is_liked_mirror: bool
    sync_enabled: bool
    total_pairs: int
    matched_count: int
    unmatched_count: int
    pairs: List[SideBySideTrackPair]
