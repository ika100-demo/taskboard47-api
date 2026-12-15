# Design — 001 Create and list in-memory tasks

## Decisions

- One new module `src/taskboard47_api/tasks.py` holds the request/response models, the in-memory `TaskStore` and an `APIRouter`; `main.py` only includes the router. This keeps `main.py` the wiring point it is today and gives the store one public interface a later storage spec can replace.
- The store is reached through the FastAPI dependency `get_task_store()`, which returns one process-wide `TaskStore` instance. Tests simulate a fresh service start (AC-001.4, AC-001.7) by overriding that dependency with a new `TaskStore()`; no reset endpoint or test-only code path ships.
- `TaskStore` guards its list and id counter with a `threading.Lock`: the handlers are sync `def`, so FastAPI runs them in a thread pool and concurrent creates must not share an id (AC-001.3).
- `title` uses pydantic's string constraints (strip whitespace, length 1..200 after stripping), stored stripped (A5).
- `due_date` is parsed by a before-validator that accepts only `null` or a string matching `^\d{4}-\d{2}-\d{2}$` that `date.fromisoformat` accepts. Pydantic's default `date` parsing in lax mode would also accept integers (Unix timestamps) and `YYYY-MM-DDT00:00:00`, which AC-001.6 rules out.
- Errors use FastAPI's native 422 body unchanged (A6); no custom exception handler.
- No ADR: the in-memory store is explicitly temporary (spec Non-goals) and nothing here outlives the feature.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `src/taskboard47_api/tasks.py` | `TaskCreate`, `Task` models; `TaskStore` (add, list); `get_task_store` dependency; `router` with `POST /tasks`, `GET /tasks` | new |
| `src/taskboard47_api/main.py` | `app.include_router(tasks.router)` | changed |

Public interface of `tasks.py`:

```python
class TaskCreate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    due_date: Annotated[date | None, BeforeValidator(_parse_iso_date)] = None

class Task(BaseModel):
    id: int          # >= 1, assigned by the store, increasing in creation order
    title: str
    due_date: date | None   # serialized as "YYYY-MM-DD" or null

class TaskStore:
    def add(self, data: TaskCreate) -> Task: ...
    def list(self) -> list[Task]: ...      # a copy, creation order

def get_task_store() -> TaskStore: ...     # the process-wide instance
router: APIRouter
```

`_parse_iso_date(value: object) -> object`: `None` passes; a `str` matching `^\d{4}-\d{2}-\d{2}$` returns `date.fromisoformat(value)` (raising `ValueError` on e.g. `2027-02-30`); anything else raises `ValueError("due_date must be a calendar date in the form YYYY-MM-DD")`.

## Contract

All bodies are `application/json`. Unknown extra fields in the request are ignored.

`POST /tasks`

- Request: `{"title": str, "due_date": "YYYY-MM-DD" | null}`; `due_date` optional, default `null`.
- `201 Created`: `{"id": int, "title": str, "due_date": "YYYY-MM-DD" | null}`. `id` is a positive integer, unique while the process runs (starts at 1, +1 per created task). `title` is returned with leading/trailing whitespace removed. (AC-001.1, AC-001.2)
- `422 Unprocessable Entity` (AC-001.5, AC-001.6), FastAPI's native body; nothing is stored:

  ```json
  {"detail": [{"type": "string_too_short", "loc": ["body", "title"], "msg": "...", "input": "..."}]}
  ```

  Each invalid field yields at least one `detail` entry whose `loc` is `["body", "<field>"]` (`"title"` or `"due_date"`). Tests assert on `loc[-1]`, not on `type` or `msg`. Cases:
  - `title` missing → `type: "missing"`; not a string → `string_type`; empty or whitespace only → `string_too_short`; over 200 characters after stripping → `string_too_long`.
  - `due_date` not `null` and not a valid `YYYY-MM-DD` calendar date (`"31.01.2027"`, `"2027-02-30"`, `"tomorrow"`, `20270131`) → `type: "value_error"`.
  - A body that is not a JSON object also answers 422 (`loc: ["body"]`).

`GET /tasks`

- `200 OK`: JSON array of `Task` objects as above, every created task exactly once, in creation order; `[]` when none exist (AC-001.3, AC-001.4). No pagination, no query parameters.

Lifetime: tasks live in process memory; a restart starts with `[]` and ids from 1 (AC-001.7). Each replica has its own list (A8).

## Testing hooks

Acceptance tests get a fresh service state per test with:

```python
from taskboard47_api.main import app
from taskboard47_api.tasks import TaskStore, get_task_store

store = TaskStore()
app.dependency_overrides[get_task_store] = lambda: store
...  # TestClient(app)
app.dependency_overrides.clear()
```

A "restart" (AC-001.7) is replacing the override with a new `TaskStore()`. Smoke tests (AC-001.1, AC-001.3) run against a deployed instance, are marked `smoke` + `writes`, create `smoke-<uuid>` titles and assert their own tasks appear in `GET /tasks` (other tasks may be present).

## Data

No persistence. `TaskStore` holds `list[Task]` and an `int` counter under a `threading.Lock`.
