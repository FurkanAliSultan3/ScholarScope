create table if not exists public.workspace_items (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    type text not null check (type in ('compare', 'merge', 'gaps', 'theory', 'hub')),
    title text not null,
    paper_ids uuid[] not null default '{}',
    result jsonb not null default '{}'::jsonb,
    summary text not null default '',
    created_at timestamptz not null default now()
);

create index if not exists workspace_items_user_created_idx
    on public.workspace_items (user_id, created_at desc);

alter table public.workspace_items enable row level security;
drop policy if exists workspace_items_owner_all on public.workspace_items;
create policy workspace_items_owner_all on public.workspace_items
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

alter table public.chat_sessions
    add column if not exists updated_at timestamptz not null default now();
alter table public.chat_messages
    add column if not exists meta jsonb not null default '{}'::jsonb;

alter table public.chat_messages
    drop constraint if exists chat_messages_session_id_fkey;
alter table public.chat_messages
    add constraint chat_messages_session_id_fkey
    foreign key (session_id) references public.chat_sessions (id) on delete cascade;
