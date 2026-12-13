<script lang="ts">
  import { onMount } from 'svelte';
  import { ArrowLeft, Shield, Lock, Globe, CheckCircle2, Ban, RefreshCw, Users } from 'lucide-svelte';
  import { api } from '../api/client';
  import type { AdminOverviewResponse } from '../types';

  interface Props {
    currentUserId: number;
    onBack: () => void;
  }

  let { currentUserId, onBack }: Props = $props();

  let overview = $state<AdminOverviewResponse | null>(null);
  let loading = $state(true);
  let savingSetting = $state(false);
  let updatingUserId = $state<number | null>(null);
  let errorMsg = $state<string | null>(null);

  onMount(() => {
    loadOverview();
  });

  async function loadOverview() {
    loading = true;
    errorMsg = null;
    try {
      overview = await api.getAdminOverview();
    } catch (e: any) {
      errorMsg = e?.message || 'Erro ao carregar dados administrativos.';
    } finally {
      loading = false;
    }
  }

  async function toggleAccessMode() {
    if (!overview || savingSetting) return;
    savingSetting = true;
    errorMsg = null;
    try {
      const nextVal = !overview.require_approval;
      await api.updateAdminSettings(nextVal);
      overview = { ...overview, require_approval: nextVal };
    } catch (e: any) {
      errorMsg = e?.message || 'Falha ao alterar o modo de acesso.';
    } finally {
      savingSetting = false;
    }
  }

  async function setUserStatus(userId: number, status: 'approved' | 'revoked') {
    if (updatingUserId !== null) return;
    updatingUserId = userId;
    errorMsg = null;
    try {
      await api.updateAdminUserStatus(userId, status);
      if (overview) {
        overview = {
          ...overview,
          users: overview.users.map((u) => (u.id === userId ? { ...u, status } : u))
        };
      }
    } catch (e: any) {
      errorMsg = e?.message || 'Falha ao atualizar acesso do usuário.';
    } finally {
      updatingUserId = null;
    }
  }

  function formatDate(iso?: string | null) {
    if (!iso) return '—';
    try {
      return new Date(iso).toLocaleString('pt-BR', {
        dateStyle: 'short',
        timeStyle: 'short'
      });
    } catch {
      return '—';
    }
  }
</script>

<div class="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col">
  <header class="border-b border-zinc-800 bg-zinc-900/90 backdrop-blur sticky top-0 z-30 px-4 sm:px-6 py-3.5">
    <div class="max-w-6xl mx-auto flex items-center justify-between gap-3">
      <div class="flex items-center gap-3 min-w-0">
        <div class="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center shrink-0">
          <Shield class="w-4 h-4 text-amber-400" />
        </div>
        <div class="min-w-0">
          <h1 class="text-base sm:text-lg font-bold text-white truncate">Painel Administrativo</h1>
          <p class="text-xs text-zinc-400 hidden sm:block">Gerenciamento isolado de acesso e usuários (/admin)</p>
        </div>
      </div>

      <div class="flex items-center gap-2 shrink-0">
        <button
          type="button"
          onclick={loadOverview}
          disabled={loading}
          class="h-9 px-3 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white border border-zinc-700 text-xs font-medium inline-flex items-center gap-2 transition cursor-pointer whitespace-nowrap"
        >
          <RefreshCw class="w-3.5 h-3.5 {loading ? 'animate-spin' : ''}" />
          <span class="hidden sm:inline">Atualizar</span>
        </button>

        <button
          type="button"
          onclick={onBack}
          class="h-9 px-3.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center gap-2 transition cursor-pointer whitespace-nowrap"
        >
          <ArrowLeft class="w-3.5 h-3.5" />
          <span>Voltar ao Syncify</span>
        </button>
      </div>
    </div>
  </header>

  <main class="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 py-6 sm:py-8 space-y-6">
    {#if errorMsg}
      <div class="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300">
        {errorMsg}
      </div>
    {/if}

    {#if loading && !overview}
      <div class="p-8 rounded-2xl bg-zinc-900 border border-zinc-800 text-center text-sm text-zinc-400">
        Carregando configurações administrativas...
      </div>
    {:else if overview}
      <!-- Controle Global de Acesso -->
      <div class="p-5 sm:p-6 rounded-2xl bg-zinc-900 border border-zinc-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div class="flex items-start gap-3.5">
          <div class="w-10 h-10 rounded-xl flex items-center justify-center shrink-0 {overview.require_approval ? 'bg-amber-500/10 border border-amber-500/30 text-amber-400' : 'bg-emerald-500/10 border border-emerald-500/30 text-emerald-400'}">
            {#if overview.require_approval}
              <Lock class="w-5 h-5" />
            {:else}
              <Globe class="w-5 h-5" />
            {/if}
          </div>
          <div class="space-y-1">
            <div class="flex items-center gap-2">
              <h2 class="text-sm font-semibold text-white">Modo de Acesso ao Site</h2>
              <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold border {overview.require_approval ? 'bg-amber-500/10 text-amber-400 border-amber-500/30' : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'}">
                {overview.require_approval ? 'Privado (Exige aprovação)' : 'Aberto'}
              </span>
            </div>
            <p class="text-xs text-zinc-400 max-w-2xl leading-relaxed">
              {#if overview.require_approval}
                Novos usuários que fizerem login via Spotify entram como <strong class="text-zinc-200">Pendentes</strong> e só acessam o painel após sua aprovação manual abaixo.
              {:else}
                Qualquer usuário autorizado no app Spotify pode entrar imediatamente, e você pode revogar o acesso de qualquer conta a qualquer momento.
              {/if}
            </p>
          </div>
        </div>

        <button
          type="button"
          onclick={toggleAccessMode}
          disabled={savingSetting}
          class="h-10 px-4 rounded-xl text-xs font-semibold border transition cursor-pointer whitespace-nowrap shrink-0 {overview.require_approval ? 'bg-emerald-600 hover:bg-emerald-500 border-emerald-500 text-white' : 'bg-amber-500/15 hover:bg-amber-500/25 border-amber-500/40 text-amber-300'}"
        >
          {savingSetting
            ? 'Salvando...'
            : (overview.require_approval ? 'Mudar para Modo Aberto' : 'Mudar para Modo Privado')}
        </button>
      </div>

      <!-- Lista de Usuários -->
      <div class="rounded-2xl bg-zinc-900 border border-zinc-800 overflow-hidden">
        <div class="px-5 py-4 border-b border-zinc-800 flex items-center justify-between">
          <div class="flex items-center gap-2">
            <Users class="w-4 h-4 text-zinc-400" />
            <h2 class="text-sm font-semibold text-white">Usuários Cadastrados ({overview.users.length})</h2>
          </div>
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-left text-xs min-w-[720px]">
            <thead class="bg-zinc-950/60 text-zinc-400 uppercase tracking-wider text-[11px] border-b border-zinc-800">
              <tr>
                <th class="py-3 px-4">Usuário</th>
                <th class="py-3 px-4">Papel</th>
                <th class="py-3 px-4">Status</th>
                <th class="py-3 px-4 text-center">Auto Diário</th>
                <th class="py-3 px-4 text-center">Playlists</th>
                <th class="py-3 px-4">Último Login</th>
                <th class="py-3 px-4 text-right">Ações</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-zinc-800/80">
              {#each overview.users as u (u.id)}
                <tr class="hover:bg-zinc-800/30 transition">
                  <td class="py-3.5 px-4">
                    <div class="flex items-center gap-3">
                      {#if u.avatar_url}
                        <img src={u.avatar_url} alt={u.display_name} class="w-8 h-8 rounded-full object-cover border border-zinc-700 shrink-0" />
                      {:else}
                        <div class="w-8 h-8 rounded-full bg-zinc-800 border border-zinc-700 flex items-center justify-center text-xs font-bold text-zinc-300 shrink-0">
                          {u.display_name.slice(0, 1).toUpperCase()}
                        </div>
                      {/if}
                      <div class="min-w-0">
                        <div class="font-semibold text-white truncate max-w-[200px]">{u.display_name}</div>
                        <div class="text-[11px] text-zinc-400 truncate max-w-[220px]">{u.email || u.spotify_user_id}</div>
                      </div>
                    </div>
                  </td>

                  <td class="py-3.5 px-4">
                    {#if u.role === 'admin'}
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/30">
                        Admin
                      </span>
                    {:else}
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-800 text-zinc-300 border border-zinc-700">
                        Membro
                      </span>
                    {/if}
                  </td>

                  <td class="py-3.5 px-4">
                    {#if u.status === 'approved'}
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                        Ativo
                      </span>
                    {:else if u.status === 'pending'}
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/30">
                        Pendente
                      </span>
                    {:else}
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-red-500/10 text-red-400 border border-red-500/30">
                        Revogado
                      </span>
                    {/if}
                  </td>

                  <td class="py-3.5 px-4 text-center text-zinc-300">
                    {u.auto_sync_enabled ? 'Ativado' : 'Manual'}
                  </td>

                  <td class="py-3.5 px-4 text-center font-mono text-zinc-300">
                    {u.playlist_count}
                  </td>

                  <td class="py-3.5 px-4 text-zinc-400">
                    {formatDate(u.last_login_at)}
                  </td>

                  <td class="py-3.5 px-4 text-right">
                    {#if u.id === currentUserId}
                      <span class="text-[11px] text-zinc-500 italic">Sua conta</span>
                    {:else}
                      <div class="inline-flex items-center gap-2">
                        {#if u.status !== 'approved'}
                          <button
                            type="button"
                            onclick={() => setUserStatus(u.id, 'approved')}
                            disabled={updatingUserId === u.id}
                            class="h-8 px-3 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/40 text-xs font-medium inline-flex items-center gap-1.5 transition cursor-pointer"
                          >
                            <CheckCircle2 class="w-3.5 h-3.5" />
                            <span>Aprovar</span>
                          </button>
                        {/if}

                        {#if u.status !== 'revoked'}
                          <button
                            type="button"
                            onclick={() => setUserStatus(u.id, 'revoked')}
                            disabled={updatingUserId === u.id}
                            class="h-8 px-3 rounded-lg bg-red-500/10 hover:bg-red-500/20 text-red-300 border border-red-500/30 text-xs font-medium inline-flex items-center gap-1.5 transition cursor-pointer"
                          >
                            <Ban class="w-3.5 h-3.5" />
                            <span>Revogar</span>
                          </button>
                        {/if}
                      </div>
                    {/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </div>
    {/if}
  </main>
</div>
