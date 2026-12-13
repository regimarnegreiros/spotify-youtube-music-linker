export interface UserSummary {
  id: number;
  spotify_user_id: string;
  email?: string | null;
  display_name: string;
  avatar_url?: string | null;
  role: 'admin' | 'member' | string;
  status: 'approved' | 'pending' | 'revoked' | string;
  auto_sync_enabled: boolean;
}

export interface PlatformStatus {
  authenticated: boolean;
  user?: UserSummary | null;
  spotify_connected: boolean;
  spotify_user?: string | null;
  ytmusic_connected: boolean;
  ytmusic_user?: string | null;
  auto_sync_interval: number;
}

export interface AdminUserItem {
  id: number;
  spotify_user_id: string;
  email?: string | null;
  display_name: string;
  avatar_url?: string | null;
  role: string;
  status: string;
  auto_sync_enabled: boolean;
  playlist_count: number;
  last_login_at?: string | null;
  created_at: string;
}

export interface AdminOverviewResponse {
  require_approval: boolean;
  users: AdminUserItem[];
}

export interface LinkedPlaylist {
  id: number;
  name: string;
  spotify_id: string;
  ytmusic_id: string;
  is_liked_mirror: boolean;
  sync_enabled: boolean;
  is_unlinked?: boolean;
  unlinked_reason?: string | null;
  spotify_track_count: number;
  ytmusic_track_count: number;
  last_synced_at?: string | null;
}

export interface TrackItem {
  id: string;
  title: string;
  artist: string;
  album?: string;
  duration_ms: number;
  duration_str: string;
  preview_url?: string | null;
  image_url?: string | null;
  external_url?: string | null;
}

export interface SideBySideTrackPair {
  pair_id: string;
  spotify_track?: TrackItem | null;
  ytmusic_track?: TrackItem | null;
  status: 'EXACT_MATCH' | 'MANUAL_LINK' | 'UNMATCHED_SPOTIFY' | 'UNMATCHED_YTM';
  duration_diff_sec?: number | null;
  is_playing?: boolean;
}

export interface SideBySideComparisonResponse {
  playlist_id: number;
  playlist_name: string;
  is_liked_mirror: boolean;
  sync_enabled: boolean;
  total_pairs: number;
  matched_count: number;
  unmatched_count: number;
  pairs: SideBySideTrackPair[];
}

export interface SyncLogItem {
  id?: number;
  level: 'INFO' | 'WARN' | 'ERROR' | 'SUCCESS';
  action: string;
  platform?: string | null;
  track_name?: string | null;
  message: string;
  created_at?: string;
  time?: string;
}

export interface AudioPlaybackState {
  source: 'spotify' | 'ytmusic' | null;
  trackId: string | null;
  title: string;
  artist: string;
  imageUrl?: string | null;
  isPlaying: boolean;
  duration_str?: string;
  audioUrl?: string | null; // Preview MP3 para Spotify
  videoId?: string | null;  // YouTube Video ID para embed
  externalUrl?: string | null;
  pair?: SideBySideTrackPair | null;
}

export interface SyncStepResponse {
  status: string;
  done: boolean;
  playlist_id?: number;
  name?: string;
  processed?: number;
  total?: number;
  added_sp?: number;
  added_ytm?: number;
  unmatched?: number;
  spotify_count?: number;
  ytmusic_count?: number;
  skip_sp_ids?: string[];
  skip_ytm_ids?: string[];
  reason?: string;
}

export interface SyncProgressState {
  playlistName: string;
  processed: number;
  total: number;
  addedSp: number;
  addedYtm: number;
  playlistIndex: number;
  playlistCount: number;
}
