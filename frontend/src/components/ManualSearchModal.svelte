<script lang="ts">
  import { Search, Play, Pause, Check, X, AlertCircle } from 'lucide-svelte';
  import { api } from '../api/client';
  import type { SideBySideTrackPair, TrackItem } from '../types';

  interface Props {
    pair: SideBySideTrackPair | null;
    targetPlatform: 'ytmusic' | 'spotify';
    playlistId: number;
    onClose: () => void;
    onLinkedSuccess: () => void;
  }

  let { pair, targetPlatform, playlistId, onClose, onLinkedSuccess }: Props = $props();

  let query = $state('');
  let results = $state<TrackItem[]>([]);
  let isSearching = $state(false);
  let isSubmitting = $state(false);
  let errorMsg = $state<string | null>(null);

  // Inicializar busca com o título e artista da faixa de origem
  $effect(() => {
    if (pair) {
      const sourceTrack = targetPlatform === 'ytmusic' ? pair.spotify_track : pair.ytmusic_track;
      if (sourceTrack) {
        query = `${sourceTrack.artist} ${sourceTrack.title}`;
        performSearch();
      }
    }
  });

  async function performSearch() {
    if (!query.trim()) return;
    isSearching = true;
    errorMsg = null;
    try {
      results = await api.searchTracks(query.trim(), targetPlatform);
    } catch (e: any) {
      errorMsg = e.message || 'Erro ao pesquisar faixas.';
    } finally {
      isSearching = false;
    }
  }

  async function handleLinkCandidate(candidate: TrackItem) {
    if (!pair) return;
    isSubmitting = true;
    errorMsg = null;

    try {
      const spTrack = targetPlatform === 'ytmusic' ? pair.spotify_track : candidate;
      const ytmTrack = targetPlatform === 'ytmusic' ? candidate : pair.ytmusic_track;

      await api.manualLinkTrack({
        linked_playlist_id: playlistId,
        spotify_track_id: spTrack?.id || '',
        ytmusic_video_id: ytmTrack?.id || '',
        spotify_title: spTrack?.title,
        spotify_artist: spTrack?.artist,
        ytmusic_title: ytmTrack?.title,
        ytmusic_artist: ytmTrack?.artist
      });

      onLinkedSuccess();
      onClose();
    } catch (e: any) {
      errorMsg = e.message || 'Erro ao vincular faixa.';
    } finally {
      isSubmitting = false;
    }
  }

  function getDurationDiffSec(candidateDurationMs: number): number | null {
    const sourceTrack = targetPlatform === 'ytmusic' ? pair?.spotify_track : pair?.ytmusic_track;
    if (!sourceTrack) return null;
    return Math.abs(sourceTrack.duration_ms - candidateDurationMs) / 1000.0;
  }
</script>

{#if pair}
  <div class="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
    <div class="bg-zinc-900 border border-zinc-800 rounded-2xl max-w-2xl w-full p-6 shadow-2xl flex flex-col max-h-[85vh]">
      <!-- Header -->
      <div class="flex items-center justify-between pb-4 border-b border-zinc-800 shrink-0">
        <div>
          <h3 class="text-base font-bold text-white flex items-center gap-2">
            Buscar e Vincular Manualmente
            <span class="text-xs font-semibold px-2 py-0.5 rounded-full {targetPlatform === 'ytmusic' ? 'bg-red-500/10 text-red-400 border border-red-500/30' : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'}">
              Destino: {targetPlatform === 'ytmusic' ? 'YouTube Music' : 'Spotify'}
            </span>
          </h3>
          <p class="text-xs text-zinc-400 mt-1">
            Música de origem: <strong class="text-white">{targetPlatform === 'ytmusic' ? pair.spotify_track?.title : pair.ytmusic_track?.title}</strong> - {targetPlatform === 'ytmusic' ? pair.spotify_track?.artist : pair.ytmusic_track?.artist}
          </p>
        </div>
        <button onclick={onClose} class="text-zinc-400 hover:text-white p-1 rounded-lg hover:bg-zinc-800">
          <X class="w-5 h-5" />
        </button>
      </div>

      <!-- Barra de Busca -->
      <div class="py-4 shrink-0">
        <form onsubmit={(e) => { e.preventDefault(); performSearch(); }} class="flex gap-2">
          <div class="relative flex-1">
            <Search class="w-4 h-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              bind:value={query}
              placeholder="Digite o título e artista para buscar..."
              class="w-full bg-zinc-950 border border-zinc-800 rounded-xl pl-9 pr-3 py-2 text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-emerald-500"
            />
          </div>
          <button
            type="submit"
            disabled={isSearching}
            class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold rounded-xl transition cursor-pointer"
          >
            {isSearching ? 'Buscando...' : 'Buscar'}
          </button>
        </form>
      </div>

      {#if errorMsg}
        <div class="p-3 mb-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400 flex items-center gap-2 shrink-0">
          <AlertCircle class="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      {/if}

      <!-- Lista de Resultados -->
      <div class="overflow-y-auto flex-1 divide-y divide-zinc-800/60 pr-1">
        {#each results as candidate (candidate.id)}
          {@const diff = getDurationDiffSec(candidate.duration_ms)}
          <div class="py-3 flex items-center justify-between gap-3 hover:bg-zinc-800/30 px-2 rounded-xl transition">
            <!-- Capa e Título -->
            <div class="flex items-center gap-3 min-w-0 flex-1">
              <img
                src={candidate.image_url || 'https://images.unsplash.com/photo-1511671782779-c97d3d27a1d4?w=100&q=80'}
                alt={candidate.title}
                class="w-10 h-10 rounded-lg object-cover bg-zinc-800 shrink-0"
              />
              <div class="min-w-0">
                <span class="text-xs font-medium text-white truncate block">{candidate.title}</span>
                <span class="text-[11px] text-zinc-400 truncate block">{candidate.artist}</span>
                <div class="flex items-center gap-2 mt-0.5">
                  <span class="text-[10px] text-zinc-500 font-mono">{candidate.duration_str}</span>
                  {#if diff !== null}
                    <span class="text-[10px] font-mono {diff <= 3.0 ? 'text-emerald-400' : 'text-amber-400'}">
                      (&Delta;t: {diff.toFixed(1)}s)
                    </span>
                  {/if}
                </div>
              </div>
            </div>

            <!-- Botão Vincular -->
            <button
              onclick={() => handleLinkCandidate(candidate)}
              disabled={isSubmitting}
              class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 active:scale-95 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer shrink-0"
            >
              <Check class="w-3.5 h-3.5" />
              <span>Vincular Esta Versão</span>
            </button>
          </div>
        {/each}

        {#if !isSearching && results.length === 0}
          <div class="p-8 text-center text-zinc-400 text-xs">
            Nenhum resultado encontrado para a busca. Tente alterar o termo.
          </div>
        {/if}
      </div>
    </div>
  </div>
{/if}
