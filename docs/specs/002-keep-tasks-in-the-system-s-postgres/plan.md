---
spec_id: 002-keep-tasks-in-the-system-s-postgres
shape: service-python
spec_hash: abd3080641f8
summary: Persist tasks in the system's Postgres (psycopg 3, per-request connection), 503 and not-ready while it is down
tasks:
  - id: t1
    title: Add psycopg and a test Postgres to the toolchain
    files: [pyproject.toml, uv.lock, devbox.json, devbox.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Extract task models, add TaskRepository protocol and DatabaseUnavailable handling
    files: [src/taskboard47_api/task_models.py, src/taskboard47_api/tasks.py, tests/test_task_store.py]
    covers: [AC-002.3, AC-002.4, AC-002.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Add PostgresTaskStore and the test Postgres fixtures
    files: [src/taskboard47_api/pg_store.py, tests/test_pg_store.py, tests/conftest.py, docs/project-notes.md]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.5, AC-002.6, AC-002.7]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: Wire the Postgres store into the app and the readiness check
    files: [src/taskboard47_api/tasks.py, src/taskboard47_api/main.py, tests/test_task_store.py, docs/env-vars.md]
    covers: [AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6, AC-002.7]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
---

# Plan — 002 Keep tasks in the system's Postgres database

Contract, module interfaces, schema and testing hooks are in [design.md](design.md); the storage pattern is [ADR-001](../../adr/001-postgres-task-storage.md). Levels: t1, t2 → t3 → t4.

## t1 — Add psycopg and a test Postgres to the toolchain

**Files:** pyproject.toml, uv.lock, devbox.json, devbox.lock
**Covers:** none (manifests and lock files only)
**Goal:** Make the driver importable and Postgres binaries available to the test run, before any code or acceptance test needs them.

**Implementation notes:**
- Add `psycopg[binary]>=3.2` to `[project].dependencies` in `pyproject.toml`; refresh `uv.lock` through devbox (`devbox run` / the devbox init hook's `uv sync`), never `uv add` or `pip` directly.
- Add `postgresql@16` to `packages` in `devbox.json` (packages only; do not touch the template's recipes); let devbox update `devbox.lock`. Recording this deviation in `docs/project-notes.md` is t3's job.
- `devbox run audit` must stay green with the new dependency.

**Done when:** `devbox run quality` and `devbox run test` pass unchanged, `devbox run audit` passes, and `initdb --version` reports 16.x inside `devbox shell`.

## t2 — Extract task models, add TaskRepository protocol and DatabaseUnavailable handling

**Files:** src/taskboard47_api/task_models.py, src/taskboard47_api/tasks.py, tests/test_task_store.py
**Covers:** AC-002.3, AC-002.4, AC-002.6
**Goal:** Prepare the seam: models in their own module, a store protocol both stores satisfy, and the 503 mapping, while the app still runs on the in-memory store (behaviour unchanged after this task).

**Implementation notes:**
- Move `TaskCreate`, `Task`, `_parse_iso_date` unchanged into `task_models.py`; add `class DatabaseUnavailable(Exception)` and `class TaskRepository(Protocol)` with `add`, `list`, `ping` exactly as in design.md.
- `tasks.py`: import and re-export the moved names plus `DatabaseUnavailable`, `TaskRepository` (`__all__`), so `from taskboard47_api.tasks import TaskCreate, _parse_iso_date, TaskStore, get_task_store, router` keeps working (spec-001 tests).
- In-memory `TaskStore` gains `def ping(self) -> None: return None`.
- Router handlers take `store: Annotated[TaskRepository, Depends(get_task_store)]`; `get_task_store` still returns the in-memory `_store` in this task (t4 switches it).
- Add `async def database_unavailable_handler(request, exc) -> JSONResponse` returning `503 {"detail": "database unavailable"}`; do not register it on the app here (t4 does).
- Unit tests in `tests/test_task_store.py`: a fake store whose `add`/`list` raise `DatabaseUnavailable`, mounted on a throwaway `FastAPI()` with the handler registered, answers 503 with the exact body on both endpoints; 422 still answered (validation before store access) with that fake; `TaskStore().ping()` returns None.

**Done when:** `tests/test_task_store.py`, the spec-001 acceptance tests and `tests/test_contract.py` pass and `devbox run quality` is green.

## t3 — Add PostgresTaskStore and the test Postgres fixtures

**Files:** src/taskboard47_api/pg_store.py, tests/test_pg_store.py, tests/conftest.py, docs/project-notes.md
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.5, AC-002.6, AC-002.7
**Goal:** The production store against a real database, plus the fixtures every database test (unit and acceptance) uses.

**Implementation notes:**
- `PostgresTaskStore(database_url, *, connect_timeout=2, statement_timeout_ms=2000, ping_connect_timeout=1, ping_statement_timeout_ms=1000)`; `__init__` never connects; empty/None URL logs `database_url_missing` once and every call raises `DatabaseUnavailable`.
- Every call opens `psycopg.connect(url, connect_timeout=..., options="-c statement_timeout=<ms>")` and closes it; `psycopg.OperationalError` / `psycopg.InterfaceError` → log `database_unavailable` (operation, error class; never the URL) and raise `DatabaseUnavailable from exc`.
- `_ensure_schema(conn)`: one transaction, `SELECT pg_advisory_xact_lock(470002)`, then the `CREATE TABLE IF NOT EXISTS tasks (...)` of design.md; set `_schema_ready` under a `threading.Lock` only after commit. Run it on the first connection of `add`, `list` and `ping` until it succeeded once.
- `add`: `INSERT ... RETURNING id, title, due_date` in a transaction, commit, return `Task`. `list`: `SELECT id, title, due_date FROM tasks ORDER BY id`. `ping`: ensure schema, `SELECT 1`, with the ping timeouts.
- `tests/conftest.py`: add `postgres_server` (session) and `postgres_url` (function) exactly as design.md "Testing hooks" (TCP only, `-k ''`, free port, `pg_ctl -w`, `DROP DATABASE ... WITH (FORCE)`); fail with "initdb not found: run the tests through devbox (devbox run test)" when the binary is missing. URLs carry no password (trust auth), so the secrets scan stays clean.
- `tests/conftest.py`: change `client` to override `get_task_store` with a fresh in-memory `TaskStore()` and clear the overrides after; add a `contract_send` override that does the same around the platform default's request logic. Both keep `/ready` and the contract accept cases green once t4 makes `/ready` check the database.
- Create `docs/project-notes.md` with a short section "Deliberate deviations": `postgresql@16` in devbox packages (added by t1), used only by the test fixtures of this task to start a throwaway cluster; re-add it if a platform update drops it.
- `tests/test_pg_store.py` (unit level, on `postgres_url`): ids increase and list is ordered; two stores on one database see each other's tasks once; a new store sees earlier tasks; concurrent first use by two stores (threads) creates the table without error; title with 200 chars and null `due_date` round-trip; `OutageProxy` cut → `add`/`list`/`ping` raise `DatabaseUnavailable` within 3 s and nothing is stored; restore → calls succeed without a new store; a store created while the proxy is cut works after restore, creating the table; None URL raises `DatabaseUnavailable`.

**Done when:** `tests/test_pg_store.py` passes under `devbox run test`, all existing tests stay green, and `devbox run quality` is green.

## t4 — Wire the Postgres store into the app and the readiness check

**Files:** src/taskboard47_api/tasks.py, src/taskboard47_api/main.py, tests/test_task_store.py, docs/env-vars.md
**Covers:** AC-002.1, AC-002.2, AC-002.3, AC-002.4, AC-002.5, AC-002.6, AC-002.7
**Goal:** The running service keeps tasks in Postgres, answers 503 while it is unreachable, and reports readiness from the database.

**Implementation notes:**
- `tasks.py`: `get_task_store()` returns a process-wide `PostgresTaskStore(os.environ.get("DATABASE_URL"))` created lazily (`functools.cache` on a private factory); drop the module-level in-memory `_store`. The in-memory `TaskStore` class stays (test double, spec-001 tests).
- `main.py`: `app.add_exception_handler(DatabaseUnavailable, database_unavailable_handler)`; `/ready` takes `store: Annotated[TaskRepository, Depends(get_task_store)]`, calls `store.ping()`, returns `{"status": "ready"}`; `/health`, `/ping`, `/metrics` unchanged. Nothing connects at import or startup.
- Update `tests/test_task_store.py` for the new default: `get_task_store()` returns a `PostgresTaskStore` and the same instance on each call (monkeypatch `DATABASE_URL`, clear the cache).
- `docs/env-vars.md`: new "Database" section with `DATABASE_URL` (no default; example `postgresql://<host>:5432/<db>` without credentials; unset → tasks 503, not ready; `PG*` variables are not read).

**Done when:** the acceptance tests for AC-002.1 to AC-002.7 pass, the spec-001 acceptance tests, `tests/test_health.py` and `tests/test_contract.py` stay green, and `devbox run ci` passes.
