<script lang="ts">
  import { CheckCircle2, AlertCircle, ExternalLink, Key, Tv } from 'lucide-svelte';
  import { api } from '../api/client';
  import type { PlatformStatus } from '../types';

  interface Props {
    status: PlatformStatus | null;
    onStatusChange: () => void;
  }

  let { status, onStatusChange }: Props = $props();

  // Estados para o modal de autenticação YTM
  let showYtmModal = $state(false);
  let ytmAuthMode = $state<'device' | 'headers'>('headers');
  let deviceCodeData = $state<{ user_code: string; verification_url: string; device_code: string } | null>(null);
  let headersInput = $state('');
  let isPolling = $state(false);
  let authError = $state<string | null>(null);
  let pollIntervalId: any = null;

  async function handleSpotifyLogin() {
    try {
      const url = await api.getSpotifyLoginUrl();
      window.location.href = url;
    } catch (e: any) {
      alert(`Erro ao iniciar login Spotify: ${e.message}`);
    }
  }

  async function startYtmDeviceFlow() {
    authError = null;
    try {
      const data = await api.startYTMDeviceFlow();
      deviceCodeData = data;
      isPolling = true;

      // Iniciar polling a cada 5 segundos
      if (pollIntervalId) clearInterval(pollIntervalId);
      pollIntervalId = setInterval(async () => {
        try {
          const pollRes = await api.pollYTMDeviceFlow(data.device_code);
          if (pollRes.status === 'success') {
            clearInterval(pollIntervalId);
            isPolling = false;
            showYtmModal = false;
            onStatusChange();
          }
        } catch (err: any) {
          console.error('Polling error', err);
        }
      }, (data.interval || 5) * 1000);
    } catch (e: any) {
      authError = e.message || 'Falha ao iniciar Google Device Flow';
    }
  }

  async function handleSaveHeaders() {
    authError = null;
    if (!headersInput.trim()) {
      authError = 'Por favor cole o texto dos cabeçalhos.';
      return;
    }
    try {
      await api.saveYTMHeaders(headersInput);
      showYtmModal = false;
      headersInput = '';
      onStatusChange();
    } catch (e: any) {
      authError = e.message || 'Cabeçalhos inválidos. Certifique-se de copiar os cabeçalhos de requisição de music.youtube.com.';
    }
  }

  function closeYtmModal() {
    if (pollIntervalId) clearInterval(pollIntervalId);
    isPolling = false;
    showYtmModal = false;
  }
</script>

<div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-8">
  <!-- Card Spotify -->
  <div class="p-5 rounded-2xl bg-zinc-900 border border-zinc-800 flex flex-col justify-between relative overflow-hidden group">
    <div class="absolute -right-10 -bottom-10 w-32 h-32 bg-emerald-500/5 rounded-full blur-2xl group-hover:bg-emerald-500/10 transition"></div>
    <div>
      <div class="flex items-center justify-between mb-3">
        <div class="flex items-center gap-3">
          <div class="w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center">
            <svg class="w-6 h-6 text-emerald-400" viewBox="0 0 24 24" fill="currentColor">
              <path d="M12 0C5.4 0 0 5.4 0 12s5.4 12 12 12 12-5.4 12-12S18.66 0 12 0zm5.521 17.34c-.24.359-.66.48-1.021.24-2.82-1.74-6.36-2.101-10.561-1.141-.418.122-.779-.179-.899-.539-.12-.421.18-.78.54-.9 4.56-1.021 8.52-.6 11.64 1.32.42.18.479.659.301 1.02zm1.44-3.3c-.301.42-.841.6-1.262.3-3.239-1.98-8.159-2.58-11.939-1.38-.479.12-1.02-.12-1.14-.6-.12-.48.12-1.021.6-1.141C9.6 9.9 15 10.561 18.72 12.84c.361.181.54.78.241 1.2zm.12-3.36C15.24 8.4 8.82 8.16 5.16 9.301c-.6.179-1.2-.181-1.38-.721-.18-.601.18-1.2.72-1.381 4.26-1.26 11.28-1.02 15.721 1.621.539.3.719 1.02.419 1.56-.299.421-1.02.599-1.559.3z"/>
            </svg>
          </div>
          <div>
            <h3 class="font-semibold text-white">Spotify</h3>
            <p class="text-xs text-zinc-400">Playlists e Músicas Curtidas</p>
          </div>
        </div>

        {#if status?.spotify_connected}
          <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
            <CheckCircle2 class="w-3.5 h-3.5" />
            Conectado
          </span>
        {:else}
          <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-zinc-800 text-zinc-400 border border-zinc-700">
            <AlertCircle class="w-3.5 h-3.5" />
            Desconectado
          </span>
        {/if}
      </div>

      <p class="text-xs text-zinc-400 leading-relaxed mb-4">
        {#if status?.spotify_connected}
          Conectado como <strong class="text-white">{status?.spotify_user || 'Usuário'}</strong>. Sincronização e consultas ativas.
        {:else}
          Conecte sua conta do Spotify via OAuth 2.0 oficial para ler e atualizar suas playlists.
        {/if}
      </p>
    </div>

    <div class="mt-2">
      {#if !status?.spotify_connected}
        <button
          onclick={handleSpotifyLogin}
          class="w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
        >
          <span>Conectar com Spotify</span>
          <ExternalLink class="w-3.5 h-3.5" />
        </button>
      {:else}
        <button
          onclick={handleSpotifyLogin}
          class="w-full py-2 px-3 bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white rounded-xl text-xs font-medium flex items-center justify-center gap-2 border border-zinc-700 transition cursor-pointer"
        >
          <ExternalLink class="w-3.5 h-3.5" />
          <span>Reconectar Spotify</span>
        </button>
      {/if}
    </div>
  </div>

  <!-- Card YouTube Music -->
  <div class="p-5 rounded-2xl bg-zinc-900 border border-zinc-800 flex flex-col justify-between relative overflow-hidden group">
    <div class="absolute -right-10 -bottom-10 w-32 h-32 bg-red-500/5 rounded-full blur-2xl group-hover:bg-red-500/10 transition"></div>
    <div>
      <div class="flex items-center justify-between mb-3">
        <div class="flex items-center gap-3">
          <div class="w-10 h-10 rounded-xl bg-red-500/10 border border-red-500/20 flex items-center justify-center">
            <svg class="w-6 h-6 text-red-500" viewBox="0 0 24 24" fill="currentColor">
              <path d="M12 0C5.376 0 0 5.376 0 12s5.376 12 12 12 12-5.376 12-12S18.624 0 12 0zm0 19.104c-3.924 0-7.104-3.18-7.104-7.104S8.076 4.896 12 4.896s7.104 3.18 7.104 7.104-3.18 7.104-7.104 7.104zm0-11.856c-2.624 0-4.752 2.128-4.752 4.752S9.376 16.752 12 16.752s4.752-2.128 4.752-4.752S14.624 7.248 12 7.248zm-1.188 6.536V10.22l3.168 1.782-3.168 1.782z"/>
            </svg>
          </div>
          <div>
            <h3 class="font-semibold text-white">YouTube Music</h3>
            <p class="text-xs text-zinc-400">Catálogo Oficial & Curtidas</p>
          </div>
        </div>

        {#if status?.ytmusic_connected}
          <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-red-500/10 text-red-400 border border-red-500/30">
            <CheckCircle2 class="w-3.5 h-3.5" />
            Conectado
          </span>
        {:else}
          <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-zinc-800 text-zinc-400 border border-zinc-700">
            <AlertCircle class="w-3.5 h-3.5" />
            Desconectado
          </span>
        {/if}
      </div>

      <p class="text-xs text-zinc-400 leading-relaxed mb-4">
        {#if status?.ytmusic_connected}
          Conectado com o catálogo de áudio e playlists do YouTube Music.
        {:else}
          Conecte sua conta do YouTube Music via código Google ou colando os cabeçalhos do navegador.
        {/if}
      </p>
    </div>

    <div class="mt-2">
      {#if !status?.ytmusic_connected}
        <button
          onclick={() => { showYtmModal = true; }}
          class="w-full py-2.5 px-4 bg-red-600 hover:bg-red-500 text-white rounded-xl text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
        >
          <span>Conectar com YouTube Music</span>
          <Key class="w-3.5 h-3.5" />
        </button>
      {:else}
        <button
          onclick={() => { showYtmModal = true; }}
          class="w-full py-2 px-3 bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white rounded-xl text-xs font-medium flex items-center justify-center gap-2 border border-zinc-700 transition cursor-pointer"
        >
          <Key class="w-3.5 h-3.5" />
          <span>Alterar Autenticação (Cookie / Código)</span>
        </button>
      {/if}
    </div>
  </div>
</div>

<!-- Modal de Autenticação YTM -->
{#if showYtmModal}
  <div class="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
    <div class="bg-zinc-900 border border-zinc-800 rounded-2xl max-w-lg w-full p-6 shadow-2xl relative">
      <div class="flex items-center justify-between pb-4 border-b border-zinc-800 mb-4">
        <h3 class="text-base font-semibold text-white flex items-center gap-2">
          Conectar YouTube Music
        </h3>
        <button onclick={closeYtmModal} class="text-zinc-400 hover:text-white text-sm">✕</button>
      </div>

      <!-- Abas de Modo -->
      <div class="flex rounded-lg bg-zinc-800 p-1 mb-5">
        <button
          onclick={() => { ytmAuthMode = 'headers'; }}
          class="flex-1 py-1.5 text-xs font-medium rounded-md transition flex items-center justify-center gap-2 {ytmAuthMode === 'headers' ? 'bg-zinc-700 text-white shadow' : 'text-zinc-400 hover:text-white'}"
        >
          <Key class="w-4 h-4" />
          Cabeçalhos / cURL (Ilimitado)
        </button>
        <button
          onclick={() => { ytmAuthMode = 'device'; }}
          class="flex-1 py-1.5 text-xs font-medium rounded-md transition flex items-center justify-center gap-2 {ytmAuthMode === 'device' ? 'bg-zinc-700 text-white shadow' : 'text-zinc-400 hover:text-white'}"
        >
          <Tv class="w-4 h-4" />
          Código Google (Cota Diária)
        </button>
      </div>

      {#if authError}
        <div class="p-3 mb-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-400 flex items-start gap-2">
          <AlertCircle class="w-4 h-4 shrink-0 mt-0.5" />
          <span>{authError}</span>
        </div>
      {/if}

      {#if ytmAuthMode === 'device'}
        <div class="space-y-4">
          <p class="text-xs text-zinc-300 leading-relaxed">
            Gera um código de 8 dígitos para você digitar em <strong class="text-white">google.com/device</strong> e autorizar o acesso à sua biblioteca:
          </p>

          {#if !deviceCodeData}
            <button
              onclick={startYtmDeviceFlow}
              class="w-full py-2.5 px-4 bg-red-600 hover:bg-red-500 text-white rounded-xl text-xs font-semibold transition"
            >
              Gerar Código de Conexão
            </button>
          {:else}
            <div class="p-4 bg-zinc-950 rounded-xl border border-zinc-800 text-center space-y-3">
              <span class="text-xs text-zinc-400 uppercase tracking-wider">Seu Código de Autorização</span>
              <div class="text-3xl font-mono font-bold tracking-widest text-emerald-400">
                {deviceCodeData.user_code}
              </div>
              <p class="text-xs text-zinc-400">
                Acesse o link abaixo em qualquer navegador e insira o código:
              </p>
              <a
                href={deviceCodeData.verification_url}
                target="_blank"
                rel="noreferrer"
                class="inline-flex items-center gap-2 px-4 py-2 bg-zinc-800 hover:bg-zinc-700 text-white text-xs font-semibold rounded-lg border border-zinc-700 transition"
              >
                <span>Abrir {deviceCodeData.verification_url}</span>
                <ExternalLink class="w-3.5 h-3.5" />
              </a>

              <div class="pt-2 flex items-center justify-center gap-2 text-xs text-zinc-400">
                <span class="w-2 h-2 rounded-full bg-amber-400 animate-ping"></span>
                <span>Aguardando você autorizar no Google...</span>
              </div>
            </div>
          {/if}
        </div>
      {:else}
        <div class="space-y-4">
          <div class="p-3 bg-zinc-950 rounded-xl border border-zinc-800 text-xs text-zinc-300 space-y-2">
            <p class="font-semibold text-white flex items-center gap-1.5">
              <span>Como obter os cabeçalhos / cURL (Sem limites de cota):</span>
            </p>
            <ol class="list-decimal list-inside space-y-1 text-zinc-400">
              <li>Abra o <a href="https://music.youtube.com" target="_blank" class="text-red-400 underline">music.youtube.com</a> conectado à sua conta Google.</li>
              <li>Pressione <kbd class="px-1.5 py-0.5 bg-zinc-800 rounded text-zinc-200">F12</kbd> (Inspecionar) e vá para a aba <strong>Rede (Network)</strong>.</li>
              <li>Ative o filtro <strong>Fetch/XHR</strong>.</li>
              <li>Clique em <strong>Biblioteca</strong> ou <strong>Explorar</strong> no menu do YouTube Music para carregar dados.</li>
              <li>Na lista de requisições, clique com botão direito em <strong>browse</strong> ou <strong>next</strong> &rarr; <strong>Copiar</strong> &rarr; <strong>Copiar como cURL (bash)</strong> (ou Copiar cabeçalhos da requisição).</li>
              <li>Cole o resultado abaixo (o sistema aceita cURL completo, cabeçalhos ou o cookie direto).</li>
            </ol>
          </div>
          <textarea
            bind:value={headersInput}
            placeholder="Cole o comando cURL, cabeçalhos da requisição ou cookie aqui..."
            rows="6"
            class="w-full bg-zinc-950 border border-zinc-800 rounded-xl p-3 text-xs font-mono text-zinc-200 focus:outline-none focus:border-red-500 resize-none"
          ></textarea>
          <button
            onclick={handleSaveHeaders}
            class="w-full py-2.5 px-4 bg-red-600 hover:bg-red-500 text-white rounded-xl text-xs font-semibold transition cursor-pointer"
          >
            Salvar e Conectar YouTube Music
          </button>
        </div>
      {/if}
    </div>
  </div>
{/if}
