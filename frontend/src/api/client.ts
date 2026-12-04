import type {
  PlatformStatus,
  LinkedPlaylist,
  SideBySideComparisonResponse,
  SyncLogItem,
  TrackItem
} from '../types';

const API_BASE = '/api';

export const api = {
  // Auth
  async getStatus(): Promise<PlatformStatus> {
    const res = await fetch(`${API_BASE}/auth/status`);
    if (!res.ok) throw new Error('Falha ao obter status das plataformas');
    return res.json();
  },

  async getSpotifyLoginUrl(): Promise<string> {
    const res = await fetch(`${API_BASE}/auth/spotify/login`);
    const data = await res.json();
    return data.auth_url;
  },

  async startYTMDeviceFlow() {
    const res = await fetch(`${API_BASE}/auth/ytmusic/device-flow/start`, { method: 'POST' });
    if (!res.ok) throw new Error('Falha ao iniciar device flow');
    return res.json();
  },

  async pollYTMDeviceFlow(deviceCode: string) {
    const res = await fetch(`${API_BASE}/auth/ytmusic/device-flow/poll`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_code: deviceCode })
    });
    return res.json();
  },

  async saveYTMHeaders(headersRaw: string) {
    const res = await fetch(`${API_BASE}/auth/ytmusic/headers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ headers_raw: headersRaw })
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || 'Falha ao salvar cabeçalhos');
    }
    return res.json();
  },

  // Playlists
  async getPlaylists(): Promise<LinkedPlaylist[]> {
    const res = await fetch(`${API_BASE}/playlists`);
    if (!res.ok) throw new Error('Falha ao obter playlists');
    return res.json();
  },

  async togglePlaylist(id: number, syncEnabled: boolean): Promise<LinkedPlaylist> {
    const res = await fetch(`${API_BASE}/playlists/${id}/toggle`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sync_enabled: syncEnabled })
    });
    if (!res.ok) throw new Error('Falha ao alterar status da playlist');
    return res.json();
  },

  async unlinkPlaylist(id: number): Promise<{ status: string; message: string }> {
    const res = await fetch(`${API_BASE}/playlists/${id}`, {
      method: 'DELETE'
    });
    if (!res.ok) throw new Error('Falha ao desvincular playlist');
    return res.json();
  },

  async getPlaylistComparison(id: number): Promise<SideBySideComparisonResponse> {
    const res = await fetch(`${API_BASE}/playlists/${id}/compare`);
    if (!res.ok) throw new Error('Falha ao carregar comparador');
    return res.json();
  },

  async discoverPlaylists() {
    const res = await fetch(`${API_BASE}/playlists/discover`, { method: 'POST' });
    if (!res.ok) throw new Error('Falha ao descobrir playlists');
    return res.json();
  },

  async linkPlaylistPair(payload: {
    name: string;
    spotify_id?: string;
    ytmusic_id?: string;
    create_on_ytm?: boolean;
    create_on_sp?: boolean;
  }): Promise<LinkedPlaylist> {
    const res = await fetch(`${API_BASE}/playlists/link-pair`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error('Falha ao vincular par de playlists');
    return res.json();
  },

  // Tracks & Search
  async searchTracks(query: string, targetPlatform: 'ytmusic' | 'spotify'): Promise<TrackItem[]> {
    const params = new URLSearchParams({ query, target_platform: targetPlatform, limit: '10' });
    const res = await fetch(`${API_BASE}/tracks/search?${params.toString()}`);
    if (!res.ok) throw new Error('Falha na busca de faixas');
    const data = await res.json();
    return data.items || [];
  },

  async manualLinkTrack(payload: {
    linked_playlist_id: number;
    spotify_track_id: string;
    ytmusic_video_id: string;
    spotify_title?: string;
    spotify_artist?: string;
    ytmusic_title?: string;
    ytmusic_artist?: string;
  }) {
    const res = await fetch(`${API_BASE}/tracks/manual-link`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error('Falha ao vincular faixa manualmente');
    return res.json();
  },

  // Sync
  async syncAll(): Promise<{ status: string; results: any[] }> {
    const res = await fetch(`${API_BASE}/sync/all`, { method: 'POST' });
    if (!res.ok) throw new Error('Falha ao iniciar sincronização geral');
    return res.json();
  },

  async syncPlaylist(id: number): Promise<{ status: string; result: any }> {
    const res = await fetch(`${API_BASE}/sync/playlist/${id}`, { method: 'POST' });
    if (!res.ok) throw new Error('Falha ao sincronizar playlist');
    return res.json();
  },

  async getLogs(limit: number = 50): Promise<SyncLogItem[]> {
    const res = await fetch(`${API_BASE}/sync/logs?limit=${limit}`);
    if (!res.ok) throw new Error('Falha ao carregar logs');
    return res.json();
  }
};
