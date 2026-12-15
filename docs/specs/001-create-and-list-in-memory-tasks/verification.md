# Verification — 001 Create and list in-memory tasks

**Result:** pass
**Commit:** a3fa378 · **Base:** 48df076 · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-001.1 | met | `tests/test_tasks_acceptance.py::test_create_task_with_due_date`, `::test_create_task_title_is_stripped`; smoke `tests/test_smoke_tasks.py::test_smoke_create_task` | `src/taskboard47_api/tasks.py:72-76`, `:50-55`, `src/taskboard47_api/main.py:25` | asserts 201, `id` positive int, `title == "Buy milk"`, `due_date == "2027-01-31"` |
| AC-001.2 | met | `tests/test_tasks_acceptance.py::test_create_task_without_due_date` (both `{title}` and `due_date: null`) | `src/taskboard47_api/tasks.py:33`, `:21-22` | asserts 201 and `due_date is None` |
| AC-001.3 | met | `tests/test_tasks_acceptance.py::test_list_tasks_in_creation_order_with_unique_ids`; smoke `tests/test_smoke_tasks.py::test_smoke_created_task_is_listed` | `src/taskboard47_api/tasks.py:57-59`, `:79-81`, lock-guarded counter `:50-55` | asserts 200, list equals created objects in order, 3 distinct ids; smoke asserts `count(created) == 1` |
| AC-001.4 | met | `tests/test_tasks_acceptance.py::test_list_tasks_empty` | `src/taskboard47_api/tasks.py:45-48`, `:79-81` | fresh store via dependency override, as the design's testing hook states; asserts `[]` |
| AC-001.5 | met | `tests/test_tasks_acceptance.py::test_invalid_title_rejected` (missing x2, int, null, empty, whitespace, 201 chars), `::test_title_of_200_chars_accepted` | `src/taskboard47_api/tasks.py:29-32` | asserts 422, `title` in `loc[-1]` of `detail`, following `GET /tasks == []`; boundary 200 accepted |
| AC-001.6 | met | `tests/test_tasks_acceptance.py::test_invalid_due_date_rejected` (`"31.01.2027"`, `"2027-02-30"`, `"tomorrow"`, `20270131`) | `src/taskboard47_api/tasks.py:16-25`, `:33` | asserts 422, `due_date` in `loc[-1]`, following `GET /tasks == []`; unit test also rejects `"2027-01-31T00:00:00"` |
| AC-001.7 | met | `tests/test_tasks_acceptance.py::test_restart_empties_tasks` | `src/taskboard47_api/tasks.py:62-66` (process-memory store only) | restart simulated by replacing the store override, per design "Testing hooks"; asserts 200 and `[]` |

## Non-goals

No update, complete or delete endpoints; no persistence (store is a module-level in-memory list); no filtering, sorting, search or pagination parameters; no users or ownership; no authentication; `due_date` is a date without time. No template-owned layout touched (`main.py` only adds the router import and `include_router`). ✔

## Deviations from the plan

- `tests/test_tasks_acceptance.py` and `tests/test_smoke_tasks.py` are in no task's `files`: they are the acceptance and smoke tests written from the criteria before the build (spec-first workflow); acceptable.
- `docs/specs/001-.../{design,plan,spec}.md` changed: plan/design artefacts and the `status: building` transition; acceptable.
- Both tasks `t1`, `t2` are `done: true`. No `ux.md` (service shape).

## Contract

Matches `design.md`: `POST /tasks` 201 / native 422 with `loc` `["body", "title"|"due_date"]`, `GET /tasks` 200 array in creation order, ids start at 1 and increase. No `contract/` copy exists in the repo, so no provider contract cases apply. ✔

## Mutation check (report only)

10 of 14 mutants of the changed code were caught by the acceptance tests (71 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `src/taskboard47_api/tasks.py:66 return value → None`
- `src/taskboard47_api/tasks.py:48 0 → 1`
- `src/taskboard47_api/tasks.py:52 1 → 2`
- `src/taskboard47_api/tasks.py:31 1 → 2`
