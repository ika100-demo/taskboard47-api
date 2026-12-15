# Design — 002 Keep tasks in the system's Postgres database

## Decisions

- **Driver: psycopg 3 (`psycopg[binary]`), plain SQL, no ORM, no migration tool.** One table and two statements do not justify SQLAlchemy/Alembic; the binary wheel bundles libpq, so the slim runtime image needs no apt package. The schema is created by the service itself on first successful connection (AC-002.7). This outlives the feature (the next table follows the same pattern). ADR: [docs/adr/001-postgres-task-storage.md](../../adr/001-postgres-task-storage.md).
- **One short-lived connection per request, no pool.** `psycopg.connect(DATABASE_URL, connect_timeout=2, options="-c statement_timeout=2000")` per call. This makes AC-002.6 (fail within 3 s, start without a database) and AC-002.7 (recover without restart within 10 s) hold by construction: there is no pool state to go stale and no reconnect backoff to tune. The traffic of a task board makes the connect cost (a few ms in-cluster) irrelevant. A pool is a later, measured change behind the same `PostgresTaskStore` interface.
- **Concurrent-safe schema creation:** inside one transaction, `SELECT pg_advisory_xact_lock(470002)` then `CREATE TABLE IF NOT EXISTS`. Two instances starting at once serialize on the lock; a bare `CREATE TABLE IF NOT EXISTS` can still fail with a unique violation on `pg_type` when two sessions race (Notes for this repo). Each store remembers success in a lock-guarded flag, so the DDL runs once per process, and again after a failed attempt.
- **Creation order is ascending `id`** from a `GENERATED ALWAYS AS IDENTITY` column (Notes for this repo, AC-002.1, AC-002.2). Ids are unique across instances because the database assigns them.
- **Configuration from `DATABASE_URL` only** (Notes for this repo). The `PG*` variables the gitops entry also sets are not read. When `DATABASE_URL` is unset or empty, the service starts, logs `database_url_missing` once, and behaves as "database unreachable" (503, not ready); it never falls back to libpq's `PG*` defaults.
- **Store abstraction:** a `TaskRepository` protocol (`add`, `list`, `ping`) with two implementations: `PostgresTaskStore` (production) and the existing in-memory `TaskStore` (kept as the test double; the name stays so the spec-001 acceptance tests keep importing it). The dependency `get_task_store()` stays the single seam, as in spec 001; the tests switch "instances" and "restarts" by overriding it.
- **`DatabaseUnavailable`** is raised by the store for `psycopg.OperationalError` (includes connect failure and `QueryCanceled` from the statement timeout) and `psycopg.InterfaceError`, and for a missing `DATABASE_URL`. One exception handler maps it to `503 {"detail": "database unavailable"}` for the task endpoints and `/ready` alike. Other `psycopg.Error`s are bugs and stay 500.
- **`/ready` calls `store.ping()`** (ensure schema, then `SELECT 1`) with `connect_timeout=1` and `statement_timeout=1000`. A Kubernetes readiness probe therefore also creates the table as soon as the database is back (AC-002.7). `/health` is untouched.
- **Models move to `task_models.py`** so that `pg_store.py` can import them while `tasks.py` imports `pg_store.py` for the default store, without an import cycle. `tasks.py` re-exports every moved name, so existing imports (`from taskboard47_api.tasks import TaskCreate, _parse_iso_date, ...`) keep working.
- **Test database: a throwaway Postgres 16 cluster started by a session fixture**, binaries from devbox (`postgresql@16` package). Hermetic and the same on macOS, `ubuntu-latest` and self-hosted runners with devbox, with no Docker daemon needed (unlike testcontainers). A missing `initdb` fails the fixture with a clear message instead of skipping, so no criterion goes untested silently. The added devbox package is recorded as a deliberate deviation in `docs/project-notes.md` (plan t3).
- In-memory tasks at the switch are dropped (Notes for this repo, A5): no data migration.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard47_api/task_models.py` | `TaskCreate`, `Task`, `_parse_iso_date` (moved unchanged), `TaskRepository` protocol, `DatabaseUnavailable` | new |
| `src/taskboard47_api/pg_store.py` | `PostgresTaskStore`: connect per call, schema creation, add/list/ping, error mapping | new |
| `src/taskboard47_api/tasks.py` | re-exports models; in-memory `TaskStore` (+ `ping`); `get_task_store` returns the process-wide `PostgresTaskStore`; `database_unavailable_handler`; router typed to `TaskRepository` | changed |
| `src/taskboard47_api/main.py` | registers the handler; `/ready` depends on the store and pings it | changed |
| `tests/conftest.py` | Postgres fixtures; `client` and `contract_send` on an in-memory store | changed |

Public interfaces:

```python
# task_models.py
class TaskCreate(BaseModel): ...            # unchanged from spec 001
class Task(BaseModel): id: int; title: str; due_date: date | None
class DatabaseUnavailable(Exception): ...   # message never contains the URL

class TaskRepository(Protocol):
    def add(self, data: TaskCreate) -> Task: ...
    def list(self) -> list[Task]: ...        # ascending id
    def ping(self) -> None: ...              # raises DatabaseUnavailable when not ready

# pg_store.py
class PostgresTaskStore:                     # implements TaskRepository; never connects in __init__
    def __init__(self, database_url: str | None, *,
                 connect_timeout: int = 2, statement_timeout_ms: int = 2000,
                 ping_connect_timeout: int = 1, ping_statement_timeout_ms: int = 1000) -> None: ...
    def add(self, data: TaskCreate) -> Task: ...
    def list(self) -> list[Task]: ...
    def ping(self) -> None: ...

# tasks.py
class TaskStore: ...                         # in-memory, as in 001, plus `def ping(self) -> None: return None`
def get_task_store() -> TaskRepository: ...  # process-wide PostgresTaskStore(os.environ.get("DATABASE_URL")), created lazily (functools.cache)
async def database_unavailable_handler(request: Request, exc: DatabaseUnavailable) -> JSONResponse: ...
router: APIRouter
```

Pseudocode of a store call:

```text
_call(fn, ping=False):
    if not url: raise DatabaseUnavailable
    try:
        with psycopg.connect(url, connect_timeout=..., options=f"-c statement_timeout={ms}") as conn:
            if not self._schema_ready: _ensure_schema(conn)   # advisory xact lock + CREATE TABLE IF NOT EXISTS; commit; set flag under lock
            return fn(conn)                                   # add: INSERT ... RETURNING in a transaction, commit
    except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
        log.warning("database_unavailable", operation=..., error=type(exc).__name__)   # never the URL
        raise DatabaseUnavailable from exc
```

## Contract

Binding contract is the system plan's (spec.md, "Contract", "Rules", "Errors"); this section restates what a caller sees from this service. All bodies `application/json`.

`POST /tasks`

- Request `{"title": str, "due_date": "YYYY-MM-DD" | null}`, `due_date` optional (default null); unknown fields ignored.
- `201` `{"id": int >= 1, "title": str (trimmed), "due_date": "YYYY-MM-DD" | null}`; the task is committed before the answer (AC-002.3).
- `422` FastAPI's native body, nothing stored (AC-002.4): `{"detail": [{"type": str, "loc": ["body", "title" | "due_date"], "msg": str, "input": ...}]}`. Types: title missing `missing`, not a string `string_type`, empty/whitespace-only `string_too_short`, over 200 after trimming `string_too_long`; bad `due_date` `value_error`. Validation runs before any database access, so a 422 is answered even while the database is down.
- `503` `{"detail": "database unavailable"}` when the database cannot be reached or a statement exceeds 2 s; nothing stored (the transaction is not committed) (AC-002.6).

`GET /tasks`

- `200` JSON array of every task, ascending `id`, `[]` when the table is empty or was just created (AC-002.1, AC-002.2, AC-002.5).
- `503` `{"detail": "database unavailable"}` (AC-002.6).

`GET /ready`

- `200` `{"status": "ready"}` when `ping()` succeeds (schema ensured, `SELECT 1` answered).
- `503` `{"detail": "database unavailable"}` otherwise; recovers on the next probe once the database answers (AC-002.6, AC-002.7).

`GET /health`: `200` `{"status": "ok"}` always, never touches the database (AC-002.6).

Timing: connect timeout 2 s, statement timeout 2 s for task calls; 1 s / 1 s for `/ready` (libpq may treat a 1 s connect timeout as 2 s). An unreachable database (refused or reset connection) answers 503 at once; a black-holed host after about 2 s; both within the 3 s of AC-002.6.

Environment: `DATABASE_URL` (`postgresql://<host>:5432/<db>`, credentials supplied by the gitops entry's secret). Unset: service runs, tasks 503, not ready.

## Data

```sql
CREATE TABLE IF NOT EXISTS tasks (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title      TEXT NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date   DATE NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Statements: `INSERT INTO tasks (title, due_date) VALUES (%s, %s) RETURNING id, title, due_date`; `SELECT id, title, due_date FROM tasks ORDER BY id`. The database user needs `CREATE` on schema `public` (the owner of the database has it; the system plan's gitops part provisions the database).

## Testing hooks

Fixtures in `tests/conftest.py` (plan t3):

- `postgres_server` (session): starts a Postgres 16 cluster in a temp dir (`initdb -U postgres -A trust --no-sync`, `pg_ctl ... -o "-h 127.0.0.1 -p <free port> -k '' -F"`), TCP only, yields the admin URL `postgresql://postgres@127.0.0.1:<port>/postgres`, stops it with `-m immediate`. Fails (not skips) when `initdb` is not on the PATH.
- `postgres_url` (function): a fresh empty database per test, `postgresql://postgres@127.0.0.1:<port>/t_<hex>`; dropped `WITH (FORCE)` afterwards.
- `client`: `TestClient(app)` with `get_task_store` overridden by a fresh in-memory `TaskStore()` (cleared after), so tests that are not about the database (health, ready, ping) need none.
- `contract_send`: like the platform default but with the same in-memory override, so the contract's accept cases get 201 without a database.

Acceptance tests drive the real app and switch the store through the spec-001 seam:

```python
from scripts.outage_proxy import OutageProxy
from taskboard47_api.main import app
from taskboard47_api.pg_store import PostgresTaskStore
from taskboard47_api.tasks import get_task_store

a, b = PostgresTaskStore(postgres_url), PostgresTaskStore(postgres_url)   # two instances (AC-002.2)
app.dependency_overrides[get_task_store] = lambda: a   # ... requests on "instance a"
app.dependency_overrides[get_task_store] = lambda: b   # ... requests on "instance b"
# restart (AC-002.1): a new PostgresTaskStore(postgres_url) replaces the old one
# outage (AC-002.6/7): with OutageProxy.for_url(postgres_url) as p: store = PostgresTaskStore(p.url); p.cut(); ...; p.restore()
# down at start (AC-002.6): PostgresTaskStore(p.url) created while p is cut; /health 200, /ready and /tasks 503
app.dependency_overrides.clear()
```
