import type {
  AdminOverviewResponse,
  LinkedPlaylist,
  PlatformStatus,
  SideBySideComparisonResponse,
  SyncLogItem,
  SyncStepResponse,
  TrackItem,
  UserSummary
} from '../types';

const API_BASE = '/api';

export class ApiError extends Error {
  status: number;
  detail?: string;

  constructor(message: string, status: number, detail?: string) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}, fallbackMsg = 'Erro na requisição'): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: 'no-store',
    credentials: 'include'
  });

  if (!res.ok) {
    let detail: string | undefined;
    try {
      const data = await res.json();
      detail = data?.detail;
    } catch {
      // Ignora corpo não JSON
    }
    throw new ApiError(detail || fallbackMsg, res.status, detail);
  }

  return res.json() as Promise<T>;
}

export const api = {
  // Auth & Sessão
  async getStatus(): Promise<PlatformStatus> {
    return apiFetch<PlatformStatus>('/auth/status', {}, 'Falha ao obter status das plataformas');
  },

  async getSpotifyLoginUrl(): Promise<string> {
    const data = await apiFetch<{ auth_url: string }>('/auth/spotify/login', {}, 'Falha ao iniciar login Spotify');
    return data.auth_url;
  },

  async logout(): Promise<{ status: string }> {
    return apiFetch<{ status: string }>('/auth/logout', { method: 'POST' }, 'Falha ao encerrar sessão');
  },

  async updatePreferences(autoSyncEnabled: boolean): Promise<UserSummary> {
    return apiFetch<UserSummary>(
      '/auth/preferences',
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ auto_sync_enabled: autoSyncEnabled })
      },
      'Falha ao atualizar preferências'
    );
  },

  // Admin (/admin)
  async getAdminOverview(): Promise<AdminOverviewResponse> {
    return apiFetch<AdminOverviewResponse>('/admin/overview', {}, 'Falha ao carregar painel administrativo');
  },

  async updateAdminSettings(requireApproval: boolean): Promise<{ status: string; require_approval: boolean }> {
    return apiFetch<{ status: string; require_approval: boolean }>(
      '/admin/settings',
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ require_approval: requireApproval })
      },
      'Falha ao atualizar modo de acesso'
    );
  },

  async updateAdminUserStatus(userId: number, status: 'approved' | 'revoked'): Promise<{ status: string }> {
    return apiFetch<{ status: string }>(
      `/admin/users/${userId}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status })
      },
      'Falha ao atualizar status do usuário'
    );
  },

  // YouTube Music Auth
  async startYTMDeviceFlow() {
    return apiFetch<any>('/auth/ytmusic/device-flow/start', { method: 'POST' }, 'Falha ao iniciar device flow');
  },

  async pollYTMDeviceFlow(deviceCode: string) {
    return apiFetch<any>(
      '/auth/ytmusic/device-flow/poll',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_code: deviceCode })
      },
      'Falha ao consultar autorização do YouTube Music'
    );
  },

  async saveYTMHeaders(headersRaw: string) {
    return apiFetch<any>(
      '/auth/ytmusic/headers',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ headers_raw: headersRaw })
      },
      'Falha ao salvar cabeçalhos'
    );
  },

  // Playlists
  async getPlaylists(): Promise<LinkedPlaylist[]> {
    return apiFetch<LinkedPlaylist[]>('/playlists', {}, 'Falha ao obter playlists');
  },

  async togglePlaylist(id: number, syncEnabled: boolean): Promise<LinkedPlaylist> {
    return apiFetch<LinkedPlaylist>(
      `/playlists/${id}/toggle`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sync_enabled: syncEnabled })
      },
      'Falha ao alterar status da playlist'
    );
  },

  async unlinkPlaylist(id: number): Promise<{ status: string; message: string }> {
    return apiFetch<{ status: string; message: string }>(
      `/playlists/${id}`,
      { method: 'DELETE' },
      'Falha ao desvincular playlist'
    );
  },

  async getPlaylistComparison(id: number): Promise<SideBySideComparisonResponse> {
    return apiFetch<SideBySideComparisonResponse>(`/playlists/${id}/compare`, {}, 'Falha ao carregar comparador');
  },

  async discoverPlaylists() {
    return apiFetch<any>('/playlists/discover', { method: 'POST' }, 'Falha ao descobrir playlists');
  },

  async linkPlaylistPair(payload: {
    name: string;
    spotify_id?: string;
    ytmusic_id?: string;
    create_on_ytm?: boolean;
    create_on_sp?: boolean;
  }): Promise<LinkedPlaylist> {
    return apiFetch<LinkedPlaylist>(
      '/playlists/link-pair',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      },
      'Falha ao vincular par de playlists'
    );
  },

  // Tracks & Search
  async searchTracks(query: string, targetPlatform: 'ytmusic' | 'spotify'): Promise<TrackItem[]> {
    const params = new URLSearchParams({ query, target_platform: targetPlatform, limit: '10' });
    const data = await apiFetch<{ items?: TrackItem[] }>(`/tracks/search?${params.toString()}`, {}, 'Falha na busca de faixas');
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
    return apiFetch<any>(
      '/tracks/manual-link',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      },
      'Falha ao vincular faixa manualmente'
    );
  },

  // Sync
  async syncAll(): Promise<{ status: string; results: any[] }> {
    return apiFetch<{ status: string; results: any[] }>('/sync/all', { method: 'POST' }, 'Falha ao iniciar sincronização geral');
  },

  async syncPlaylist(id: number): Promise<{ status: string; result: any }> {
    return apiFetch<{ status: string; result: any }>(`/sync/playlist/${id}`, { method: 'POST' }, 'Falha ao sincronizar playlist');
  },

  async syncPlaylistStep(
    id: number,
    payload: {
      batch_size?: number;
      skip_sp_ids?: string[];
      skip_ytm_ids?: string[];
      processed?: number;
      total?: number | null;
      force?: boolean;
    }
  ): Promise<SyncStepResponse> {
    return apiFetch<SyncStepResponse>(
      `/sync/playlist/${id}/step`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      },
      'Falha ao sincronizar lote da playlist'
    );
  },

  async getLogs(limit: number = 50, sinceId?: number): Promise<SyncLogItem[]> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (sinceId !== undefined && sinceId > 0) {
      params.set('since_id', String(sinceId));
    }
    return apiFetch<SyncLogItem[]>(`/sync/logs?${params.toString()}`, {}, 'Falha ao carregar logs');
  }
};
