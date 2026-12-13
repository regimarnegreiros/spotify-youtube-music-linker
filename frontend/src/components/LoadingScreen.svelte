<script lang="ts">
  import { Radio, AlertCircle, RefreshCw } from 'lucide-svelte';

  interface Props {
    error?: string | null;
    onRetry?: () => void;
  }

  let { error = null, onRetry }: Props = $props();
</script>

<div class="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col items-center justify-center p-6 relative overflow-hidden">
  <!-- Brilho ambiental sutil de fundo -->
  <div class="pointer-events-none absolute inset-0 overflow-hidden">
    <div class="absolute -top-24 left-1/2 -translate-x-1/2 w-[520px] h-[520px] rounded-full bg-emerald-500/10 blur-3xl"></div>
    <div class="absolute -bottom-24 left-1/2 -translate-x-1/2 w-[480px] h-[480px] rounded-full bg-red-500/10 blur-3xl"></div>
  </div>

  <div class="relative z-10 flex flex-col items-center text-center max-w-sm w-full gap-6">
    <!-- Marca Syncify -->
    <div class="flex flex-col items-center gap-4">
      <div class="relative flex items-center justify-center w-24 h-24">
        {#if !error}
          <div
            class="absolute inset-0 rounded-3xl border-2 border-zinc-800 border-t-emerald-500 border-r-red-500 animate-spin"
            aria-hidden="true"
          ></div>
        {/if}
        <div class="w-16 h-16 rounded-2xl bg-gradient-to-tr from-emerald-500 to-red-500 flex items-center justify-center shadow-xl shadow-emerald-500/15">
          <Radio class="w-8 h-8 text-white" />
        </div>
      </div>

      <div class="flex flex-col items-center gap-1.5">
        <h1 class="text-2xl font-bold tracking-tight text-white">Syncify</h1>
        <span class="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-zinc-900 text-zinc-300 border border-zinc-800">
          Spotify ↔ YouTube Music
        </span>
      </div>
    </div>

    {#if !error}
      <div class="w-full space-y-4" role="status" aria-live="polite">
        <div class="space-y-1">
          <p class="text-sm font-medium text-zinc-200">
            Carregando suas conexões e playlists...
          </p>
          <p class="text-xs text-zinc-400">
            Verificando status no Spotify e YouTube Music
          </p>
        </div>

        <!-- Barra de progresso indeterminada -->
        <div class="w-full h-1.5 bg-zinc-900 border border-zinc-800 rounded-full overflow-hidden">
          <div class="loading-bar h-full w-2/5 rounded-full bg-gradient-to-r from-emerald-500 via-teal-400 to-red-500"></div>
        </div>

        <!-- Indicadores das plataformas -->
        <div class="flex items-center justify-center gap-4 text-xs text-zinc-400 pt-1">
          <span class="inline-flex items-center gap-1.5">
            <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
            Spotify
          </span>
          <span class="inline-flex items-center gap-1.5">
            <span class="w-2 h-2 rounded-full bg-red-500 animate-pulse"></span>
            YouTube Music
          </span>
        </div>
      </div>
    {:else}
      <div
        class="bg-zinc-900/90 border border-red-500/30 rounded-2xl p-5 w-full space-y-3 shadow-lg"
        role="alert"
      >
        <AlertCircle class="w-6 h-6 text-red-400 mx-auto" />
        <div class="space-y-1">
          <h2 class="text-sm font-semibold text-white">
            Não foi possível carregar os dados
          </h2>
          <p class="text-xs text-zinc-400 break-words">
            {error}
          </p>
        </div>
        {#if onRetry}
          <button
            type="button"
            onclick={onRetry}
            class="mt-1 inline-flex items-center justify-center gap-2 px-4 py-2 text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-500 active:scale-95 rounded-lg shadow-md shadow-emerald-600/20 transition cursor-pointer"
          >
            <RefreshCw class="w-3.5 h-3.5" />
            <span>Tentar Novamente</span>
          </button>
        {/if}
      </div>
    {/if}
  </div>
</div>

<style>
  .loading-bar {
    animation: loading-slide 1.4s ease-in-out infinite;
  }

  @keyframes loading-slide {
    0% {
      transform: translateX(-110%);
    }
    100% {
      transform: translateX(260%);
    }
  }
</style>
