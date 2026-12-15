# Architecture decision records

| ADR | Decision |
|---|---|
| [001](001-postgres-task-storage.md) | Persist service data in Postgres via psycopg 3 with plain SQL; the service creates its schema idempotently under an advisory lock on first connection; no ORM or migration tool |
