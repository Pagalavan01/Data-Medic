-- DataMedic guest-scoped persistence. The API uses the service role only after
-- validating the anonymous Supabase JWT; browser access is limited by these policies.
create table if not exists public.dataset_sessions (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id),
  filename text not null,
  byte_size bigint not null,
  row_count bigint not null default 0,
  column_count integer not null default 0,
  active_version_id uuid,
  expires_at timestamptz not null default now() + interval '24 hours',
  created_at timestamptz not null default now()
);
create table if not exists public.dataset_versions (
  id uuid primary key default gen_random_uuid(), dataset_id uuid not null references public.dataset_sessions(id) on delete cascade,
  storage_path text not null, version_number integer not null, created_at timestamptz not null default now(), unique(dataset_id, version_number)
);
create table if not exists public.column_profiles (
  id uuid primary key default gen_random_uuid(), dataset_id uuid not null references public.dataset_sessions(id) on delete cascade,
  name text not null, inferred_type text not null, null_count bigint not null, unique_count bigint not null, statistics jsonb not null default '{}'::jsonb
);
create table if not exists public.issues (
  id uuid primary key default gen_random_uuid(), dataset_id uuid not null references public.dataset_sessions(id) on delete cascade,
  issue_type text not null, severity text not null check (severity in ('critical','warning','suggestion')),
  columns_affected text[] not null default '{}', issue_count bigint not null, evidence jsonb not null default '[]'::jsonb, explanation text not null, recommendation text not null
);
create table if not exists public.cleaning_operations (
  id uuid primary key default gen_random_uuid(), dataset_id uuid not null references public.dataset_sessions(id) on delete cascade,
  source_version_id uuid references public.dataset_versions(id), result_version_id uuid references public.dataset_versions(id),
  operation_type text not null, parameters jsonb not null default '{}'::jsonb, rows_affected bigint not null default 0, columns_affected integer not null default 0, created_at timestamptz not null default now()
);
create table if not exists public.exports (
  id uuid primary key default gen_random_uuid(), dataset_id uuid not null references public.dataset_sessions(id) on delete cascade,
  format text not null check (format in ('csv','txt')), filename text not null, storage_path text not null, created_at timestamptz not null default now()
);
alter table public.dataset_sessions enable row level security; alter table public.dataset_versions enable row level security;
alter table public.column_profiles enable row level security; alter table public.issues enable row level security;
alter table public.cleaning_operations enable row level security; alter table public.exports enable row level security;
create policy "guests own datasets" on public.dataset_sessions for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
create policy "guests access dataset versions" on public.dataset_versions for all using (exists(select 1 from public.dataset_sessions d where d.id=dataset_id and d.owner_id=auth.uid()));
create policy "guests access profiles" on public.column_profiles for all using (exists(select 1 from public.dataset_sessions d where d.id=dataset_id and d.owner_id=auth.uid()));
create policy "guests access issues" on public.issues for all using (exists(select 1 from public.dataset_sessions d where d.id=dataset_id and d.owner_id=auth.uid()));
create policy "guests access operations" on public.cleaning_operations for all using (exists(select 1 from public.dataset_sessions d where d.id=dataset_id and d.owner_id=auth.uid()));
create policy "guests access exports" on public.exports for all using (exists(select 1 from public.dataset_sessions d where d.id=dataset_id and d.owner_id=auth.uid()));
-- Create private buckets `datasets` and `exports` in the Supabase dashboard.
-- A daily scheduled function should delete rows/files whose expires_at < now().
