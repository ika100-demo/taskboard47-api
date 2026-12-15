---
spec_id: 001-create-and-list-in-memory-tasks
shape: service-python
spec_hash: d6ed281d5193
summary: In-memory POST /tasks and GET /tasks with title and optional ISO due date
tasks:
  - id: t1
    title: Add tasks module (models, in-memory store, router)
    files: [src/taskboard47_api/tasks.py, tests/test_task_store.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Mount the tasks router in the app
    files: [src/taskboard47_api/main.py]
    covers: [AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 001 Create and list in-memory tasks

The contract, validation rules and testing hook are in [design.md](design.md).

## t1 — Add tasks module (models, in-memory store, router)

**Files:** src/taskboard47_api/tasks.py, tests/test_task_store.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** Provide the self-contained tasks feature: request/response models with the validation rules of the spec, a thread-safe in-memory store, the `get_task_store` dependency and an `APIRouter` exposing `POST /tasks` (201) and `GET /tasks` (200), exactly as the design's public interface states.

**Implementation notes:**
- `TaskCreate.title`: `Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]` (AC-001.5, A5).
- `TaskCreate.due_date`: `Annotated[date | None, BeforeValidator(_parse_iso_date)] = None`; `_parse_iso_date` accepts only `None` or a `^\d{4}-\d{2}-\d{2}$` string valid for `date.fromisoformat`, else raises `ValueError` (AC-001.6; rejects ints and datetime strings pydantic would otherwise accept).
- `Task`: `id: int`, `title: str`, `due_date: date | None` (serializes to `"YYYY-MM-DD"`/`null`).
- `TaskStore`: `add(data) -> Task` assigns `id = counter + 1` under a `threading.Lock`; `list() -> list[Task]` returns a copy in creation order (AC-001.3, AC-001.4).
- Module-level `_store = TaskStore()`; `get_task_store() -> TaskStore` returns it (AC-001.7: process memory only).
- `router = APIRouter(tags=["tasks"])`; `@router.post("/tasks", status_code=201, response_model=Task)` and `@router.get("/tasks", response_model=list[Task])`, both sync `def`, store injected with `Depends(get_task_store)`.
- Log a structured `task_created` event (structlog, `task_id` only, no title) on create.
- Unit tests in `tests/test_task_store.py`: id uniqueness and order, list returns a copy, title stripping/length, `_parse_iso_date` accepts/rejects the spec's examples plus `20270131` and `"2027-01-31T00:00:00"`. Mount the router on a throwaway `FastAPI()` for router-level tests, so this task does not depend on t2.

**Done when:** `tests/test_task_store.py` passes and `devbox run quality` is green (ruff, mypy).

## t2 — Mount the tasks router in the app

**Files:** src/taskboard47_api/main.py
**Covers:** AC-001.1, AC-001.2, AC-001.3, AC-001.4, AC-001.5, AC-001.6, AC-001.7
**Goal:** Make the endpoints reachable on the real app.

**Implementation notes:**
- `from .tasks import router as tasks_router`; `app.include_router(tasks_router)` after the middleware setup.
- No other change to health, ready, ping or metrics.

**Done when:** all acceptance tests for AC-001.1 to AC-001.7 pass, existing tests stay green, and `devbox run ci` passes.
