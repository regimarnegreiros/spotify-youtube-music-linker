<script lang="ts">
  import { onMount, onDestroy } from 'svelte';
  import {
    Play,
    Pause,
    X,
    Volume2,
    VolumeX,
    RotateCcw,
    RotateCw,
    Video,
    VideoOff,
    ExternalLink
  } from 'lucide-svelte';
  import type { AudioPlaybackState } from '../types';

  interface Props {
    audioState: AudioPlaybackState;
    onTogglePlay: () => void;
    onClose: () => void;
    onSwitchSource?: (source: 'spotify' | 'ytmusic') => void;
    onPlayingStateChange?: (playing: boolean) => void;
  }

  let {
    audioState,
    onTogglePlay,
    onClose,
    onSwitchSource,
    onPlayingStateChange
  }: Props = $props();

  let audioElement: HTMLAudioElement | null = $state(null);
  let ytIframe: HTMLIFrameElement | null = $state(null);

  let currentTime = $state(0);
  let duration = $state(0);
  let isMuted = $state(false);
  let showVideo = $state(false);
  let isSeeking = $state(false);

  // Rastreia último estado reportado pelo próprio player do YouTube para evitar loop de comandos
  let ytReportedPlaying: boolean | null = null;
  let lastTrackKey = '';
  let handshakeTimer: ReturnType<typeof setInterval> | null = null;

  let canSwitchAB = $derived(
    Boolean(audioState.pair?.spotify_track && audioState.pair?.ytmusic_track)
  );
  let isSpotifyEmbed = $derived(
    audioState.source === 'spotify' && !audioState.audioUrl && Boolean(audioState.trackId)
  );
  let ytOrigin = $derived(typeof window !== 'undefined' ? window.location.origin : '');

  function formatTime(sec: number): string {
    if (!Number.isFinite(sec) || sec < 0) return '0:00';
    const total = Math.floor(sec);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${s.toString().padStart(2, '0')}`;
  }

  function stopHandshakeTimer() {
    if (handshakeTimer !== null) {
      clearInterval(handshakeTimer);
      handshakeTimer = null;
    }
  }

  function sendYtListening() {
    if (!ytIframe?.contentWindow) return;
    ytIframe.contentWindow.postMessage(
      JSON.stringify({ event: 'listening', id: 1, channel: 'widget' }),
      'https://www.youtube-nocookie.com'
    );
  }

  function sendYtCommand(func: string, args: unknown[] = []) {
    if (!ytIframe?.contentWindow) return;
    ytIframe.contentWindow.postMessage(
      JSON.stringify({ event: 'command', func, args }),
      'https://www.youtube-nocookie.com'
    );
  }

  function handleYtIframeLoad() {
    stopHandshakeTimer();
    sendYtListening();
    let attempts = 0;
    handshakeTimer = setInterval(() => {
      attempts += 1;
      sendYtListening();
      if (attempts >= 8) {
        stopHandshakeTimer();
      }
    }, 350);
  }

  function handleWindowMessage(event: MessageEvent) {
    if (
      event.origin !== 'https://www.youtube-nocookie.com' &&
      event.origin !== 'https://www.youtube.com'
    ) {
      return;
    }
    if (audioState.source !== 'ytmusic') return;

    let payload: any;
    try {
      payload = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
    } catch {
      return;
    }
    if (!payload || typeof payload !== 'object') return;

    if (payload.event === 'onReady' || payload.event === 'initialDelivery') {
      stopHandshakeTimer();
      if (isMuted) {
        sendYtCommand('mute');
      }
      if (audioState.isPlaying) {
        ytReportedPlaying = true;
        sendYtCommand('playVideo');
      }
    }

    if (payload.event === 'infoDelivery' && payload.info) {
      stopHandshakeTimer();
      const info = payload.info;
      if (typeof info.duration === 'number' && info.duration > 0) {
        duration = info.duration;
      }
      if (typeof info.currentTime === 'number' && !isSeeking) {
        currentTime = info.currentTime;
      }
      if (typeof info.muted === 'boolean') {
        isMuted = info.muted;
      }
      if (typeof info.playerState === 'number') {
        if (info.playerState === 1) {
          ytReportedPlaying = true;
          if (!audioState.isPlaying) {
            onPlayingStateChange?.(true);
          }
        } else if (info.playerState === 2 || info.playerState === 0) {
          ytReportedPlaying = false;
          if (audioState.isPlaying) {
            onPlayingStateChange?.(false);
          }
        }
      }
    }
  }

  onMount(() => {
    window.addEventListener('message', handleWindowMessage);
  });

  onDestroy(() => {
    if (typeof window !== 'undefined') {
      window.removeEventListener('message', handleWindowMessage);
    }
    stopHandshakeTimer();
  });

  // Resetar estado temporal quando trocar de faixa/origem
  $effect(() => {
    const key = `${audioState.source || ''}:${audioState.trackId || ''}`;
    if (key !== lastTrackKey) {
      lastTrackKey = key;
      currentTime = 0;
      duration = 0;
      ytReportedPlaying = null;
      stopHandshakeTimer();
      if (audioState.source !== 'ytmusic') {
        showVideo = false;
      }
    }
  });

  // Coordenar áudio HTML5 quando existir preview_url do Spotify
  $effect(() => {
    if (audioElement) {
      audioElement.muted = isMuted;
      if (audioState.source === 'spotify' && audioState.audioUrl && audioState.isPlaying) {
        audioElement.play().catch(() => {});
      } else {
        audioElement.pause();
      }
    }
  });

  // Coordenar Play/Pause do YouTube IFrame via postMessage quando mudado pela UI
  $effect(() => {
    if (audioState.source === 'ytmusic' && audioState.videoId) {
      const desired = audioState.isPlaying;
      if (ytReportedPlaying !== null && ytReportedPlaying === desired) {
        return;
      }
      ytReportedPlaying = desired;
      sendYtCommand(desired ? 'playVideo' : 'pauseVideo');
    }
  });

  function handleSkip(deltaSec: number) {
    const maxDur = duration > 0 ? duration : currentTime + Math.max(deltaSec, 0);
    const next = Math.max(0, Math.min(maxDur, currentTime + deltaSec));
    currentTime = next;
    if (audioState.source === 'ytmusic') {
      sendYtCommand('seekTo', [next, true]);
    } else if (audioElement) {
      audioElement.currentTime = next;
    }
  }

  function handleSeekInput(e: Event) {
    const target = e.currentTarget as HTMLInputElement;
    currentTime = Number(target.value);
    isSeeking = true;
  }

  function handleSeekCommit(e: Event) {
    const target = e.currentTarget as HTMLInputElement;
    const next = Number(target.value);
    isSeeking = false;
    currentTime = next;
    if (audioState.source === 'ytmusic') {
      sendYtCommand('seekTo', [next, true]);
    } else if (audioElement) {
      audioElement.currentTime = next;
    }
  }

  function handleToggleMute() {
    isMuted = !isMuted;
    if (audioState.source === 'ytmusic') {
      sendYtCommand(isMuted ? 'mute' : 'unMute');
    } else if (audioElement) {
      audioElement.muted = isMuted;
    }
  }
</script>

{#if audioState.trackId}
  <!-- Audio element oculto para preview MP3 do Spotify (quando disponível) -->
  {#if audioState.source === 'spotify' && audioState.audioUrl}
    <audio
      bind:this={audioElement}
      src={audioState.audioUrl}
      ontimeupdate={() => {
        if (audioElement && !isSeeking) currentTime = audioElement.currentTime;
      }}
      onloadedmetadata={() => {
        if (audioElement && Number.isFinite(audioElement.duration)) {
          duration = audioElement.duration;
        }
      }}
      onended={() => {
        onPlayingStateChange?.(false);
      }}
      class="hidden"
    ></audio>
  {/if}

  <!-- Janela de Vídeo 16:9 do YouTube (visível sob demanda, nunca display:none para preservar áudio) -->
  {#if audioState.source === 'ytmusic' && audioState.videoId}
    {#key audioState.videoId}
      <div
        class="fixed bottom-[86px] right-4 sm:right-6 z-40 rounded-xl overflow-hidden border border-zinc-700 bg-black shadow-2xl transition-opacity duration-200 {showVideo
          ? 'w-[280px] h-[158px] opacity-100 pointer-events-auto'
          : 'w-[240px] h-[135px] opacity-0 pointer-events-none -z-10'}"
      >
        {#if showVideo}
          <button
            type="button"
            onclick={() => {
              showVideo = false;
            }}
            class="absolute top-1.5 right-1.5 z-10 p-1 rounded-md bg-black/75 text-zinc-300 hover:text-white transition cursor-pointer"
            title="Minimizar vídeo (continuar ouvindo)"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        {/if}
        <iframe
          bind:this={ytIframe}
          onload={handleYtIframeLoad}
          src="https://www.youtube-nocookie.com/embed/{audioState.videoId}?autoplay=1&enablejsapi=1&rel=0&modestbranding=1&playsinline=1&origin={encodeURIComponent(ytOrigin)}"
          title="YouTube Music Player"
          class="w-full h-full border-0"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowfullscreen
        ></iframe>
      </div>
    {/key}
  {/if}

  <!-- Floating Bottom Player Bar -->
  <div class="fixed bottom-0 inset-x-0 z-40 bg-zinc-900/95 backdrop-blur-md border-t border-zinc-800 px-3 sm:px-6 py-2.5 shadow-2xl">
    <div class="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 sm:gap-4">
      {#if isSpotifyEmbed}
        <!-- Modo Spotify Embed Oficial (80px compacto) -->
        <div class="flex items-center justify-between gap-3 shrink-0">
          {#if canSwitchAB && onSwitchSource}
            <div class="inline-flex items-center rounded-lg bg-zinc-950 border border-zinc-800 p-0.5 text-[11px] font-semibold">
              <button
                type="button"
                onclick={() => onSwitchSource?.('spotify')}
                class="px-2.5 py-1 rounded-md transition cursor-pointer bg-emerald-500 text-black"
                title="Ouvir versão do Spotify"
              >
                Spotify
              </button>
              <button
                type="button"
                onclick={() => onSwitchSource?.('ytmusic')}
                class="px-2.5 py-1 rounded-md transition cursor-pointer text-zinc-400 hover:text-white"
                title="Alternar para versão do YouTube Music"
              >
                YouTube
              </button>
            </div>
          {:else}
            <span class="text-[11px] px-2 py-1 rounded-lg font-medium bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 whitespace-nowrap">
              Spotify Player
            </span>
          {/if}

          <div class="flex sm:hidden items-center gap-1.5">
            {#if audioState.externalUrl}
              <a
                href={audioState.externalUrl}
                target="_blank"
                rel="noreferrer"
                class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition"
                title="Abrir no Spotify"
              >
                <ExternalLink class="w-4 h-4" />
              </a>
            {/if}
            <button
              type="button"
              onclick={onClose}
              class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition cursor-pointer"
              title="Fechar player"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>

        <div class="flex-1 min-w-0 flex justify-center">
          {#key audioState.trackId}
            <iframe
              src="https://open.spotify.com/embed/track/{audioState.trackId}?utm_source=generator&theme=0"
              title="Spotify Track Player"
              height="80"
              class="w-full max-w-xl h-[80px] rounded-xl border-0 bg-zinc-950"
              allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture"
              loading="eager"
            ></iframe>
          {/key}
        </div>

        <div class="hidden sm:flex items-center gap-1.5 shrink-0">
          {#if audioState.externalUrl}
            <a
              href={audioState.externalUrl}
              target="_blank"
              rel="noreferrer"
              class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition"
              title="Abrir no Spotify"
            >
              <ExternalLink class="w-4 h-4" />
            </a>
          {/if}
          <button
            type="button"
            onclick={onClose}
            class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition cursor-pointer"
            title="Fechar player"
          >
            <X class="w-4 h-4" />
          </button>
        </div>
      {:else}
        <!-- Modo YouTube Music (postMessage) ou Spotify HTML5 Preview -->
        <div class="flex items-center justify-between gap-3 min-w-0 sm:w-72 md:w-80 shrink-0">
          <div class="flex items-center gap-2.5 min-w-0 flex-1">
            <div class="w-10 h-10 rounded-xl overflow-hidden shrink-0 relative bg-zinc-800 flex items-center justify-center">
              {#if audioState.imageUrl}
                <img src={audioState.imageUrl} alt={audioState.title} class="w-full h-full object-cover" />
              {:else}
                <Volume2 class="w-5 h-5 text-zinc-400" />
              {/if}
              <div class="absolute -bottom-0.5 -right-0.5 w-4 h-4 rounded-full flex items-center justify-center {audioState.source === 'spotify' ? 'bg-emerald-500 text-black' : 'bg-red-500 text-white'}">
                <span class="text-[9px] font-bold">{audioState.source === 'spotify' ? 'S' : 'Y'}</span>
              </div>
            </div>

            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-2">
                <span class="text-xs font-semibold text-white truncate">{audioState.title}</span>
              </div>
              <p class="text-[11px] text-zinc-400 truncate">{audioState.artist}</p>
            </div>
          </div>

          <!-- A/B Rápido em telas pequenas -->
          {#if canSwitchAB && onSwitchSource}
            <div class="inline-flex sm:hidden items-center rounded-lg bg-zinc-950 border border-zinc-800 p-0.5 text-[11px] font-semibold shrink-0">
              <button
                type="button"
                onclick={() => onSwitchSource?.('spotify')}
                class="px-2 py-1 rounded-md transition cursor-pointer {audioState.source === 'spotify' ? 'bg-emerald-500 text-black' : 'text-zinc-400 hover:text-white'}"
              >
                Spotify
              </button>
              <button
                type="button"
                onclick={() => onSwitchSource?.('ytmusic')}
                class="px-2 py-1 rounded-md transition cursor-pointer {audioState.source === 'ytmusic' ? 'bg-red-600 text-white' : 'text-zinc-400 hover:text-white'}"
              >
                YouTube
              </button>
            </div>
          {/if}
        </div>

        <!-- Controles Centrais + Barra de Progresso -->
        <div class="flex-1 flex flex-col items-center gap-1.5 min-w-0 max-w-xl w-full mx-auto">
          <div class="flex items-center gap-2 sm:gap-3">
            <button
              type="button"
              onclick={() => handleSkip(-10)}
              class="p-1.5 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition cursor-pointer flex items-center gap-0.5 text-[10px] font-mono"
              title="Voltar 10 segundos"
            >
              <RotateCcw class="w-3.5 h-3.5" />
              <span>10s</span>
            </button>

            <button
              type="button"
              onclick={onTogglePlay}
              class="w-9 h-9 rounded-full flex items-center justify-center transition cursor-pointer shadow-lg {audioState.source === 'spotify' ? 'bg-emerald-500 hover:bg-emerald-400 text-black' : 'bg-red-600 hover:bg-red-500 text-white'}"
              title={audioState.isPlaying ? 'Pausar' : 'Reproduzir'}
            >
              {#if audioState.isPlaying}
                <Pause class="w-4 h-4 fill-current" />
              {:else}
                <Play class="w-4 h-4 fill-current ml-0.5" />
              {/if}
            </button>

            <button
              type="button"
              onclick={() => handleSkip(10)}
              class="p-1.5 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition cursor-pointer flex items-center gap-0.5 text-[10px] font-mono"
              title="Avançar 10 segundos"
            >
              <span>10s</span>
              <RotateCw class="w-3.5 h-3.5" />
            </button>
          </div>

          <div class="w-full flex items-center gap-2 text-[10px] font-mono text-zinc-400">
            <span class="w-8 text-right shrink-0">{formatTime(currentTime)}</span>
            <input
              type="range"
              min="0"
              max={duration > 0 ? duration : 100}
              step="0.5"
              value={Math.min(currentTime, duration > 0 ? duration : 100)}
              oninput={handleSeekInput}
              onchange={handleSeekCommit}
              disabled={duration <= 0}
              aria-label="Posição da faixa"
              class="flex-1 h-1.5 rounded-lg appearance-none bg-zinc-800 cursor-pointer accent-red-500 disabled:opacity-50"
            />
            <span class="w-8 shrink-0">
              {duration > 0 ? formatTime(duration) : audioState.duration_str || '0:00'}
            </span>
          </div>
        </div>

        <!-- A/B Switcher, Vídeo, Mudo, Link Externo e Fechar -->
        <div class="flex items-center justify-end gap-1.5 sm:gap-2 shrink-0">
          {#if canSwitchAB && onSwitchSource}
            <div class="hidden sm:inline-flex items-center rounded-lg bg-zinc-950 border border-zinc-800 p-0.5 text-[11px] font-semibold mr-1">
              <button
                type="button"
                onclick={() => onSwitchSource?.('spotify')}
                class="px-2.5 py-1 rounded-md transition cursor-pointer {audioState.source === 'spotify' ? 'bg-emerald-500 text-black' : 'text-zinc-400 hover:text-white'}"
                title="Alternar para versão do Spotify"
              >
                Spotify
              </button>
              <button
                type="button"
                onclick={() => onSwitchSource?.('ytmusic')}
                class="px-2.5 py-1 rounded-md transition cursor-pointer {audioState.source === 'ytmusic' ? 'bg-red-600 text-white' : 'text-zinc-400 hover:text-white'}"
                title="Alternar para versão do YouTube Music"
              >
                YouTube
              </button>
            </div>
          {/if}

          <button
            type="button"
            onclick={handleToggleMute}
            class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition cursor-pointer"
            title={isMuted ? 'Ativar som' : 'Silenciar'}
          >
            {#if isMuted}
              <VolumeX class="w-4 h-4 text-red-400" />
            {:else}
              <Volume2 class="w-4 h-4" />
            {/if}
          </button>

          {#if audioState.source === 'ytmusic'}
            <button
              type="button"
              onclick={() => {
                showVideo = !showVideo;
              }}
              class="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[11px] font-medium rounded-lg border transition cursor-pointer {showVideo
                ? 'bg-red-500/15 border-red-500/40 text-red-300'
                : 'bg-zinc-800 border-zinc-700 text-zinc-300 hover:text-white hover:bg-zinc-700'}"
              title={showVideo ? 'Ocultar vídeo' : 'Mostrar vídeo do YouTube'}
            >
              {#if showVideo}
                <VideoOff class="w-3.5 h-3.5" />
              {:else}
                <Video class="w-3.5 h-3.5" />
              {/if}
              <span class="hidden md:inline">Vídeo</span>
            </button>
          {/if}

          {#if audioState.externalUrl}
            <a
              href={audioState.externalUrl}
              target="_blank"
              rel="noreferrer"
              class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition"
              title="Abrir faixa na plataforma"
            >
              <ExternalLink class="w-4 h-4" />
            </a>
          {/if}

          <button
            type="button"
            onclick={onClose}
            class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition cursor-pointer"
            title="Fechar player"
          >
            <X class="w-4 h-4" />
          </button>
        </div>
      {/if}
    </div>
  </div>
{/if}
