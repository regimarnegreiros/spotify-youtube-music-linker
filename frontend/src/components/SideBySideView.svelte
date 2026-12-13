<script lang="ts">
  import { ArrowLeft, Play, Pause, ExternalLink, Search, CheckCircle2, AlertTriangle, Link2, RefreshCw } from 'lucide-svelte';
  import type {
    LinkedPlaylist,
    SideBySideComparisonResponse,
    SideBySideTrackPair,
    TrackItem,
    AudioPlaybackState
  } from '../types';

  interface Props {
    playlist: LinkedPlaylist;
    comparison: SideBySideComparisonResponse | null;
    audioState: AudioPlaybackState;
    onBack: () => void;
    onPlayTrack: (source: 'spotify' | 'ytmusic', track: TrackItem, pair?: SideBySideTrackPair) => void;
    onOpenManualSearch: (pair: SideBySideTrackPair, targetPlatform: 'ytmusic' | 'spotify') => void;
    onSyncCurrent: () => void;
  }

  let {
    playlist,
    comparison,
    audioState,
    onBack,
    onPlayTrack,
    onOpenManualSearch,
    onSyncCurrent
  }: Props = $props();

  let filter = $state<'all' | 'matched' | 'unmatched'>('all');
  let searchFilter = $state('');

  let filteredPairs = $derived.by(() => {
    if (!comparison || !comparison.pairs) return [];
    return comparison.pairs.filter(pair => {
      // 1. Filtro de status
      if (filter === 'matched' && !(pair.status === 'EXACT_MATCH' || pair.status === 'MANUAL_LINK')) {
        return false;
      }
      if (filter === 'unmatched' && (pair.status === 'EXACT_MATCH' || pair.status === 'MANUAL_LINK')) {
        return false;
      }

      // 2. Filtro de texto de busca
      if (searchFilter.trim()) {
        const q = searchFilter.toLowerCase();
        const spTitle = pair.spotify_track?.title.toLowerCase() || '';
        const spArtist = pair.spotify_track?.artist.toLowerCase() || '';
        const ytmTitle = pair.ytmusic_track?.title.toLowerCase() || '';
        const ytmArtist = pair.ytmusic_track?.artist.toLowerCase() || '';
        return spTitle.includes(q) || spArtist.includes(q) || ytmTitle.includes(q) || ytmArtist.includes(q);
      }

      return true;
    });
  });

  function isTrackLoaded(source: 'spotify' | 'ytmusic', trackId: string) {
    return audioState.source === source && audioState.trackId === trackId;
  }

  function isCurrentlyPlaying(source: 'spotify' | 'ytmusic', trackId: string) {
    return audioState.isPlaying && isTrackLoaded(source, trackId);
  }

  function isRowActive(pair: SideBySideTrackPair) {
    return Boolean(
      (pair.spotify_track && isTrackLoaded('spotify', pair.spotify_track.id)) ||
        (pair.ytmusic_track && isTrackLoaded('ytmusic', pair.ytmusic_track.id))
    );
  }
</script>

<div class="space-y-6">
  <!-- Barra Superior do Comparador -->
  <div class="p-5 rounded-2xl bg-zinc-900 border border-zinc-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
    <div class="flex items-center gap-3">
      <button
        onclick={onBack}
        class="p-2 text-zinc-400 hover:text-white bg-zinc-800 hover:bg-zinc-700 rounded-xl border border-zinc-700 transition cursor-pointer"
        title="Voltar para a lista de playlists"
      >
        <ArrowLeft class="w-4 h-4" />
      </button>

      <div>
        <h2 class="text-lg font-bold text-white flex items-center gap-2">
          {playlist.name}
          {#if playlist.is_liked_mirror}
            <span class="text-xs px-2 py-0.5 rounded-full bg-red-500/10 text-red-400 border border-red-500/30">
              Espelho de Curtidas
            </span>
          {/if}
        </h2>
        <p class="text-xs text-zinc-400">
          Comparação lado a lado: escute e verifique a correspondência exata de cada faixa.
        </p>
      </div>
    </div>

    <!-- Ações e Sincronização Pontual -->
    <div class="flex items-center gap-3">
      <button
        onclick={onSyncCurrent}
        class="flex items-center gap-2 px-3.5 py-2 text-xs font-semibold text-white bg-zinc-800 hover:bg-zinc-700 rounded-xl border border-zinc-700 transition cursor-pointer"
      >
        <RefreshCw class="w-3.5 h-3.5 text-emerald-400" />
        <span>Sincronizar Esta Playlist</span>
      </button>
    </div>
  </div>

  <!-- Barra de Filtros e Busca -->
  <div class="flex flex-col md:flex-row items-stretch md:items-center justify-between gap-3">
    <!-- Abas de Filtro -->
    <div class="flex flex-wrap sm:flex-nowrap rounded-xl bg-zinc-900 border border-zinc-800 p-1 gap-1">
      <button
        onclick={() => { filter = 'all'; }}
        class="px-3 py-1.5 text-xs font-medium rounded-lg transition whitespace-nowrap {filter === 'all' ? 'bg-zinc-800 text-white shadow' : 'text-zinc-400 hover:text-white'}"
      >
        Todas ({comparison?.total_pairs || 0})
      </button>
      <button
        onclick={() => { filter = 'matched'; }}
        class="px-3 py-1.5 text-xs font-medium rounded-lg transition whitespace-nowrap {filter === 'matched' ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' : 'text-zinc-400 hover:text-white'}"
      >
        Correspondências Exatas ({comparison?.matched_count || 0})
      </button>
      <button
        onclick={() => { filter = 'unmatched'; }}
        class="px-3 py-1.5 text-xs font-medium rounded-lg transition whitespace-nowrap {filter === 'unmatched' ? 'bg-red-500/10 text-red-400 border border-red-500/20' : 'text-zinc-400 hover:text-white'}"
      >
        Não Encontradas ({comparison?.unmatched_count || 0})
      </button>
    </div>

    <!-- Campo de Busca -->
    <div class="relative w-full md:w-72">
      <Search class="w-4 h-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
      <input
        type="text"
        bind:value={searchFilter}
        placeholder="Filtrar faixas por título ou artista..."
        class="w-full bg-zinc-900 border border-zinc-800 rounded-xl pl-9 pr-3 py-1.5 text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-emerald-500 transition"
      />
    </div>
  </div>

  <!-- Tabela Comparativa Lado a Lado -->
  <div class="rounded-2xl bg-zinc-900 border border-zinc-800 overflow-x-auto shadow-sm">
    <div class="min-w-[760px]">
      <!-- Cabeçalho da Tabela -->
      <div class="grid grid-cols-12 bg-zinc-950/80 border-b border-zinc-800 text-[11px] font-semibold uppercase tracking-wider text-zinc-400 py-3 px-4">
      <div class="col-span-5 flex items-center gap-2 text-emerald-400">
        <svg class="w-4 h-4" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 0C5.4 0 0 5.4 0 12s5.4 12 12 12 12-5.4 12-12S18.66 0 12 0zm5.521 17.34c-.24.359-.66.48-1.021.24-2.82-1.74-6.36-2.101-10.561-1.141-.418.122-.779-.179-.899-.539-.12-.421.18-.78.54-.9 4.56-1.021 8.52-.6 11.64 1.32.42.18.479.659.301 1.02zm1.44-3.3c-.301.42-.841.6-1.262.3-3.239-1.98-8.159-2.58-11.939-1.38-.479.12-1.02-.12-1.14-.6-.12-.48.12-1.021.6-1.141C9.6 9.9 15 10.561 18.72 12.84c.361.181.54.78.241 1.2zm.12-3.36C15.24 8.4 8.82 8.16 5.16 9.301c-.6.179-1.2-.181-1.38-.721-.18-.601.18-1.2.72-1.381 4.26-1.26 11.28-1.02 15.721 1.621.539.3.719 1.02.419 1.56-.299.421-1.02.599-1.559.3z"/>
        </svg>
        <span>Faixa no Spotify</span>
      </div>

      <div class="col-span-2 text-center text-zinc-300">
        <span>Status &amp; &Delta;t</span>
      </div>

      <div class="col-span-5 flex items-center justify-end gap-2 text-red-400">
        <span>Faixa no YouTube Music</span>
        <svg class="w-4 h-4" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 0C5.376 0 0 5.376 0 12s5.376 12 12 12 12-5.376 12-12S18.624 0 12 0zm0 19.104c-3.924 0-7.104-3.18-7.104-7.104S8.076 4.896 12 4.896s7.104 3.18 7.104 7.104-3.18 7.104-7.104 7.104zm0-11.856c-2.624 0-4.752 2.128-4.752 4.752S9.376 16.752 12 16.752s4.752-2.128 4.752-4.752S14.624 7.248 12 7.248zm-1.188 6.536V10.22l3.168 1.782-3.168 1.782z"/>
        </svg>
      </div>
    </div>

    <!-- Linhas da Tabela -->
    <div class="divide-y divide-zinc-800/60">
      {#if !comparison}
        <div class="p-16 text-center space-y-3">
          <RefreshCw class="w-8 h-8 text-emerald-400 animate-spin mx-auto" />
          <p class="text-sm font-medium text-white">Carregando comparador...</p>
          <p class="text-xs text-zinc-500">Buscando faixas e correspondências lado a lado.</p>
        </div>
      {:else}
        {#each filteredPairs as pair (pair.pair_id)}
        <div class="grid grid-cols-12 items-center py-3.5 px-4 transition {isRowActive(pair) ? 'bg-zinc-800/45 ring-1 ring-inset ring-zinc-700/70' : 'hover:bg-zinc-800/30'}">
          <!-- Coluna 1: Spotify -->
          <div class="col-span-5 pr-3">
            {#if pair.spotify_track}
              <div class="flex items-center gap-3">
                <!-- Capa e Botão de Play -->
                <div class="relative w-11 h-11 rounded-lg overflow-hidden shrink-0 group/cover bg-zinc-800 {isTrackLoaded('spotify', pair.spotify_track.id) ? 'ring-2 ring-emerald-500' : ''}">
                  <img
                    src={pair.spotify_track.image_url || 'https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?w=100&q=80'}
                    alt={pair.spotify_track.title}
                    class="w-full h-full object-cover"
                  />
                  <!-- Botão Play Overlay -->
                  <button
                    type="button"
                    onclick={() => onPlayTrack('spotify', pair.spotify_track!, pair)}
                    class="absolute inset-0 bg-black/55 backdrop-blur-[1px] flex items-center justify-center opacity-0 group-hover/cover:opacity-100 transition cursor-pointer {isTrackLoaded('spotify', pair.spotify_track.id) ? '!opacity-100 !bg-emerald-600/85 text-white' : 'text-white'}"
                    title={pair.spotify_track.preview_url ? 'Ouvir prévia no Spotify' : 'Ouvir no player Spotify'}
                  >
                    {#if isCurrentlyPlaying('spotify', pair.spotify_track.id)}
                      <Pause class="w-5 h-5 fill-current" />
                    {:else}
                      <Play class="w-5 h-5 fill-current ml-0.5" />
                    {/if}
                  </button>
                </div>

                <!-- Detalhes da Faixa -->
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-1.5">
                    <span class="text-xs font-medium text-white truncate block">{pair.spotify_track.title}</span>
                    {#if pair.spotify_track.external_url}
                      <a href={pair.spotify_track.external_url} target="_blank" class="text-zinc-500 hover:text-zinc-300">
                        <ExternalLink class="w-3 h-3" />
                      </a>
                    {/if}
                  </div>
                  <span class="text-[11px] text-zinc-400 truncate block">{pair.spotify_track.artist}</span>
                  <span class="text-[10px] text-zinc-500 font-mono">{pair.spotify_track.duration_str}</span>
                </div>
              </div>
            {:else}
              <!-- Faltando no Spotify -->
              <div class="p-2.5 rounded-xl border border-dashed border-red-500/30 bg-red-500/5 flex items-center justify-between">
                <span class="text-[11px] text-red-400 font-medium">Não encontrada no Spotify</span>
                <button
                  onclick={() => onOpenManualSearch(pair, 'spotify')}
                  class="px-2.5 py-1 text-[11px] font-semibold text-white bg-emerald-600 hover:bg-emerald-500 rounded-lg transition flex items-center gap-1 cursor-pointer"
                >
                  <Search class="w-3 h-3" />
                  <span>Buscar e Vincular</span>
                </button>
              </div>
            {/if}
          </div>

          <!-- Coluna 2: Status & Delta de Tempo -->
          <div class="col-span-2 text-center px-2">
            {#if pair.status === 'EXACT_MATCH'}
              <div class="inline-flex flex-col items-center">
                <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                  <CheckCircle2 class="w-3 h-3" />
                  Exata
                </span>
                {#if pair.duration_diff_sec !== null && pair.duration_diff_sec !== undefined}
                  <span class="text-[10px] text-zinc-400 font-mono mt-0.5">
                    &Delta;t: {pair.duration_diff_sec.toFixed(1)}s
                  </span>
                {/if}
              </div>
            {:else if pair.status === 'MANUAL_LINK'}
              <div class="inline-flex flex-col items-center">
                <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-purple-500/10 text-purple-400 border border-purple-500/30">
                  <Link2 class="w-3 h-3" />
                  Manual
                </span>
                {#if pair.duration_diff_sec !== null && pair.duration_diff_sec !== undefined}
                  <span class="text-[10px] text-zinc-400 font-mono mt-0.5">
                    &Delta;t: {pair.duration_diff_sec.toFixed(1)}s
                  </span>
                {/if}
              </div>
            {:else}
              <div class="inline-flex flex-col items-center">
                <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-red-500/10 text-red-400 border border-red-500/30">
                  <AlertTriangle class="w-3 h-3" />
                  Pendente
                </span>
              </div>
            {/if}
          </div>

          <!-- Coluna 3: YouTube Music -->
          <div class="col-span-5 pl-3">
            {#if pair.ytmusic_track}
              <div class="flex items-center justify-between gap-3 flex-row-reverse text-right">
                <!-- Capa e Botão Play -->
                <div class="relative w-11 h-11 rounded-lg overflow-hidden shrink-0 group/cover bg-zinc-800 {isTrackLoaded('ytmusic', pair.ytmusic_track.id) ? 'ring-2 ring-red-500' : ''}">
                  <img
                    src={pair.ytmusic_track.image_url || 'https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?w=100&q=80'}
                    alt={pair.ytmusic_track.title}
                    class="w-full h-full object-cover"
                  />
                  <!-- Botão Play Overlay -->
                  <button
                    type="button"
                    onclick={() => onPlayTrack('ytmusic', pair.ytmusic_track!, pair)}
                    class="absolute inset-0 bg-black/55 backdrop-blur-[1px] flex items-center justify-center opacity-0 group-hover/cover:opacity-100 transition cursor-pointer {isTrackLoaded('ytmusic', pair.ytmusic_track.id) ? '!opacity-100 !bg-red-600/85 text-white' : 'text-white'}"
                    title="Ouvir áudio no YouTube Music"
                  >
                    {#if isCurrentlyPlaying('ytmusic', pair.ytmusic_track.id)}
                      <Pause class="w-5 h-5 fill-current" />
                    {:else}
                      <Play class="w-5 h-5 fill-current ml-0.5" />
                    {/if}
                  </button>
                </div>

                <!-- Detalhes da Faixa -->
                <div class="min-w-0 flex-1">
                  <div class="flex items-center justify-end gap-1.5">
                    {#if pair.ytmusic_track.external_url}
                      <a href={pair.ytmusic_track.external_url} target="_blank" class="text-zinc-500 hover:text-zinc-300">
                        <ExternalLink class="w-3 h-3" />
                      </a>
                    {/if}
                    <span class="text-xs font-medium text-white truncate block">{pair.ytmusic_track.title}</span>
                  </div>
                  <span class="text-[11px] text-zinc-400 truncate block">{pair.ytmusic_track.artist}</span>
                  <span class="text-[10px] text-zinc-500 font-mono">{pair.ytmusic_track.duration_str}</span>
                </div>
              </div>
            {:else}
              <!-- Faltando no YouTube Music -->
              <div class="p-2.5 rounded-xl border border-dashed border-red-500/30 bg-red-500/5 flex items-center justify-between">
                <button
                  onclick={() => onOpenManualSearch(pair, 'ytmusic')}
                  class="px-2.5 py-1 text-[11px] font-semibold text-white bg-red-600 hover:bg-red-500 rounded-lg transition flex items-center gap-1 cursor-pointer"
                >
                  <Search class="w-3 h-3" />
                  <span>Buscar e Vincular</span>
                </button>
                <span class="text-[11px] text-red-400 font-medium">Não encontrada no YouTube Music</span>
              </div>
            {/if}
          </div>
        </div>
      {/each}

        {#if filteredPairs.length === 0}
          <div class="p-12 text-center space-y-2">
            <p class="text-xs text-zinc-400">Nenhuma faixa encontrada com o filtro atual.</p>
            {#if comparison.total_pairs === 0}
              <p class="text-xs text-zinc-500">Esta playlist ainda não foi sincronizada.</p>
              <button
                onclick={onSyncCurrent}
                class="mt-2 px-3.5 py-1.5 text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-500 rounded-lg transition inline-flex items-center gap-1.5 cursor-pointer shadow"
              >
                <RefreshCw class="w-3.5 h-3.5" />
                <span>Sincronizar Agora</span>
              </button>
            {/if}
          </div>
        {/if}
      {/if}
    </div>
    </div>
  </div>
</div>
