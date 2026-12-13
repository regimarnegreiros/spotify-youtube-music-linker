<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { api } from './api/client';
  import Navbar from './components/Navbar.svelte';
  import ConnectionCards from './components/ConnectionCards.svelte';
  import PlaylistList from './components/PlaylistList.svelte';
  import SideBySideView from './components/SideBySideView.svelte';
  import DualAudioPlayer from './components/DualAudioPlayer.svelte';
  import ManualSearchModal from './components/ManualSearchModal.svelte';
  import SyncLogsModal from './components/SyncLogsModal.svelte';
  import DiscoverModal from './components/DiscoverModal.svelte';
  import LoadingScreen from './components/LoadingScreen.svelte';
  import type {
    PlatformStatus,
    LinkedPlaylist,
    SideBySideComparisonResponse,
    SideBySideTrackPair,
    TrackItem,
    AudioPlaybackState,
    SyncLogItem
  } from './types';

  // Estados principais
  let status = $state<PlatformStatus | null>(null);
  let playlists = $state<LinkedPlaylist[]>([]);
  let selectedPlaylist = $state<LinkedPlaylist | null>(null);
  let comparisonData = $state<SideBySideComparisonResponse | null>(null);
  let isSyncing = $state(false);
  let isInitialLoading = $state(true);
  let initialLoadError = $state<string | null>(null);

  // Modais
  let showLogsModal = $state(false);
  let showDiscoverModal = $state(false);
  let manualSearchPair = $state<SideBySideTrackPair | null>(null);
  let manualSearchTarget = $state<'ytmusic' | 'spotify'>('ytmusic');
  let logsList = $state<SyncLogItem[]>([]);

  // Reprodutor de Áudio Unificado
  let audioState = $state<AudioPlaybackState>({
    source: null,
    trackId: null,
    title: '',
    artist: '',
    imageUrl: null,
    isPlaying: false,
    duration_str: '',
    audioUrl: null,
    videoId: null
  });

  let eventSource: EventSource | null = null;

  onMount(() => {
    loadData(true);
    setupEventSource();
  });

  onDestroy(() => {
    if (eventSource) eventSource.close();
  });

  async function loadData(isInitial = false) {
    if (isInitial) {
      isInitialLoading = true;
      initialLoadError = null;
    }
    try {
      const [s, p] = await Promise.all([api.getStatus(), api.getPlaylists()]);
      status = s;
      playlists = p;
      initialLoadError = null;
    } catch (e: any) {
      console.error('Erro ao carregar dados iniciais', e);
      if (isInitial || status === null) {
        initialLoadError = e?.message || 'Não foi possível conectar ao servidor.';
      }
    } finally {
      if (isInitial) {
        isInitialLoading = false;
      }
    }
  }

  function setupEventSource() {
    eventSource = new EventSource('/api/sync/events');
    eventSource.addEventListener('sync_log', (e: any) => {
      try {
        const logData = JSON.parse(e.data);
        logsList = [logData, ...logsList.slice(0, 99)];
      } catch (err) {
        console.error('Erro ao parsear evento SSE', err);
      }
    });
  }

  async function handleSyncAll() {
    isSyncing = true;
    try {
      await api.syncAll();
      await loadData();
      if (selectedPlaylist) {
        await handleSelectPlaylist(selectedPlaylist);
      }
    } catch (e: any) {
      alert(`Erro na sincronização: ${e.message}`);
    } finally {
      isSyncing = false;
    }
  }

  async function handleTogglePlaylist(id: number, enabled: boolean) {
    try {
      const updated = await api.togglePlaylist(id, enabled);
      playlists = playlists.map(p => p.id === id ? updated : p);
      if (selectedPlaylist && selectedPlaylist.id === id) {
        selectedPlaylist.sync_enabled = updated.sync_enabled;
      }
    } catch (e: any) {
      alert(`Erro ao alterar status: ${e.message}`);
    }
  }

  async function handleUnlinkPlaylist(id: number, name: string) {
    if (!confirm(`Deseja realmente desvincular a playlist "${name}"?\n\nIsso apenas interrompe a sincronização entre as contas. As playlists e músicas em ambas as plataformas permanecerão intactas.`)) return;
    try {
      await api.unlinkPlaylist(id);
      await loadData();
      if (selectedPlaylist && selectedPlaylist.id === id) {
        selectedPlaylist = null;
      }
    } catch (e: any) {
      alert(`Erro ao desvincular playlist: ${e.message}`);
    }
  }

  async function handleRelinkPlaylist(p: LinkedPlaylist) {
    const isMissingYTM = p.unlinked_reason?.toLowerCase().includes('youtube');
    const isMissingSP = p.unlinked_reason?.toLowerCase().includes('spotify');

    let msg = `A playlist "${p.name}" está desvinculada (${p.unlinked_reason || 'excluída em uma das plataformas'}).\n\n`;
    if (isMissingYTM) {
      msg += `Deseja recriar o espelho automaticamente no YouTube Music para reativar o vínculo?`;
    } else if (isMissingSP) {
      msg += `Deseja recriar a playlist automaticamente no Spotify para reativar o vínculo?`;
    } else {
      showDiscoverModal = true;
      return;
    }

    if (!confirm(msg)) return;

    try {
      if (isMissingYTM) {
        await api.linkPlaylistPair({
          name: p.name,
          spotify_id: p.spotify_id,
          create_on_ytm: true
        });
      } else if (isMissingSP) {
        await api.linkPlaylistPair({
          name: p.name,
          ytmusic_id: p.ytmusic_id,
          create_on_sp: true
        });
      }
      await loadData();
    } catch (e: any) {
      alert(`Erro ao re-vincular playlist: ${e.message}`);
    }
  }

  async function handleSelectPlaylist(p: LinkedPlaylist) {
    selectedPlaylist = p;
    comparisonData = null;
    try {
      comparisonData = await api.getPlaylistComparison(p.id);
    } catch (e: any) {
      alert(`Erro ao carregar comparador: ${e.message}`);
    }
  }

  async function handleSyncIndividual(id: number) {
    isSyncing = true;
    try {
      await api.syncPlaylist(id);
      await loadData();
      if (selectedPlaylist && selectedPlaylist.id === id) {
        await handleSelectPlaylist(selectedPlaylist);
      }
    } catch (e: any) {
      alert(`Erro ao sincronizar: ${e.message}`);
    } finally {
      isSyncing = false;
    }
  }

  function handlePlayTrack(source: 'spotify' | 'ytmusic', track: TrackItem) {
    if (audioState.isPlaying && audioState.source === source && audioState.trackId === track.id) {
      // Pausar
      audioState.isPlaying = false;
      return;
    }

    if (source === 'spotify') {
      if (!track.preview_url) {
        // Se a faixa do Spotify não tiver preview de 30s disponível na API, abrir link direto
        if (track.external_url) {
          window.open(track.external_url, '_blank');
          return;
        }
      }
      audioState = {
        source: 'spotify',
        trackId: track.id,
        title: track.title,
        artist: track.artist,
        imageUrl: track.image_url,
        isPlaying: true,
        duration_str: track.duration_str,
        audioUrl: track.preview_url,
        videoId: null
      };
    } else {
      audioState = {
        source: 'ytmusic',
        trackId: track.id,
        title: track.title,
        artist: track.artist,
        imageUrl: track.image_url,
        isPlaying: true,
        duration_str: track.duration_str,
        audioUrl: null,
        videoId: track.id
      };
    }
  }

  function handleToggleAudioPlayback() {
    audioState.isPlaying = !audioState.isPlaying;
  }

  function handleCloseAudio() {
    audioState.isPlaying = false;
    audioState.trackId = null;
  }

  async function handleOpenLogs() {
    try {
      const logs = await api.getLogs(50);
      logsList = logs;
      showLogsModal = true;
    } catch (e) {
      showLogsModal = true;
    }
  }
</script>

{#if isInitialLoading || (initialLoadError && status === null)}
  <LoadingScreen error={initialLoadError} onRetry={() => loadData(true)} />
{:else}
  <div class="min-h-screen bg-zinc-950 flex flex-col text-zinc-100">
    <Navbar
      {status}
      {isSyncing}
      onSyncAll={handleSyncAll}
      onOpenLogs={handleOpenLogs}
      onOpenDiscover={() => { showDiscoverModal = true; }}
    />

    <main class="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-5 sm:py-8 pb-28">
      {#if !selectedPlaylist}
        <!-- Visão 1: Painel Geral com Conexões e Playlists -->
        <ConnectionCards {status} onStatusChange={() => loadData()} />

        <PlaylistList
          {playlists}
          onToggle={handleTogglePlaylist}
          onSyncIndividual={handleSyncIndividual}
          onSelectPlaylist={handleSelectPlaylist}
          onUnlink={handleUnlinkPlaylist}
          onRelink={handleRelinkPlaylist}
        />
      {:else}
        <!-- Visão 2: Comparador Lado a Lado -->
        <SideBySideView
          playlist={selectedPlaylist}
          comparison={comparisonData}
          {audioState}
          onBack={() => { selectedPlaylist = null; comparisonData = null; }}
          onPlayTrack={handlePlayTrack}
          onOpenManualSearch={(pair, target) => {
            manualSearchPair = pair;
            manualSearchTarget = target;
          }}
          onSyncCurrent={() => handleSyncIndividual(selectedPlaylist!.id)}
        />
      {/if}
    </main>

    <!-- Player de Áudio Flutuante Coordenado -->
    <DualAudioPlayer
      {audioState}
      onTogglePlay={handleToggleAudioPlayback}
      onClose={handleCloseAudio}
    />

    <!-- Modais -->
    {#if manualSearchPair && selectedPlaylist}
      <ManualSearchModal
        pair={manualSearchPair}
        targetPlatform={manualSearchTarget}
        playlistId={selectedPlaylist.id}
        onClose={() => { manualSearchPair = null; }}
        onLinkedSuccess={() => {
          if (selectedPlaylist) handleSelectPlaylist(selectedPlaylist);
        }}
      />
    {/if}

    {#if showLogsModal}
      <SyncLogsModal
        logs={logsList}
        onClose={() => { showLogsModal = false; }}
        onRefresh={handleOpenLogs}
      />
    {/if}

    {#if showDiscoverModal}
      <DiscoverModal
        onClose={() => { showDiscoverModal = false; }}
        onLinkedSuccess={() => loadData()}
      />
    {/if}
  </div>
{/if}
