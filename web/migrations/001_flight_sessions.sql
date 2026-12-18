create table if not exists flight_sessions (
  id text primary key,
  owner_sub text not null,
  host_stage text not null default 'local',
  seed bigint not null,
  mode text not null,
  game_stage integer not null default 4,
  started_at timestamptz,
  updated_at timestamptz not null default now(),
  summary jsonb not null,
  log jsonb not null
);

create index if not exists flight_sessions_owner_updated
  on flight_sessions (owner_sub, updated_at desc);
