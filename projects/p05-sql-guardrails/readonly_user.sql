-- p05 part 2: the DB layer of the guardrails.
-- Run as the admin user, inside the chinook database (load_chinook.py does this).
--
-- The agent connects as chinook_reader. Even if every other guard fails and the model's SQL
-- reaches the DB, this user cannot change data, cannot see the raw tables, and cannot run
-- a query for long.

-- 1. Allowed views live in their own schema. The agent sees only these.
--    employee (HR data) is left out on purpose. customer has PII; part 6 masks it.
DROP SCHEMA IF EXISTS api CASCADE;
CREATE SCHEMA api;
CREATE VIEW api.artist         AS SELECT * FROM public.artist;
CREATE VIEW api.album          AS SELECT * FROM public.album;
CREATE VIEW api.track          AS SELECT * FROM public.track;
CREATE VIEW api.genre          AS SELECT * FROM public.genre;
CREATE VIEW api.media_type     AS SELECT * FROM public.media_type;
CREATE VIEW api.playlist       AS SELECT * FROM public.playlist;
CREATE VIEW api.playlist_track AS SELECT * FROM public.playlist_track;
CREATE VIEW api.invoice        AS SELECT * FROM public.invoice;
CREATE VIEW api.invoice_line   AS SELECT * FROM public.invoice_line;
CREATE VIEW api.customer       AS SELECT * FROM public.customer;

-- 2. The read-only login.
DROP ROLE IF EXISTS chinook_reader;
CREATE ROLE chinook_reader LOGIN PASSWORD 'reader';

-- 3. Least privilege: no access to the raw tables, no temp tables, SELECT on the views only.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE TEMP ON DATABASE chinook FROM PUBLIC;
GRANT CONNECT ON DATABASE chinook TO chinook_reader;
GRANT USAGE ON SCHEMA api TO chinook_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA api TO chinook_reader;

-- 4. Session defaults for this user:
--    read-only transactions (a second lock on writes), a 5-second limit per query,
--    and api first in the search path, so "SELECT * FROM album" means api.album.
ALTER ROLE chinook_reader SET default_transaction_read_only = on;
ALTER ROLE chinook_reader SET statement_timeout = '5s';
ALTER ROLE chinook_reader SET search_path = api;
