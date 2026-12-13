<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import { api, ApiError } from './api/client';
  import Navbar from './components/Navbar.svelte';
  import ConnectionCards from './components/ConnectionCards.svelte';
  import PlaylistList from './components/PlaylistList.svelte';
  import SideBySideView from './components/SideBySideView.svelte';
  import DualAudioPlayer from './components/DualAudioPlayer.svelte';
  import ManualSearchModal from './components/ManualSearchModal.svelte';
  import SyncLogsModal from './components/SyncLogsModal.svelte';
  import DiscoverModal from './components/DiscoverModal.svelte';
  import LoadingScreen from './components/LoadingScreen.svelte';
  import LoginScreen from './components/LoginScreen.svelte';
  import AccessStatusScreen from './components/AccessStatusScreen.svelte';
  import AdminPage from './components/AdminPage.svelte';
  import type {
    PlatformStatus,
    LinkedPlaylist,
    SideBySideComparisonResponse,
    SideBySideTrackPair,
    TrackItem,
    AudioPlaybackState,
    SyncLogItem,
    SyncProgressState
  } from './types';

  // Roteamento leve (/ vs /admin)
  let currentPath = $state(typeof window !== 'undefined' ? window.location.pathname : '/');
  let oauthError = $state<string | null>(null);

  // Estados principais
  let status = $state<PlatformStatus | null>(null);
  let playlists = $state<LinkedPlaylist[]>([]);
  let selectedPlaylist = $state<LinkedPlaylist | null>(null);
  let comparisonData = $state<SideBySideComparisonResponse | null>(null);
  let isSyncing = $state(false);
  let syncProgress = $state<SyncProgressState | null>(null);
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
    videoId: null,
    externalUrl: null,
    pair: null
  });

  let logPollTimer: ReturnType<typeof setInterval> | null = null;

  function navigate(path: string) {
    if (typeof window === 'undefined') return;
    if (window.location.pathname !== path) {
      window.history.pushState({}, '', path);
    }
    currentPath = path;
  }

  function handlePopState() {
    currentPath = window.location.pathname;
  }

  onMount(() => {
    const params = new URLSearchParams(window.location.search);
    const errParam = params.get('auth_error');
    if (errParam) {
      oauthError = errParam;
    }
    if (params.has('auth') || params.has('auth_error')) {
      window.history.replaceState({}, '', window.location.pathname);
    }

    window.addEventListener('popstate', handlePopState);
    loadData(true);
  });

  onDestroy(() => {
    if (typeof window !== 'undefined') {
      window.removeEventListener('popstate', handlePopState);
    }
    stopLogPolling();
  });

  function stopLogPolling() {
    if (logPollTimer !== null) {
      clearInterval(logPollTimer);
      logPollTimer = null;
    }
  }

  async function pollRecentLogs() {
    try {
      const maxId = logsList.reduce((acc, item) => (item.id && item.id > acc ? item.id : acc), 0);
      const fresh = await api.getLogs(50, maxId > 0 ? maxId : undefined);
      if (fresh.length > 0) {
        if (maxId > 0) {
          const existingIds = new Set(logsList.map(l => l.id).filter(Boolean));
          const uniqueFresh = fresh.filter(l => !l.id || !existingIds.has(l.id));
          if (uniqueFresh.length > 0) {
            logsList = [...uniqueFresh, ...logsList].slice(0, 150);
          }
        } else {
          logsList = fresh;
        }
      }
    } catch {
      // Silencioso no polling periódico
    }
  }

  function startLogPolling() {
    if (logPollTimer !== null) return;
    logPollTimer = setInterval(() => {
      if (isSyncing || showLogsModal) {
        pollRecentLogs();
      } else {
        stopLogPolling();
      }
    }, 2500);
  }

  async function loadData(isInitial = false) {
    if (isInitial) {
      isInitialLoading = true;
      initialLoadError = null;
    }
    try {
      const s = await api.getStatus();
      status = s;
      initialLoadError = null;

      if (!s.authenticated || s.user?.status !== 'approved') {
        playlists = [];
        selectedPlaylist = null;
        comparisonData = null;
        stopLogPolling();
        return;
      }

      if (currentPath.startsWith('/admin') && s.user?.role !== 'admin') {
        navigate('/');
      }

      playlists = await api.getPlaylists();
    } catch (e: any) {
      console.error('Erro ao carregar dados iniciais', e);
      if (e instanceof ApiError && e.status === 401) {
        status = {
          authenticated: false,
          user: null,
          spotify_connected: false,
          ytmusic_connected: false,
          auto_sync_interval: 1440
        };
        playlists = [];
        stopLogPolling();
        return;
      }
      if (isInitial || status === null) {
        initialLoadError = e?.message || 'Não foi possível conectar ao servidor.';
      }
    } finally {
      if (isInitial) {
        isInitialLoading = false;
      }
    }
  }

  async function handleLogout() {
    try {
      await api.logout();
    } catch (e) {
      console.error('Erro ao sair', e);
    }
    stopLogPolling();
    selectedPlaylist = null;
    comparisonData = null;
    playlists = [];
    status = {
      authenticated: false,
      user: null,
      spotify_connected: false,
      ytmusic_connected: false,
      auto_sync_interval: 1440
    };
    navigate('/');
  }

  async function handleToggleAutoSync() {
    if (!status?.user) return;
    const nextVal = !status.user.auto_sync_enabled;
    try {
      const updatedUser = await api.updatePreferences(nextVal);
      status = { ...status, user: updatedUser };
    } catch (e: any) {
      alert(`Erro ao atualizar preferência: ${e.message}`);
    }
  }

  async function runBatchedPlaylistSync(
    playlist: LinkedPlaylist,
    force: boolean,
    playlistIndex: number,
    playlistCount: number
  ) {
    let skipSpIds: string[] = [];
    let skipYtmIds: string[] = [];
    let processed = 0;
    let total: number | null = null;
    let addedSp = 0;
    let addedYtm = 0;

    syncProgress = {
      playlistName: playlist.name,
      processed: 0,
      total: 0,
      addedSp: 0,
      addedYtm: 0,
      playlistIndex,
      playlistCount
    };

    while (true) {
      const stepRes = await api.syncPlaylistStep(playlist.id, {
        batch_size: 20,
        skip_sp_ids: skipSpIds,
        skip_ytm_ids: skipYtmIds,
        processed,
        total,
        force
      });

      addedSp += stepRes.added_sp || 0;
      addedYtm += stepRes.added_ytm || 0;
      processed = stepRes.processed ?? processed;
      total = stepRes.total ?? total ?? 0;
      skipSpIds = stepRes.skip_sp_ids || skipSpIds;
      skipYtmIds = stepRes.skip_ytm_ids || skipYtmIds;

      syncProgress = {
        playlistName: playlist.name,
        processed,
        total: total || 0,
        addedSp,
        addedYtm,
        playlistIndex,
        playlistCount
      };

      if (stepRes.done) {
        break;
      }
    }
  }

  async function handleSyncAll() {
    const activeList = playlists.filter(p => p.sync_enabled && !p.is_unlinked);
    isSyncing = true;
    startLogPolling();
    try {
      // Garantir espelhos atualizados carregando playlists primeiro se a lista estiver vazia
      const targets = activeList.length > 0 ? activeList : (await api.getPlaylists()).filter(p => p.sync_enabled && !p.is_unlinked);
      for (let i = 0; i < targets.length; i++) {
        await runBatchedPlaylistSync(targets[i], false, i + 1, targets.length);
      }
      await loadData();
      if (selectedPlaylist) {
        await handleSelectPlaylist(selectedPlaylist);
      }
    } catch (e: any) {
      alert(`Erro na sincronização: ${e.message}`);
    } finally {
      isSyncing = false;
      syncProgress = null;
      await pollRecentLogs();
      if (!showLogsModal) stopLogPolling();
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
    const target = playlists.find(p => p.id === id) || (selectedPlaylist?.id === id ? selectedPlaylist : null);
    isSyncing = true;
    startLogPolling();
    try {
      if (target) {
        await runBatchedPlaylistSync(target, true, 1, 1);
      } else {
        await api.syncPlaylist(id);
      }
      await loadData();
      if (selectedPlaylist && selectedPlaylist.id === id) {
        await handleSelectPlaylist(selectedPlaylist);
      }
    } catch (e: any) {
      alert(`Erro ao sincronizar: ${e.message}`);
    } finally {
      isSyncing = false;
      syncProgress = null;
      await pollRecentLogs();
      if (!showLogsModal) stopLogPolling();
    }
  }

  function handlePlayTrack(
    source: 'spotify' | 'ytmusic',
    track: TrackItem,
    pair?: SideBySideTrackPair | null
  ) {
    if (audioState.source === source && audioState.trackId === track.id) {
      if (source === 'spotify' && !track.preview_url) {
        handleCloseAudio();
      } else {
        audioState.isPlaying = !audioState.isPlaying;
      }
      return;
    }

    const matchingPair =
      pair ??
      (audioState.pair &&
      (audioState.pair.spotify_track?.id === track.id ||
        audioState.pair.ytmusic_track?.id === track.id)
        ? audioState.pair
        : null);

    audioState = {
      source,
      trackId: track.id,
      title: track.title,
      artist: track.artist,
      imageUrl: track.image_url,
      isPlaying: true,
      duration_str: track.duration_str,
      audioUrl: source === 'spotify' ? track.preview_url || null : null,
      videoId: source === 'ytmusic' ? track.id : null,
      externalUrl: track.external_url || null,
      pair: matchingPair
    };
  }

  function handleSwitchAudioSource(targetSource: 'spotify' | 'ytmusic') {
    const targetTrack =
      targetSource === 'spotify'
        ? audioState.pair?.spotify_track
        : audioState.pair?.ytmusic_track;
    if (targetTrack) {
      handlePlayTrack(targetSource, targetTrack, audioState.pair);
    }
  }

  function handleSetAudioPlaying(playing: boolean) {
    audioState.isPlaying = playing;
  }

  function handleToggleAudioPlayback() {
    audioState.isPlaying = !audioState.isPlaying;
  }

  function handleCloseAudio() {
    audioState = {
      source: null,
      trackId: null,
      title: '',
      artist: '',
      imageUrl: null,
      isPlaying: false,
      duration_str: '',
      audioUrl: null,
      videoId: null,
      externalUrl: null,
      pair: null
    };
  }

  async function handleOpenLogs() {
    try {
      const logs = await api.getLogs(50);
      logsList = logs;
    } catch {
      // Mantém logs existentes se falhar
    }
    showLogsModal = true;
    startLogPolling();
  }

  function handleCloseLogs() {
    showLogsModal = false;
    if (!isSyncing) stopLogPolling();
  }

  let syncPercent = $derived.by(() => {
    if (!syncProgress) return 0;
    if (syncProgress.total <= 0) return 100;
    return Math.min(100, Math.round((syncProgress.processed / syncProgress.total) * 100));
  });
</script>

{#if isInitialLoading || (initialLoadError && status === null)}
  <LoadingScreen error={initialLoadError} onRetry={() => loadData(true)} />
{:else if !status?.authenticated}
  <LoginScreen authError={oauthError} />
{:else if status.user && status.user.status !== 'approved'}
  <AccessStatusScreen
    user={status.user}
    onRefresh={() => loadData(true)}
    onLogout={handleLogout}
  />
{:else if currentPath.startsWith('/admin') && status.user?.role === 'admin'}
  <AdminPage
    currentUserId={status.user.id}
    onBack={() => navigate('/')}
  />
{:else}
  <div class="min-h-screen bg-zinc-950 flex flex-col text-zinc-100">
    <Navbar
      {status}
      {isSyncing}
      onSyncAll={handleSyncAll}
      onOpenLogs={handleOpenLogs}
      onOpenDiscover={() => { showDiscoverModal = true; }}
      onToggleAutoSync={handleToggleAutoSync}
      onOpenAdmin={status.user?.role === 'admin' ? () => navigate('/admin') : undefined}
      onLogout={handleLogout}
    />

    <main class="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-5 sm:py-8 pb-36">
      {#if syncProgress}
        <div class="mb-6 p-4 rounded-2xl bg-zinc-900 border border-emerald-500/30 shadow-lg space-y-2.5">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
            <div class="flex items-center gap-2 font-semibold text-white">
              <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
              <span>
                Sincronizando <strong>{syncProgress.playlistName}</strong>
                {#if syncProgress.playlistCount > 1}
                  ({syncProgress.playlistIndex} de {syncProgress.playlistCount})
                {/if}
              </span>
            </div>
            <div class="text-zinc-400 font-mono">
              {#if syncProgress.total > 0}
                {syncProgress.processed} / {syncProgress.total} faixas ({syncPercent}%)
              {:else}
                Verificando alterações e atualizando snapshots...
              {/if}
            </div>
          </div>

          <div class="w-full h-2 rounded-full bg-zinc-950 border border-zinc-800 overflow-hidden">
            <div
              class="h-full bg-gradient-to-r from-emerald-500 to-teal-400 transition-all duration-300"
              style="width: {syncProgress.total > 0 ? syncPercent : 100}%"
            ></div>
          </div>

          {#if syncProgress.addedSp > 0 || syncProgress.addedYtm > 0}
            <div class="text-[11px] text-zinc-400">
              Adicionadas até agora: <span class="text-emerald-400 font-medium">{syncProgress.addedSp} no Spotify</span> · <span class="text-red-400 font-medium">{syncProgress.addedYtm} no YouTube Music</span>
            </div>
          {/if}
        </div>
      {/if}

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
      onSwitchSource={handleSwitchAudioSource}
      onPlayingStateChange={handleSetAudioPlaying}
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
        onClose={handleCloseLogs}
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
