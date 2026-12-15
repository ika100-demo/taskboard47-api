# ADR-001: Postgres task storage

**Status:** Proposed (2026-12-15)

## Context

Spec 002 moves tasks from process memory into the system's Postgres database (`DATABASE_URL`, provided by the gitops entry), because restarts, redeploys and a second replica lost or split them. The service runs with two replicas that may start at the same time, must start and answer `/health` without a database, must answer 503 within 3 s while the database is unreachable, and must recover without a restart. The data model is one small table with two statements. Whatever is chosen here becomes the pattern for every later table in this service.

## Decision

Persist service data in Postgres via psycopg 3 with plain SQL; the service creates its schema idempotently under an advisory lock on first connection; no ORM or migration tool

- Driver `psycopg[binary]` (bundles libpq, so the slim runtime image needs no apt package).
- Schema DDL runs in one transaction after `SELECT pg_advisory_xact_lock(<constant>)`, using `CREATE TABLE IF NOT EXISTS`, so instances that start at once serialize instead of racing on the catalog.
- The connection comes from `DATABASE_URL` only; the `PG*` variables are not read.
- Connectivity errors (`OperationalError`, `InterfaceError`) map to one `DatabaseUnavailable` exception, which the app answers with 503.

## Consequences

- No ORM or migration tooling to learn, pin or audit, and no separate migration job in the gitops repo.
- Only additive, idempotent schema changes (`IF NOT EXISTS`, nullable columns) work this way. The first destructive or data-moving change needs a real migration tool (Alembic or a versioned SQL runner) and a new ADR that supersedes this one.
- The database user needs `CREATE` on its schema at runtime.
- SQL lives in the store module and must use bound parameters, never string formatting.
