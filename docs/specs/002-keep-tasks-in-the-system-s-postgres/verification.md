# Verification — 002 Keep tasks in the system's Postgres database

**Result:** pass
**Commit:** 3389a39 · **Base:** a7ff6cd · **Trace:** 7/7 criteria named by tests (`tests/test_tasks_postgres_acceptance.py`)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-002.1 | met | `tests/test_tasks_postgres_acceptance.py::test_tasks_survive_restart` | `src/taskboard47_api/pg_store.py:52-71` (INSERT ... RETURNING, `ORDER BY id`), `pg_store.py:20-27` (identity id); `src/taskboard47_api/tasks.py:61-68` | Three tasks (with and without `due_date`) created, store replaced by a new `PostgresTaskStore` on the same URL; asserts 200 and the full list equal to the created objects (id, title, due_date) in creation order. |
| AC-002.2 | met | `tests/test_tasks_postgres_acceptance.py::test_two_instances_share_tasks` | `src/taskboard47_api/pg_store.py:20-27` (database-assigned ids), `pg_store.py:66-71` | Two stores on one database; asserts the task appears exactly once on both, a task from the second gets a different id, and both see both tasks with 2 unique ids. |
| AC-002.3 | met | `test_create_and_list_last_entry`, `test_create_without_due_date_is_null`, `test_title_of_200_chars_accepted` | `src/taskboard47_api/task_models.py:23-28` (trim, 1..200), `src/taskboard47_api/tasks.py:78-89`, `pg_store.py:52-64` | Asserts 201, positive int id, trimmed title `"Buy milk"`, `due_date` `"2027-01-31"` or null, and the created object as the last entry of a 200 JSON array. |
| AC-002.4 | met | `tests/test_tasks_postgres_acceptance.py::test_invalid_input_rejected_and_not_stored` (11 cases) | `src/taskboard47_api/task_models.py:14-28` | Covers missing, non-string, null, empty, whitespace-only, 201 chars title; `31.01.2027`, `2027-02-30`, `tomorrow`, integer `due_date`. Asserts 422, `detail[].loc[-1]` names the field, and `GET /tasks` stays `[]`. Validation runs before the store dependency is used. |
| AC-002.5 | met | `tests/test_tasks_postgres_acceptance.py::test_empty_database_lists_empty_array` | `src/taskboard47_api/pg_store.py:66-71`, `pg_store.py:104-109` (table created on first call) | Asserts 200 and `[]` on a fresh database. |
| AC-002.6 | met | `test_outage_answers_503_and_stores_nothing`, `test_service_starts_while_database_is_down`, `test_missing_database_url_means_unavailable` | `src/taskboard47_api/pg_store.py:79-102` (timeouts 2 s / 2000 ms, `OperationalError`/`InterfaceError` -> `DatabaseUnavailable`, empty URL), `tasks.py:71-72` (503 body), `main.py:33` (handler), `main.py:42-52` (`/health`, `/ready`) | Asserts 503 with exactly `{"detail": "database unavailable"}` for GET and POST, each under 3 s; `/ready` 503; `/health` 200 `{"status":"ok"}`; nothing stored (checked through the direct URL); a store created while the proxy is cut answers `/health` 200 and 503 elsewhere. `PostgresTaskStore.__init__` never connects (`pg_store.py:33-50`), and nothing connects at import (`main.py`). |
| AC-002.7 | met | `test_ready_without_outage`, `test_recovers_without_restart`, `test_table_created_on_first_connection_after_outage`, `test_table_recreated_if_missing_after_outage` | `src/taskboard47_api/pg_store.py:73-77` (ping), `pg_store.py:93-94`, `98-102` (schema flag reset after an outage), `pg_store.py:104-109` (advisory lock + `CREATE TABLE IF NOT EXISTS`), `main.py:48-52` | Same store object across cut/restore; asserts `/ready` 200 within 10 s (`_wait_ready(c, 10)`), earlier tasks listed and new ones created afterwards; table created when the store first connected after starting while down, and recreated after it was dropped. |

## Non-goals

The spec lists no non-goals. Against the contract's exclusions: no new endpoints, no pagination, no events were added (`src/taskboard47_api/tasks.py:78-89`, `main.py:42-64`); `PG*` variables are not read (`tasks.py:63`). API service with no page template, so no layout changes apply. ✔

## Deviations from the plan

- `tests/test_tasks_postgres_acceptance.py` is in no task's `files`: it is the acceptance-test file written before the tasks (test-first phase); acceptable.
- `contract/001-...json`, `docs/adr/001-postgres-task-storage.md`, `docs/adr/README.md`, `docs/backlog.md`, the spec/plan/design files and `docs/specs/001-.../spec.md` (AC-001.4 and AC-001.7 struck through as superseded by AC-002.5 / AC-002.1) are spec-workflow artifacts outside task `files`; acceptable.
- `docs/backlog.md` shows 002 as `approved` while `spec.md` says `building`: a generated table that `cplat spec index` refreshes; acceptable.
- `get_task_store()` is annotated `-> PostgresTaskStore` (`tasks.py:66`) where design.md says `-> TaskRepository`; behaviour is the same and the routes depend on `TaskRepository`; acceptable.
- `PostgresTaskStore._call` resets the schema-ready flag after every connection failure (`pg_store.py:100-101`), slightly beyond design.md's "again after a failed attempt"; it makes the table get recreated after an outage (AC-002.7), costs one idempotent DDL per recovery; acceptable.
- All four tasks have `done: true`. No `ux.md` (API service).

## Contract

Matches `design.md` and the system contract: 201/200/422/503 bodies, `/ready` 200 `{"status":"ready"}` / 503, `/health` independent of the database, task calls with 2 s connect and statement timeouts, `/ready` with 1 s. The contract rules (`title-required`, `title-min`, `title-max`) are checked by `tests/test_contract.py` on an in-memory store (`tests/conftest.py` `contract_send`). ✔

## Test review

The test-review commit (1bbdc0d) recorded 2 findings (fixture 1, design 1), resolved in 4472df5 before the build; none left unresolved. No acceptance test changed during the build (`cplat spec test-diff`).

## Mutation check (report only)

12 of 20 mutants of the changed code were caught by the acceptance tests (60 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard47_api/pg_store.py:18 470002 → 470003`
- `src/taskboard47_api/pg_store.py:37 2 → 3`
- `src/taskboard47_api/pg_store.py:39 1 → 2`
- `src/taskboard47_api/pg_store.py:49 not dropped`
- `src/taskboard47_api/pg_store.py:80 False → True`
- `src/taskboard47_api/pg_store.py:109 True → False`
- `src/taskboard47_api/task_models.py:26 1 → 2`
- `src/taskboard47_api/tasks.py:63 return value → None`
