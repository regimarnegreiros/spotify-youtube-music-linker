<script lang="ts">
  import { RefreshCw, Radio, FileText, Compass, CalendarClock, Shield, LogOut } from 'lucide-svelte';
  import type { PlatformStatus } from '../types';

  interface Props {
    status: PlatformStatus | null;
    isSyncing: boolean;
    onSyncAll: () => void;
    onOpenLogs: () => void;
    onOpenDiscover: () => void;
    onToggleAutoSync: () => void;
    onOpenAdmin?: () => void;
    onLogout: () => void;
  }

  let {
    status,
    isSyncing,
    onSyncAll,
    onOpenLogs,
    onOpenDiscover,
    onToggleAutoSync,
    onOpenAdmin,
    onLogout
  }: Props = $props();

  let autoSyncEnabled = $derived(Boolean(status?.user?.auto_sync_enabled));
  let isAdmin = $derived(status?.user?.role === 'admin');
</script>

<header class="border-b border-zinc-800 bg-zinc-900/90 backdrop-blur sticky top-0 z-30 px-4 sm:px-6 py-3 sm:py-3.5">
  <div class="max-w-7xl mx-auto flex items-center justify-between gap-3">
    <!-- Brand / Logo -->
    <div class="flex items-center gap-2.5 sm:gap-3 shrink-0 min-w-0">
      <div class="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-gradient-to-tr from-emerald-500 to-red-500 flex items-center justify-center shadow-lg shadow-emerald-500/10 shrink-0">
        <Radio class="w-4 h-4 sm:w-5 sm:h-5 text-white" />
      </div>
      <div class="min-w-0">
        <h1 class="text-base sm:text-lg font-bold tracking-tight text-white flex items-center gap-2 truncate">
          <span>Syncify</span>
          <span class="hidden xl:inline-block text-[10px] font-medium px-2 py-0.5 rounded-full bg-zinc-800 text-zinc-300 border border-zinc-700 whitespace-nowrap">
            Spotify ↔ YouTube Music
          </span>
        </h1>
        <p class="text-[11px] sm:text-xs text-zinc-400 hidden lg:block truncate max-w-[240px] xl:max-w-none">
          Vinculador Bidirecional com Correspondência Exata
        </p>
      </div>
    </div>

    <!-- Status Badges & Global Actions -->
    <div class="flex items-center gap-2 sm:gap-3 shrink-0">
      <!-- Status Pills (Visíveis a partir de md / 768px) -->
      <div class="hidden md:flex items-center gap-2 text-xs shrink-0">
        <!-- Spotify Status Pill -->
        <div
          class="h-9 inline-flex items-center gap-2 px-3 rounded-lg border text-xs font-medium whitespace-nowrap shrink-0 transition {status?.spotify_connected ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400' : 'bg-zinc-800/80 border-zinc-700 text-zinc-400'}"
          title={status?.spotify_connected ? `Conectado como ${status?.spotify_user || 'Usuário Spotify'}` : 'Spotify Desconectado'}
        >
          <span class="w-2 h-2 rounded-full shrink-0 {status?.spotify_connected ? 'bg-emerald-500 animate-pulse' : 'bg-zinc-600'}"></span>
          <span class="hidden xl:inline truncate max-w-[140px]">Spotify: {status?.spotify_connected ? (status?.spotify_user || 'Conectado') : 'Off'}</span>
          <span class="xl:hidden">Spotify</span>
        </div>

        <!-- YouTube Music Status Pill -->
        <div
          class="h-9 inline-flex items-center gap-2 px-3 rounded-lg border text-xs font-medium whitespace-nowrap shrink-0 transition {status?.ytmusic_connected ? 'bg-red-500/10 border-red-500/30 text-red-400' : 'bg-zinc-800/80 border-zinc-700 text-zinc-400'}"
          title={status?.ytmusic_connected ? 'Conectado com YouTube Music' : 'YouTube Music Desconectado'}
        >
          <span class="w-2 h-2 rounded-full shrink-0 {status?.ytmusic_connected ? 'bg-red-500 animate-pulse' : 'bg-zinc-600'}"></span>
          <span class="hidden xl:inline">YouTube Music: {status?.ytmusic_connected ? 'Conectado' : 'Off'}</span>
          <span class="xl:hidden">YT Music</span>
        </div>
      </div>

      <!-- Action Buttons -->
      <div class="flex items-center gap-1.5 sm:gap-2 shrink-0">
        <!-- Toggle pessoal de Sync Automático Diário -->
        <button
          type="button"
          onclick={onToggleAutoSync}
          class="h-9 inline-flex items-center justify-center gap-2 px-2.5 sm:px-3 text-xs font-medium rounded-lg border transition cursor-pointer whitespace-nowrap shrink-0 shadow-sm {autoSyncEnabled ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/20' : 'bg-zinc-800 border-zinc-700 text-zinc-400 hover:text-white hover:bg-zinc-700'}"
          title={autoSyncEnabled ? 'Sincronização automática diária ATIVADA (clique para deixar apenas manual)' : 'Sincronização apenas manual (clique para ativar sync diário automático)'}
        >
          <CalendarClock class="w-4 h-4 shrink-0 {autoSyncEnabled ? 'text-emerald-400' : 'text-zinc-400'}" />
          <span class="hidden lg:inline">{autoSyncEnabled ? 'Auto Diário: On' : 'Auto Diário: Off'}</span>
        </button>

        <!-- Descobrir Playlists -->
        <button
          type="button"
          onclick={onOpenDiscover}
          class="h-9 inline-flex items-center justify-center gap-2 px-2.5 sm:px-3 text-xs font-medium text-zinc-300 hover:text-white bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer whitespace-nowrap shrink-0 shadow-sm"
          title="Descobrir e vincular playlists das duas plataformas"
        >
          <Compass class="w-4 h-4 text-emerald-400 shrink-0" />
          <span class="hidden sm:inline">Descobrir Playlists</span>
        </button>

        <!-- Logs -->
        <button
          type="button"
          onclick={onOpenLogs}
          class="h-9 inline-flex items-center justify-center gap-2 px-2.5 sm:px-3 text-xs font-medium text-zinc-300 hover:text-white bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer whitespace-nowrap shrink-0 shadow-sm"
          title="Ver logs de sincronização"
        >
          <FileText class="w-4 h-4 text-zinc-400 shrink-0" />
          <span class="hidden sm:inline">Logs</span>
        </button>

        <!-- Sincronizar Tudo -->
        <button
          type="button"
          onclick={onSyncAll}
          disabled={isSyncing}
          class="h-9 inline-flex items-center justify-center gap-2 px-3 sm:px-4 text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-500 active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg shadow-md shadow-emerald-600/20 transition cursor-pointer whitespace-nowrap shrink-0"
          title="Sincronizar todas as playlists agora"
        >
          <RefreshCw class="w-4 h-4 shrink-0 {isSyncing ? 'animate-spin' : ''}" />
          <span class="hidden sm:inline">{isSyncing ? 'Sincronizando...' : 'Sincronizar Tudo'}</span>
          <span class="sm:hidden">{isSyncing ? 'Sinc...' : 'Sincronizar'}</span>
        </button>

        <!-- Acesso discreto ao painel /admin (visível apenas para admin) -->
        {#if isAdmin && onOpenAdmin}
          <button
            type="button"
            onclick={onOpenAdmin}
            class="h-9 w-9 inline-flex items-center justify-center text-amber-400 hover:text-amber-300 bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer shrink-0"
            title="Abrir Painel Administrativo (/admin)"
          >
            <Shield class="w-4 h-4" />
          </button>
        {/if}

        <!-- Sair -->
        <button
          type="button"
          onclick={onLogout}
          class="h-9 w-9 inline-flex items-center justify-center text-zinc-400 hover:text-white bg-zinc-800 hover:bg-zinc-700 rounded-lg border border-zinc-700 transition cursor-pointer shrink-0"
          title="Sair da conta"
        >
          <LogOut class="w-4 h-4" />
        </button>
      </div>
    </div>
  </div>
</header>
