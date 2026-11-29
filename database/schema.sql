-- Run this file first in the Supabase SQL Editor. No remote setup is automatic.
create extension if not exists pgcrypto;

create table if not exists public.devices (
  id uuid primary key default gen_random_uuid(),
  device_id varchar(64) not null unique check (device_id ~ '^[A-Za-z0-9][A-Za-z0-9_-]*$'),
  device_name varchar(120) not null,
  device_mode varchar(64) not null,
  api_key_hash varchar(64) not null unique check (api_key_hash ~ '^[0-9a-f]{64}$'),
  firmware_version varchar(64),
  hardware_version varchar(64),
  is_active boolean not null default true,
  last_seen timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.logs (
  id bigserial primary key,
  event_id uuid not null unique,
  device_id varchar(64) not null references public.devices(device_id) on update cascade on delete restrict,
  timestamp timestamptz not null,
  received_at timestamptz not null default now(),
  level varchar(8) not null check (level in ('ERROR','WARN','INFO','DEBUG','VERBOSE')),
  tag varchar(80) not null,
  task_name varchar(80),
  device_mode varchar(64) not null,
  message text not null check (char_length(message) between 1 and 4096),
  metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(metadata) = 'object')
);

create table if not exists public.admin_users (
  id uuid primary key default gen_random_uuid(),
  username varchar(100) not null unique,
  password_hash varchar(255) not null,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.audit_logs (
  id bigserial primary key,
  admin_username varchar(100) not null,
  action varchar(80) not null,
  target varchar(120),
  timestamp timestamptz not null default now(),
  metadata jsonb not null default '{}'::jsonb
);

-- Defense in depth. Direct SQL uses a restricted database role; no browser role has grants.
alter table public.devices enable row level security;
alter table public.logs enable row level security;
alter table public.admin_users enable row level security;
alter table public.audit_logs enable row level security;
revoke all on public.devices, public.logs, public.admin_users, public.audit_logs from anon, authenticated, service_role;
revoke all on sequence public.logs_id_seq, public.audit_logs_id_seq from anon, authenticated, service_role;

-- The role has no password initially. Set a strong password manually after running this script.
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'wms_app') then
    create role wms_app login;
  end if;
end $$;
grant usage on schema public to wms_app;
grant select, insert, update on public.devices to wms_app;
grant select, insert on public.logs to wms_app;
grant insert on public.audit_logs to wms_app;
grant select on public.admin_users to wms_app;
grant usage, select on sequence public.logs_id_seq, public.audit_logs_id_seq to wms_app;

-- Only the dedicated backend role can reach rows; browser roles have no grants or policies.
create policy wms_devices_backend on public.devices for all to wms_app using (true) with check (true);
create policy wms_logs_read_backend on public.logs for select to wms_app using (true);
create policy wms_logs_insert_backend on public.logs for insert to wms_app with check (true);
create policy wms_audit_insert_backend on public.audit_logs for insert to wms_app with check (true);
create policy wms_admin_read_backend on public.admin_users for select to wms_app using (true);
