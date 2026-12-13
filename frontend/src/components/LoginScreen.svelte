<script lang="ts">
  import { Radio, ShieldCheck, ExternalLink, AlertCircle } from 'lucide-svelte';
  import { api } from '../api/client';

  interface Props {
    authError?: string | null;
  }

  let { authError = null }: Props = $props();
  let isRedirecting = $state(false);
  let localError = $state<string | null>(null);

  async function handleLogin() {
    localError = null;
    isRedirecting = true;
    try {
      const url = await api.getSpotifyLoginUrl();
      window.location.href = url;
    } catch (e: any) {
      localError = e?.message || 'Não foi possível iniciar o login com Spotify.';
      isRedirecting = false;
    }
  }
</script>

<div class="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col items-center justify-center p-6 relative overflow-hidden">
  <div class="pointer-events-none absolute inset-0 overflow-hidden">
    <div class="absolute -top-24 left-1/2 -translate-x-1/2 w-[520px] h-[520px] rounded-full bg-emerald-500/10 blur-3xl"></div>
    <div class="absolute -bottom-24 left-1/2 -translate-x-1/2 w-[480px] h-[480px] rounded-full bg-red-500/10 blur-3xl"></div>
  </div>

  <div class="relative z-10 max-w-md w-full bg-zinc-900/90 border border-zinc-800 rounded-3xl p-7 sm:p-8 shadow-2xl space-y-6">
    <div class="flex flex-col items-center text-center gap-3">
      <div class="w-16 h-16 rounded-2xl bg-gradient-to-tr from-emerald-500 to-red-500 flex items-center justify-center shadow-xl shadow-emerald-500/15">
        <Radio class="w-8 h-8 text-white" />
      </div>
      <div>
        <h1 class="text-2xl font-bold tracking-tight text-white">Syncify</h1>
        <p class="text-xs text-zinc-400 mt-1">
          Vinculador Bidirecional Spotify ↔ YouTube Music
        </p>
      </div>
    </div>

    {#if authError || localError}
      <div class="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-start gap-2">
        <AlertCircle class="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
        <span>{localError || `Autenticação cancelada ou recusada: ${authError}`}</span>
      </div>
    {/if}

    <div class="p-4 rounded-2xl bg-zinc-950/80 border border-zinc-800/80 space-y-2 text-xs text-zinc-300">
      <div class="flex items-center gap-2 text-emerald-400 font-medium">
        <ShieldCheck class="w-4 h-4 shrink-0" />
        <span>Acesso privado e isolado por conta</span>
      </div>
      <p class="text-zinc-400 leading-relaxed">
        Entre usando sua conta do Spotify para acessar seu painel pessoal de playlists, credenciais criptografadas e histórico de sincronização.
      </p>
    </div>

    <button
      type="button"
      onclick={handleLogin}
      disabled={isRedirecting}
      class="w-full h-11 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-500 active:scale-[0.99] disabled:opacity-60 text-white text-sm font-semibold flex items-center justify-center gap-2.5 shadow-lg shadow-emerald-600/20 transition cursor-pointer"
    >
      <span>{isRedirecting ? 'Redirecionando para o Spotify...' : 'Entrar com Spotify'}</span>
      <ExternalLink class="w-4 h-4 shrink-0" />
    </button>
  </div>
</div>
