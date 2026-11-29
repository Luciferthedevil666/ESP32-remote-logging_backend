-- Run after schema.sql. The UNIQUE constraints already index event_id and device_id.
create index if not exists logs_timestamp_desc_idx on public.logs (timestamp desc, id desc);
create index if not exists logs_device_timestamp_idx on public.logs (device_id, timestamp desc, id desc);
create index if not exists logs_level_timestamp_idx on public.logs (level, timestamp desc);
create index if not exists logs_tag_timestamp_idx on public.logs (tag, timestamp desc);
create index if not exists logs_received_at_idx on public.logs (received_at desc);
create index if not exists devices_last_seen_idx on public.devices (last_seen desc);
create index if not exists audit_logs_timestamp_idx on public.audit_logs (timestamp desc);
