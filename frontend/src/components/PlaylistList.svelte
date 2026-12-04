<script lang="ts">
  import { Heart, Disc, RefreshCw, Eye, Check, X, Layers, Unlink2, Link2 } from 'lucide-svelte';
  import type { LinkedPlaylist } from '../types';

  interface Props {
    playlists: LinkedPlaylist[];
    onToggle: (id: number, enabled: boolean) => void;
    onSyncIndividual: (id: number) => void;
    onSelectPlaylist: (playlist: LinkedPlaylist) => void;
    onUnlink?: (id: number, name: string) => void;
    onRelink?: (playlist: LinkedPlaylist) => void;
  }

  let { playlists, onToggle, onSyncIndividual, onSelectPlaylist, onUnlink, onRelink }: Props = $props();

  let activeCount = $derived(playlists.filter(p => p.sync_enabled).length);
  let totalTracks = $derived(playlists.reduce((acc, p) => acc + Math.max(p.spotify_track_count, p.ytmusic_track_count), 0));
</script>

<div class="space-y-6">
  <!-- Estatísticas Rápidas -->
  <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
    <div class="p-4 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-between">
      <div>
        <p class="text-xs text-zinc-400">Total de Playlists</p>
        <p class="text-2xl font-bold text-white mt-1">{playlists.length}</p>
      </div>
      <div class="w-10 h-10 rounded-xl bg-zinc-800 flex items-center justify-center text-zinc-400">
        <Layers class="w-5 h-5" />
      </div>
    </div>

    <div class="p-4 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-between">
      <div>
        <p class="text-xs text-zinc-400">Sincronização Ativa</p>
        <p class="text-2xl font-bold text-emerald-400 mt-1">{activeCount} <span class="text-xs text-zinc-400 font-normal">/ {playlists.length}</span></p>
      </div>
      <div class="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
        <Check class="w-5 h-5" />
      </div>
    </div>

    <div class="p-4 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center justify-between">
      <div>
        <p class="text-xs text-zinc-400">Faixas Monitoradas</p>
        <p class="text-2xl font-bold text-white mt-1">{totalTracks}</p>
      </div>
      <div class="w-10 h-10 rounded-xl bg-zinc-800 text-zinc-400 flex items-center justify-center">
        <Disc class="w-5 h-5" />
      </div>
    </div>
  </div>

  <!-- Tabela de Playlists -->
  <div class="rounded-2xl bg-zinc-900 border border-zinc-800 overflow-hidden shadow-sm">
    <div class="p-4 border-b border-zinc-800 flex items-center justify-between">
      <div>
        <h2 class="text-sm font-semibold text-white">Playlists Vinculadas</h2>
        <p class="text-xs text-zinc-400">Gerencie e ative/desative a sincronização de cada playlist individualmente.</p>
      </div>
    </div>

    <div class="overflow-x-auto">
      <table class="w-full text-left text-xs min-w-[640px]">
        <thead class="bg-zinc-950/60 text-zinc-400 border-b border-zinc-800 uppercase font-medium tracking-wider text-[10px]">
          <tr>
            <th class="py-3 px-4">Playlist</th>
            <th class="py-3 px-4">Tipo</th>
            <th class="py-3 px-4 text-center">Faixas (SP / YTM)</th>
            <th class="py-3 px-4 text-center">Status</th>
            <th class="py-3 px-4 text-center">Sincronizar?</th>
            <th class="py-3 px-4 text-right">Ações</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-zinc-800/60">
          {#each playlists as p (p.id)}
            <tr class="hover:bg-zinc-800/30 transition group">
              <!-- Nome e Ícone -->
              <td class="py-3.5 px-4">
                <div class="flex items-center gap-3">
                  <div class="w-9 h-9 rounded-lg flex items-center justify-center shrink-0 {p.is_liked_mirror ? 'bg-red-500/10 text-red-400 border border-red-500/20' : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'}">
                    {#if p.is_liked_mirror}
                      <Heart class="w-4 h-4 fill-current" />
                    {:else}
                      <Disc class="w-4 h-4" />
                    {/if}
                  </div>
                  <div>
                    <span class="font-medium text-white block">{p.name}</span>
                    <span class="text-[11px] text-zinc-400">
                      {#if p.is_liked_mirror}
                        Espelho dedicado de curtidas
                      {:else if p.is_unlinked}
                        <span class="text-amber-400 font-medium">⚠️ {p.unlinked_reason || 'Desvinculada (excluída em uma plataforma)'}</span>
                      {:else}
                        Playlist regular sincronizada
                      {/if}
                    </span>
                  </div>
                </div>
              </td>

              <!-- Tipo -->
              <td class="py-3.5 px-4 text-zinc-300">
                {#if p.is_liked_mirror}
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-red-500/10 text-red-400 border border-red-500/30">
                    Curtidas
                  </span>
                {:else if p.is_unlinked}
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/30">
                    Desvinculada
                  </span>
                {:else}
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-800 text-zinc-300 border border-zinc-700">
                    Regular
                  </span>
                {/if}
              </td>

              <!-- Contagem de Faixas -->
              <td class="py-3.5 px-4 text-center">
                <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-zinc-950 border border-zinc-800 font-mono text-zinc-300">
                  <span class="text-emerald-400 font-semibold">{p.spotify_track_count}</span>
                  <span class="text-zinc-600">/</span>
                  <span class="text-red-400 font-semibold">{p.ytmusic_track_count}</span>
                </div>
              </td>

              <!-- Status Ativa / Pausada / Desvinculada -->
              <td class="py-3.5 px-4 text-center">
                {#if p.is_unlinked}
                  <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/30">
                    <span class="w-1.5 h-1.5 rounded-full bg-amber-500"></span>
                    Desvinculada
                  </span>
                {:else if p.sync_enabled}
                  <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                    <span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                    Ativa
                  </span>
                {:else}
                  <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-800 text-zinc-400 border border-zinc-700">
                    <span class="w-1.5 h-1.5 rounded-full bg-zinc-500"></span>
                    Pausada
                  </span>
                {/if}
              </td>

              <!-- Switch Toggle On/Off Individual -->
              <td class="py-3.5 px-4 text-center">
                <button
                  type="button"
                  role="switch"
                  disabled={p.is_unlinked}
                  aria-checked={p.sync_enabled}
                  onclick={() => onToggle(p.id, !p.sync_enabled)}
                  class="relative inline-flex h-5 w-9 shrink-0 {p.is_unlinked ? 'opacity-40 cursor-not-allowed bg-zinc-800' : 'cursor-pointer'} rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none {p.sync_enabled ? 'bg-emerald-500' : 'bg-zinc-700'}"
                  title={p.is_unlinked ? 'Playlist desvinculada. Re-vincule para habilitar sincronização.' : (p.sync_enabled ? 'Desativar sincronização desta playlist' : 'Ativar sincronização desta playlist')}
                >
                  <span
                    class="pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-lg ring-0 transition duration-200 ease-in-out {p.sync_enabled ? 'translate-x-4' : 'translate-x-0'}"
                  ></span>
                </button>
              </td>

              <!-- Ações -->
              <td class="py-3.5 px-4 text-right">
                <div class="flex items-center justify-end gap-2">
                  {#if !p.is_liked_mirror && !p.is_unlinked && onUnlink}
                    <button
                      onclick={() => onUnlink(p.id, p.name)}
                      class="w-8 h-8 flex items-center justify-center text-zinc-400 hover:text-amber-400 bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer"
                      title="Desvincular par de playlists"
                    >
                      <Unlink2 class="w-3.5 h-3.5" />
                    </button>
                  {/if}

                  {#if !p.is_unlinked}
                    <button
                      onclick={() => onSyncIndividual(p.id)}
                      class="w-8 h-8 flex items-center justify-center text-zinc-400 hover:text-white bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer"
                      title="Sincronizar esta playlist individualmente agora"
                    >
                      <RefreshCw class="w-3.5 h-3.5" />
                    </button>

                    <button
                      onclick={() => onSelectPlaylist(p)}
                      class="h-8 flex items-center gap-1.5 px-3 text-xs font-medium text-white bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer"
                    >
                      <Eye class="w-3.5 h-3.5 text-emerald-400" />
                      <span>Comparar Lado a Lado</span>
                    </button>
                  {:else if onRelink}
                    <button
                      onclick={() => onRelink(p)}
                      class="h-8 flex items-center gap-1.5 px-3 text-xs font-medium text-amber-300 bg-amber-500/10 hover:bg-amber-500/20 rounded-lg border border-amber-500/30 transition cursor-pointer"
                      title="Re-vincular ou recriar espelho desta playlist"
                    >
                      <Link2 class="w-3.5 h-3.5 text-amber-400" />
                      <span>Re-vincular</span>
                    </button>
                  {/if}
                </div>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  </div>
</div>
