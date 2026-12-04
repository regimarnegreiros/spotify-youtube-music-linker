<script lang="ts">
  import { Play, Pause, X, Volume2 } from 'lucide-svelte';
  import type { AudioPlaybackState } from '../types';

  interface Props {
    audioState: AudioPlaybackState;
    onTogglePlay: () => void;
    onClose: () => void;
  }

  let { audioState, onTogglePlay, onClose }: Props = $props();

  let audioElement: HTMLAudioElement | null = $state(null);

  // Efeito Svelte 5 para coordenar o elemento de áudio do Spotify
  $effect(() => {
    if (audioElement) {
      if (audioState.source === 'spotify' && audioState.audioUrl && audioState.isPlaying) {
        audioElement.play().catch(e => console.log('Audio autoplay prevented', e));
      } else {
        audioElement.pause();
      }
    }
  });
</script>

{#if audioState.trackId}
  <!-- Audio element oculto para preview do Spotify -->
  {#if audioState.source === 'spotify' && audioState.audioUrl}
    <audio
      bind:this={audioElement}
      src={audioState.audioUrl}
      onended={onTogglePlay}
      class="hidden"
    ></audio>
  {/if}

  <!-- Floating Bottom Player Bar -->
  <div class="fixed bottom-0 inset-x-0 z-40 bg-zinc-900/95 backdrop-blur-md border-t border-zinc-800 px-4 sm:px-6 py-2.5 sm:py-3 shadow-2xl transition-all">
    <div class="max-w-7xl mx-auto flex items-center justify-between gap-3 sm:gap-4">
      <!-- Info da Faixa Atual -->
      <div class="flex items-center gap-2.5 sm:gap-3.5 min-w-0 flex-1">
        <!-- Badge da Plataforma -->
        <div class="w-9 h-9 sm:w-10 sm:h-10 rounded-xl overflow-hidden shrink-0 relative bg-zinc-800 flex items-center justify-center">
          {#if audioState.imageUrl}
            <img src={audioState.imageUrl} alt={audioState.title} class="w-full h-full object-cover" />
          {:else}
            <Volume2 class="w-5 h-5 text-zinc-400" />
          {/if}
          <!-- Selo pequeno da plataforma -->
          <div class="absolute -bottom-1 -right-1 w-4 h-4 rounded-full flex items-center justify-center {audioState.source === 'spotify' ? 'bg-emerald-500 text-black' : 'bg-red-500 text-white'}">
            <span class="text-[9px] font-bold">{audioState.source === 'spotify' ? 'S' : 'Y'}</span>
          </div>
        </div>

        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-2">
            <span class="text-xs font-semibold text-white truncate">{audioState.title}</span>
            <span class="hidden sm:inline-block text-[10px] px-1.5 py-0.5 rounded font-medium whitespace-nowrap {audioState.source === 'spotify' ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' : 'bg-red-500/20 text-red-400 border border-red-500/30'}">
              {audioState.source === 'spotify' ? 'Spotify Preview' : 'YouTube Music Áudio'}
            </span>
          </div>
          <p class="text-[11px] text-zinc-400 truncate">{audioState.artist}</p>
        </div>
      </div>

      <!-- YouTube IFrame Player (Minimizado/Embutido quando tocando YouTube) -->
      {#if audioState.source === 'ytmusic' && audioState.videoId}
        <div class="hidden sm:block rounded-lg overflow-hidden border border-zinc-800 bg-black shrink-0">
          <iframe
            src="https://www.youtube-nocookie.com/embed/{audioState.videoId}?autoplay=1&enablejsapi=1"
            title="YouTube Audio Preview"
            class="w-48 h-12"
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          ></iframe>
        </div>
      {/if}

      <!-- Controles Centrais -->
      <div class="flex items-center gap-3">
        <!-- Indicador animado de reprodução -->
        {#if audioState.isPlaying}
          <div class="hidden md:flex items-center gap-0.5 h-4">
            <span class="w-1 h-3 bg-emerald-400 rounded-full animate-bounce"></span>
            <span class="w-1 h-4 bg-emerald-400 rounded-full animate-bounce [animation-delay:0.15s]"></span>
            <span class="w-1 h-2 bg-emerald-400 rounded-full animate-bounce [animation-delay:0.3s]"></span>
          </div>
        {/if}

        <button
          onclick={onTogglePlay}
          class="w-10 h-10 rounded-full flex items-center justify-center transition {audioState.source === 'spotify' ? 'bg-emerald-500 hover:bg-emerald-400 text-black' : 'bg-red-600 hover:bg-red-500 text-white'} shadow-lg"
          title={audioState.isPlaying ? 'Pausar' : 'Reproduzir'}
        >
          {#if audioState.isPlaying}
            <Pause class="w-5 h-5 fill-current" />
          {:else}
            <Play class="w-5 h-5 fill-current ml-0.5" />
          {/if}
        </button>

        <button
          onclick={onClose}
          class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition"
          title="Fechar player"
        >
          <X class="w-4 h-4" />
        </button>
      </div>
    </div>
  </div>
{/if}
