create schema if not exists extensions;
create extension if not exists vector with schema extensions;

create table if not exists public.profiles (
    id uuid primary key references auth.users (id) on delete cascade,
    email text,
    display_name text,
    created_at timestamptz not null default now()
);

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
    insert into public.profiles (id, email, display_name)
    values (
        new.id,
        new.email,
        coalesce(new.raw_user_meta_data ->> 'display_name', '')
    )
    on conflict (id) do nothing;
    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
after insert on auth.users
for each row execute procedure public.handle_new_user();

create table if not exists public.papers (
    id uuid primary key default gen_random_uuid(),
    source text not null,
    external_id text not null,
    doi text,
    title text not null default '',
    authors jsonb not null default '[]'::jsonb,
    abstract text,
    year integer,
    venue text,
    citation_count integer,
    pdf_url text,
    landing_url text,
    referenced_works jsonb not null default '[]'::jsonb,
    raw jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    constraint papers_source_external_id_key unique (source, external_id)
);

create index if not exists papers_doi_idx on public.papers (doi);

create table if not exists public.search_history (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    query text not null,
    filters jsonb not null default '{}'::jsonb,
    result_count integer not null default 0,
    created_at timestamptz not null default now()
);

create table if not exists public.saved_papers (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    paper_id uuid not null references public.papers (id) on delete cascade,
    notes text,
    ingest_status text not null default 'pending'
        check (ingest_status in ('pending', 'processing', 'ready', 'abstract_only', 'failed')),
    saved_at timestamptz not null default now(),
    constraint saved_papers_user_paper_key unique (user_id, paper_id)
);

create table if not exists public.chunks (
    id uuid primary key default gen_random_uuid(),
    paper_id uuid not null references public.papers (id) on delete cascade,
    chunk_index integer not null,
    page_number integer,
    content text not null,
    embedding extensions.vector(768),
    created_at timestamptz not null default now(),
    constraint chunks_paper_chunk_index_key unique (paper_id, chunk_index)
);

create index if not exists chunks_embedding_hnsw_idx
    on public.chunks using hnsw (embedding extensions.vector_cosine_ops);

create table if not exists public.chat_sessions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    title text not null default 'New chat',
    paper_ids uuid[] not null default '{}',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.chat_messages (
    id uuid primary key default gen_random_uuid(),
    session_id uuid not null references public.chat_sessions (id) on delete cascade,
    user_id uuid not null references auth.users (id) on delete cascade,
    role text not null check (role in ('user', 'assistant', 'system', 'tool')),
    content text not null,
    citations jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now(),
    meta jsonb not null default '{}'::jsonb
);

alter table public.chat_sessions
    add column if not exists updated_at timestamptz not null default now();
alter table public.chat_messages
    add column if not exists meta jsonb not null default '{}'::jsonb;
alter table public.chat_messages
    drop constraint if exists chat_messages_session_id_fkey;
alter table public.chat_messages
    add constraint chat_messages_session_id_fkey
    foreign key (session_id) references public.chat_sessions (id) on delete cascade;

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

create table if not exists public.paper_concepts (
    paper_id uuid primary key references public.papers (id) on delete cascade,
    concepts jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

alter table public.profiles enable row level security;
alter table public.papers enable row level security;
alter table public.search_history enable row level security;
alter table public.saved_papers enable row level security;
alter table public.chunks enable row level security;
alter table public.chat_sessions enable row level security;
alter table public.chat_messages enable row level security;
alter table public.workspace_items enable row level security;
alter table public.paper_concepts enable row level security;

drop policy if exists profiles_owner_all on public.profiles;
create policy profiles_owner_all on public.profiles
    for all to authenticated
    using (id = (select auth.uid()))
    with check (id = (select auth.uid()));

drop policy if exists papers_authenticated_select on public.papers;
create policy papers_authenticated_select on public.papers
    for select to authenticated
    using (true)
;
drop policy if exists papers_authenticated_insert on public.papers;
create policy papers_authenticated_insert on public.papers
    for insert to authenticated
    with check (true);
drop policy if exists papers_authenticated_update on public.papers;
create policy papers_authenticated_update on public.papers
    for update to authenticated
    using (true)
    with check (true);

drop policy if exists search_history_owner_all on public.search_history;
create policy search_history_owner_all on public.search_history
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

drop policy if exists saved_papers_owner_all on public.saved_papers;
create policy saved_papers_owner_all on public.saved_papers
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

drop policy if exists chunks_authenticated_select on public.chunks;
create policy chunks_authenticated_select on public.chunks
    for select to authenticated
    using (true)
;
drop policy if exists chunks_authenticated_insert on public.chunks;
create policy chunks_authenticated_insert on public.chunks
    for insert to authenticated
    with check (true);
drop policy if exists chunks_authenticated_update on public.chunks;
create policy chunks_authenticated_update on public.chunks
    for update to authenticated
    using (true)
    with check (true);
drop policy if exists chunks_authenticated_delete on public.chunks;
drop policy if exists chunks_saved_paper_owner_delete on public.chunks;
create policy chunks_saved_paper_owner_delete on public.chunks
    for delete to authenticated
    using (
        exists (
            select 1
            from public.saved_papers as saved
            where saved.paper_id = chunks.paper_id
              and saved.user_id = (select auth.uid())
        )
    );

drop policy if exists chat_sessions_owner_all on public.chat_sessions;
create policy chat_sessions_owner_all on public.chat_sessions
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

drop policy if exists chat_messages_owner_all on public.chat_messages;
create policy chat_messages_owner_all on public.chat_messages
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

drop policy if exists workspace_items_owner_all on public.workspace_items;
create policy workspace_items_owner_all on public.workspace_items
    for all to authenticated
    using (user_id = (select auth.uid()))
    with check (user_id = (select auth.uid()));

drop policy if exists paper_concepts_authenticated_select on public.paper_concepts;
create policy paper_concepts_authenticated_select on public.paper_concepts
    for select to authenticated
    using (true)
;
drop policy if exists paper_concepts_authenticated_insert on public.paper_concepts;
create policy paper_concepts_authenticated_insert on public.paper_concepts
    for insert to authenticated
    with check (true);
drop policy if exists paper_concepts_authenticated_update on public.paper_concepts;
create policy paper_concepts_authenticated_update on public.paper_concepts
    for update to authenticated
    using (true)
    with check (true);

create or replace function public.match_chunks(
    query_embedding extensions.vector(768),
    match_count integer,
    paper_ids uuid[]
)
returns table (
    id uuid,
    paper_id uuid,
    page_number integer,
    content text,
    similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
    select
        c.id,
        c.paper_id,
        c.page_number,
        c.content,
        1 - (c.embedding <=> query_embedding) as similarity
    from public.chunks as c
    where c.embedding is not null
      and c.paper_id = any (paper_ids)
    order by c.embedding <=> query_embedding
    limit greatest(match_count, 0);
$$;
