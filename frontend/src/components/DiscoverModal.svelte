<script lang="ts">
  import { X, Sparkles, Link2, PlusCircle, AlertCircle } from 'lucide-svelte';
  import { api } from '../api/client';

  interface Props {
    onClose: () => void;
    onLinkedSuccess: () => void;
  }

  let { onClose, onLinkedSuccess }: Props = $props();

  let isLoading = $state(true);
  let errorMsg = $state<string | null>(null);
  let discoverData = $state<{
    matches_found: Array<{
      name: string;
      spotify_playlist: any;
      ytmusic_playlist: any;
    }>;
    unlinked_spotify: any[];
    unlinked_ytmusic: any[];
  }>({
    matches_found: [],
    unlinked_spotify: [],
    unlinked_ytmusic: []
  });

  $effect(() => {
    loadDiscover();
  });

  async function loadDiscover() {
    isLoading = true;
    errorMsg = null;
    try {
      discoverData = await api.discoverPlaylists();
    } catch (e: any) {
      errorMsg = e.message || 'Erro ao descobrir playlists.';
    } finally {
      isLoading = false;
    }
  }

  async function handleLinkExisting(name: string, spId: string, ytmId: string) {
    try {
      await api.linkPlaylistPair({
        name,
        spotify_id: spId,
        ytmusic_id: ytmId
      });
      onLinkedSuccess();
      loadDiscover();
    } catch (e: any) {
      alert(`Erro ao vincular: ${e.message}`);
    }
  }

  async function handleCreateMirror(name: string, sourcePlatform: 'spotify' | 'ytmusic', id: string) {
    try {
      await api.linkPlaylistPair({
        name,
        spotify_id: sourcePlatform === 'spotify' ? id : undefined,
        ytmusic_id: sourcePlatform === 'ytmusic' ? id : undefined,
        create_on_ytm: sourcePlatform === 'spotify',
        create_on_sp: sourcePlatform === 'ytmusic'
      });
      onLinkedSuccess();
      loadDiscover();
    } catch (e: any) {
      alert(`Erro ao criar espelho: ${e.message}`);
    }
  }
</script>

<div class="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
  <div class="bg-zinc-900 border border-zinc-800 rounded-2xl max-w-2xl w-full p-6 shadow-2xl flex flex-col max-h-[85vh]">
    <!-- Header -->
    <div class="flex items-center justify-between pb-4 border-b border-zinc-800 shrink-0">
      <div class="flex items-center gap-2.5">
        <div class="w-8 h-8 rounded-lg bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
          <Sparkles class="w-4 h-4" />
        </div>
        <div>
          <h3 class="text-base font-bold text-white">Descobrir & Vincular Playlists</h3>
          <p class="text-xs text-zinc-400">Identifique playlists correspondentes ou crie espelhos automáticos.</p>
        </div>
      </div>
      <button onclick={onClose} class="text-zinc-400 hover:text-white p-2 rounded-lg hover:bg-zinc-800">
        <X class="w-5 h-5" />
      </button>
    </div>

    {#if errorMsg}
      <div class="p-3 my-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400 flex items-center gap-2 shrink-0">
        <AlertCircle class="w-4 h-4 shrink-0" />
        <span>{errorMsg}</span>
      </div>
    {/if}

    <div class="overflow-y-auto flex-1 py-4 space-y-6">
      {#if isLoading}
        <div class="p-12 text-center text-xs text-zinc-400">
          Escaneando playlists do Spotify e YouTube Music...
        </div>
      {:else}
        <!-- Seção 1: Playlists com Mesmo Nome Encontradas -->
        {#if discoverData.matches_found.length > 0}
          <div class="space-y-3">
            <h4 class="text-xs font-semibold text-emerald-400 uppercase tracking-wider flex items-center gap-1.5">
              <span>Correspondências Encontradas por Nome ({discoverData.matches_found.length})</span>
            </h4>
            <div class="space-y-2">
              {#each discoverData.matches_found as match}
                <div class="p-4 rounded-xl bg-zinc-950 border border-emerald-500/20 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <span class="text-xs font-bold text-white block">{match.name}</span>
                    <span class="text-[11px] text-zinc-400">
                      Spotify: {match.spotify_playlist.track_count} faixas &bull; YouTube Music: {match.ytmusic_playlist.track_count} faixas
                    </span>
                  </div>
                  <div class="flex items-center gap-2">
                    <button
                      onclick={() => handleLinkExisting(match.name, match.spotify_playlist.id, match.ytmusic_playlist.id)}
                      class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer"
                    >
                      <Link2 class="w-3.5 h-3.5" />
                      <span>Vincular Ambas</span>
                    </button>
                  </div>
                </div>
              {/each}
            </div>
          </div>
        {/if}

        <!-- Seção 2: Playlists do Spotify sem par no YouTube Music -->
        {#if discoverData.unlinked_spotify.length > 0}
          <div class="space-y-3">
            <h4 class="text-xs font-semibold text-zinc-400 uppercase tracking-wider">
              Playlists do Spotify Sem Par no YouTube Music ({discoverData.unlinked_spotify.length})
            </h4>
            <div class="space-y-2">
              {#each discoverData.unlinked_spotify as sp}
                <div class="p-3.5 rounded-xl bg-zinc-950 border border-zinc-800 flex items-center justify-between gap-3">
                  <div>
                    <span class="text-xs font-medium text-white block">{sp.name}</span>
                    <span class="text-[11px] text-zinc-400">{sp.track_count} faixas no Spotify</span>
                  </div>
                  <button
                    onclick={() => handleCreateMirror(sp.name, 'spotify', sp.id)}
                    class="px-3 py-1.5 bg-zinc-800 hover:bg-zinc-700 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 transition border border-zinc-700 cursor-pointer"
                  >
                    <PlusCircle class="w-3.5 h-3.5 text-red-400" />
                    <span>Criar no YouTube Music</span>
                  </button>
                </div>
              {/each}
            </div>
          </div>
        {/if}

        <!-- Seção 3: Playlists do YouTube Music sem par no Spotify -->
        {#if discoverData.unlinked_ytmusic.length > 0}
          <div class="space-y-3">
            <h4 class="text-xs font-semibold text-zinc-400 uppercase tracking-wider">
              Playlists do YouTube Music Sem Par no Spotify ({discoverData.unlinked_ytmusic.length})
            </h4>
            <div class="space-y-2">
              {#each discoverData.unlinked_ytmusic as ytm}
                <div class="p-3.5 rounded-xl bg-zinc-950 border border-zinc-800 flex items-center justify-between gap-3">
                  <div>
                    <span class="text-xs font-medium text-white block">{ytm.name}</span>
                    <span class="text-[11px] text-zinc-400">{ytm.track_count} faixas no YouTube Music</span>
                  </div>
                  <button
                    onclick={() => handleCreateMirror(ytm.name, 'ytmusic', ytm.id)}
                    class="px-3 py-1.5 bg-zinc-800 hover:bg-zinc-700 text-white rounded-lg text-xs font-semibold flex items-center gap-1.5 transition border border-zinc-700 cursor-pointer"
                  >
                    <PlusCircle class="w-3.5 h-3.5 text-emerald-400" />
                    <span>Criar no Spotify</span>
                  </button>
                </div>
              {/each}
            </div>
          </div>
        {/if}

        {#if discoverData.matches_found.length === 0 && discoverData.unlinked_spotify.length === 0 && discoverData.unlinked_ytmusic.length === 0}
          <div class="p-12 text-center text-xs text-zinc-400">
            Todas as suas playlists já estão vinculadas!
          </div>
        {/if}
      {/if}
    </div>
  </div>
</div>
