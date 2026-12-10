-- Phase 6: files, runs (the job queue), events (the trace), questions; the Postgres ledger and recordings.
-- No column holds document text except questions.text, which the user wrote.

create table files (
    id text primary key,
    sha256 text not null unique,
    name text not null,
    size bigint not null,
    stored_path text not null,
    created_at timestamptz not null default now()
);

create table runs (
    id text primary key,
    file_id text not null references files (id),
    options jsonb not null,
    idempotency_key text not null unique,
    reuse_document_of text references runs (id),
    state text not null default 'queued' check (state in ('queued', 'running', 'done', 'failed')),
    attempts int not null default 0,
    next_attempt_at timestamptz not null default now(),
    lease_until timestamptz,
    created_at timestamptz not null default now(),
    finished_at timestamptz,
    result jsonb,
    error_code text
);
create index runs_claim on runs (state, next_attempt_at);

create table events (
    id bigserial primary key,
    run_id text not null references runs (id),
    step text not null,
    kind text not null check (kind in ('started', 'finished', 'failed', 'skipped')),
    at timestamptz not null default now(),
    ms int not null default 0,
    cost_usd numeric(12, 6) not null default 0,
    ai_calls int not null default 0,
    code text
);
create index events_run on events (run_id, id);

create table questions (
    id bigserial primary key,
    run_id text not null references runs (id),
    position int not null,
    text text not null,
    answer_type text not null default 'auto'
);

create table ledger (
    id bigserial primary key,
    at timestamptz not null default now(),
    kind text not null check (kind in ('reserve', 'settle')),
    reservation text not null,
    usd numeric(12, 6) not null,
    note text not null default ''
);
create index ledger_reservation on ledger (reservation);

create table recordings (
    key text primary key,
    saved jsonb not null
);

create table workers (
    id text primary key,
    seen_at timestamptz not null default now()
);
