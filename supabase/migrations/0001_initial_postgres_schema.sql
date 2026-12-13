-- Migration: 0001_initial_postgres_schema
-- Cria o schema completo multi-usuário do Syncify no Supabase PostgreSQL
-- com tipos recomendados, índices de FK e blindagem RLS / Data API.

create table if not exists public.app_settings (
  id smallint primary key default 1 check (id = 1),
  require_approval boolean not null default false,
  updated_at timestamptz not null default now()
);

insert into public.app_settings (id, require_approval)
values (1, false)
on conflict (id) do nothing;

create table if not exists public.users (
  id bigint generated always as identity primary key,
  spotify_user_id text not null unique,
  email text,
  display_name text not null,
  avatar_url text,
  role text not null default 'member' check (role in ('admin', 'member')),
  status text not null default 'approved' check (status in ('approved', 'pending', 'revoked')),
  auto_sync_enabled boolean not null default false,
  last_login_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.user_sessions (
  id bigint generated always as identity primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  token_hash text not null unique,
  user_agent text,
  expires_at timestamptz not null,
  revoked_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists idx_user_sessions_user_id on public.user_sessions(user_id);
create index if not exists idx_user_sessions_expires_at on public.user_sessions(expires_at);

create table if not exists public.platform_credentials (
  id bigint generated always as identity primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  service text not null check (service in ('spotify', 'ytmusic')),
  auth_type text not null default 'oauth' check (auth_type in ('oauth', 'headers')),
  access_token_enc text,
  refresh_token_enc text,
  raw_data_enc text,
  token_type text,
  expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, service)
);

create index if not exists idx_platform_credentials_user_id on public.platform_credentials(user_id);

create table if not exists public.linked_playlists (
  id bigint generated always as identity primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  name text not null,
  spotify_id text not null,
  ytmusic_id text not null,
  is_liked_mirror boolean not null default false,
  sync_enabled boolean not null default true,
  is_unlinked boolean not null default false,
  unlinked_reason text,
  spotify_track_count integer not null default 0,
  ytmusic_track_count integer not null default 0,
  last_synced_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_linked_playlists_user_id on public.linked_playlists(user_id);
create index if not exists idx_linked_playlists_sp_ytm on public.linked_playlists(user_id, spotify_id, ytmusic_id);

create table if not exists public.track_mappings (
  id bigint generated always as identity primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  spotify_track_id text,
  ytmusic_video_id text,
  title text not null,
  artist text not null,
  album text,
  duration_diff_sec double precision not null default 0.0,
  match_status text not null default 'EXACT',
  is_ignored boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_track_mappings_user_sp on public.track_mappings(user_id, spotify_track_id);
create index if not exists idx_track_mappings_user_ytm on public.track_mappings(user_id, ytmusic_video_id);

create table if not exists public.playlist_snapshots (
  id bigint generated always as identity primary key,
  linked_playlist_id bigint not null references public.linked_playlists(id) on delete cascade,
  platform text not null check (platform in ('spotify', 'ytmusic')),
  track_id text not null,
  position integer not null default 0,
  title text not null,
  artist text not null,
  album text,
  duration_ms integer not null default 0,
  preview_url text,
  image_url text,
  created_at timestamptz not null default now()
);

create index if not exists idx_snapshot_lookup on public.playlist_snapshots(linked_playlist_id, platform, track_id);

create table if not exists public.sync_logs (
  id bigint generated always as identity primary key,
  user_id bigint not null references public.users(id) on delete cascade,
  linked_playlist_id bigint references public.linked_playlists(id) on delete set null,
  level text not null default 'INFO',
  action text not null,
  platform text,
  track_name text,
  message text not null,
  created_at timestamptz not null default now()
);

create index if not exists idx_sync_logs_user_created on public.sync_logs(user_id, created_at desc);
create index if not exists idx_sync_logs_playlist_id on public.sync_logs(linked_playlist_id);

-- Blindagem Supabase Data API: RLS ativado + acesso público revogado em todas as tabelas
do $$
declare
  tbl text;
begin
  foreach tbl in array array[
    'app_settings',
    'users',
    'user_sessions',
    'platform_credentials',
    'linked_playlists',
    'track_mappings',
    'playlist_snapshots',
    'sync_logs'
  ] loop
    execute format('alter table public.%I enable row level security;', tbl);
    execute format('revoke all on table public.%I from anon, authenticated;', tbl);
  end loop;
end $$;
