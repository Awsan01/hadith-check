-- Run once by the PostgreSQL superuser when the database is created
-- (mounted into /docker-entrypoint-initdb.d by the compose file).
-- The application role then needs no superuser rights.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS vector;
