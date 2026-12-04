<script lang="ts">
  import { X, CheckCircle, AlertTriangle, AlertCircle, Info, RefreshCw } from 'lucide-svelte';
  import type { SyncLogItem } from '../types';

  interface Props {
    logs: SyncLogItem[];
    onClose: () => void;
    onRefresh: () => void;
  }

  let { logs, onClose, onRefresh }: Props = $props();
</script>

<div class="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
  <div class="bg-zinc-900 border border-zinc-800 rounded-2xl max-w-3xl w-full p-6 shadow-2xl flex flex-col max-h-[85vh]">
    <!-- Header -->
    <div class="flex items-center justify-between pb-4 border-b border-zinc-800 shrink-0">
      <div>
        <h3 class="text-base font-bold text-white flex items-center gap-2">
          Logs de Auditoria e Sincronização
        </h3>
        <p class="text-xs text-zinc-400 mt-0.5">
          Registro em tempo real de adições, remoções e status das plataformas.
        </p>
      </div>

      <div class="flex items-center gap-2">
        <button
          onclick={onRefresh}
          class="p-2 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition"
          title="Recarregar logs"
        >
          <RefreshCw class="w-4 h-4" />
        </button>
        <button onclick={onClose} class="text-zinc-400 hover:text-white p-2 rounded-lg hover:bg-zinc-800">
          <X class="w-5 h-5" />
        </button>
      </div>
    </div>

    <!-- Lista de Logs -->
    <div class="overflow-y-auto flex-1 divide-y divide-zinc-800/60 py-2 pr-1 font-mono text-xs">
      {#each logs as log (log.id || Math.random())}
        <div class="py-2.5 flex items-start gap-3 hover:bg-zinc-800/30 px-2 rounded-lg transition">
          <!-- Ícone do Nível -->
          <div class="mt-0.5 shrink-0">
            {#if log.level === 'SUCCESS'}
              <CheckCircle class="w-4 h-4 text-emerald-400" />
            {:else if log.level === 'WARN'}
              <AlertTriangle class="w-4 h-4 text-amber-400" />
            {:else if log.level === 'ERROR'}
              <AlertCircle class="w-4 h-4 text-red-400" />
            {:else}
              <Info class="w-4 h-4 text-cyan-400" />
            {/if}
          </div>

          <!-- Mensagem e Detalhes -->
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <span class="text-[10px] text-zinc-500 font-sans font-medium">{log.time || log.created_at?.slice(11, 19) || ''}</span>
              <span class="px-1.5 py-0.2 rounded text-[10px] font-semibold uppercase {log.level === 'SUCCESS' ? 'bg-emerald-500/10 text-emerald-400' : log.level === 'WARN' ? 'bg-amber-500/10 text-amber-400' : log.level === 'ERROR' ? 'bg-red-500/10 text-red-400' : 'bg-cyan-500/10 text-cyan-400'}">
                {log.action}
              </span>
              {#if log.platform}
                <span class="text-[10px] text-zinc-400 font-sans font-medium">[{log.platform.toUpperCase()}]</span>
              {/if}
            </div>
            <p class="text-xs text-zinc-200 mt-1 font-sans leading-relaxed">{log.message}</p>
          </div>
        </div>
      {/each}

      {#if logs.length === 0}
        <div class="p-12 text-center text-zinc-500 text-xs font-sans">
          Nenhum log registrado ainda. As operações de sincronização aparecerão aqui.
        </div>
      {/if}
    </div>
  </div>
</div>
