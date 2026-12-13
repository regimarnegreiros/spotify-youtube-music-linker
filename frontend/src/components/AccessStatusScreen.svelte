<script lang="ts">
  import { Clock, ShieldAlert, RefreshCw, LogOut } from 'lucide-svelte';
  import type { UserSummary } from '../types';

  interface Props {
    user: UserSummary;
    onRefresh: () => void;
    onLogout: () => void;
  }

  let { user, onRefresh, onLogout }: Props = $props();

  let isRevoked = $derived(user.status === 'revoked');
</script>

<div class="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col items-center justify-center p-6">
  <div class="max-w-md w-full bg-zinc-900 border border-zinc-800 rounded-3xl p-7 sm:p-8 shadow-2xl text-center space-y-5">
    <div class="w-14 h-14 mx-auto rounded-2xl flex items-center justify-center {isRevoked ? 'bg-red-500/10 border border-red-500/30 text-red-400' : 'bg-amber-500/10 border border-amber-500/30 text-amber-400'}">
      {#if isRevoked}
        <ShieldAlert class="w-7 h-7" />
      {:else}
        <Clock class="w-7 h-7" />
      {/if}
    </div>

    <div class="space-y-2">
      <h1 class="text-xl font-bold text-white">
        {isRevoked ? 'Acesso revogado' : 'Aguardando aprovação'}
      </h1>
      <p class="text-xs text-zinc-400 leading-relaxed">
        {#if isRevoked}
          Olá, <strong class="text-zinc-200">{user.display_name}</strong>. Seu acesso ao Syncify foi revogado pelo administrador.
        {:else}
          Olá, <strong class="text-zinc-200">{user.display_name}</strong>! O modo privado está ativo neste momento. Assim que o administrador aprovar seu acesso, você poderá entrar normalmente.
        {/if}
      </p>
    </div>

    <div class="flex flex-col sm:flex-row gap-2.5 pt-2">
      <button
        type="button"
        onclick={onRefresh}
        class="flex-1 h-10 px-4 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-zinc-200 text-xs font-semibold border border-zinc-700 flex items-center justify-center gap-2 transition cursor-pointer"
      >
        <RefreshCw class="w-3.5 h-3.5" />
        <span>Verificar novamente</span>
      </button>

      <button
        type="button"
        onclick={onLogout}
        class="flex-1 h-10 px-4 rounded-xl bg-zinc-950 hover:bg-zinc-800 text-zinc-300 text-xs font-semibold border border-zinc-800 flex items-center justify-center gap-2 transition cursor-pointer"
      >
        <LogOut class="w-3.5 h-3.5" />
        <span>Sair</span>
      </button>
    </div>
  </div>
</div>
