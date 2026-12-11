-- Phase 7: one row per AI run started in public mode, for the per-address limit and the daily cap.
-- ip_key is an HMAC of the client address with a secret salt: no raw address is stored. Rows older than 2 days are
-- deleted as new ones arrive.

create table ai_starts (
    id bigserial primary key,
    ip_key text not null,
    at timestamptz not null default now()
);
create index ai_starts_key_at on ai_starts (ip_key, at);
create index ai_starts_at on ai_starts (at);
