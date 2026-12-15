---
spec_id: 002-keep-tasks-in-the-system-s-postgres
title: Keep tasks in the system's Postgres database
status: done
priority: P1
shape: service-python
parent: ika100-demo/taskboard47-gitops:001-persistent-tasks-in-postgres-with-a-web
---

# 002 — Keep tasks in the system's Postgres database

## Problem

The Task API keeps tasks in memory, so every restart, redeploy or second replica loses or splits them: a task recorded today may be gone tomorrow. The web UI is still the template's start page, so people can reach tasks only by calling the API by hand. Moving tasks into a Postgres database of the system and giving the web UI a task list with a create form turns the taskboard into something people can actually use.

## System context

Slice of the system plan `001-persistent-tasks-in-postgres-with-a-web` in `ika100-demo/taskboard47-gitops` for `taskboard47-api` (service-python). The system criteria and the contract below are binding: every criterion of this spec implements one of them and names it: `(system AC-<NNN>.<n>)`.

### System criteria

- **AC-001.1** Given tasks were created through `POST /tasks` of the API, when the API is restarted or redeployed (all its instances replaced), then `GET /tasks` answers 200 with every one of those tasks, each with the same `id`, `title` and `due_date` as before, in creation order.
- **AC-001.2** Given the API runs with 2 instances, when a task is created through one request, then every following `GET /tasks`, whichever instance answers it, contains that task exactly once.
- **AC-001.3** Given the API's task interface (`POST /tasks` answering 201 with `id`, `title`, `due_date`; `GET /tasks` answering 200 with all tasks in creation order; 422 naming `title` or `due_date` for invalid input), when tasks are kept in the database, then every request answers exactly as before. (guard)
- **AC-001.6** Given the start page is open, when a user enters a title (1 to 200 characters after trimming) and optionally picks a due date, and submits the form, then within 5 seconds the new task appears as the last entry of the list without a full page reload, the form fields are cleared, and `GET /tasks` of the API contains the task.
- **AC-001.8** Given the database or the API cannot be reached, when a user opens the start page or submits the form, then the page shows `Tasks could not be loaded. Please try again later.` (on opening) or `The task could not be saved. Please try again.` (on submit, keeping what was typed) instead of failing, while the API answers `GET /tasks` and `POST /tasks` with 503 and reports not ready on its readiness check.

### Contract

Provider: `taskboard47-api`. Consumer: `taskboard47-web` (server side), at `API_URL` (`http://taskboard47-api` in
every environment). No authentication (A10). JSON bodies, `Content-Type: application/json`.

**Task object:** `{"id": <positive integer>, "title": <string, 1..200 characters, trimmed>, "due_date": <"YYYY-MM-DD" | null>}`

| Call | Request | Responses |
|---|---|---|
| `GET /tasks` | none | `200` JSON array of every task, ascending creation order (ascending `id`), `[]` when none; `503` `{"detail": "database unavailable"}` |
| `POST /tasks` | `{"title": string, "due_date": "YYYY-MM-DD" \| null}` (`due_date` optional, default null) | `201` the created task; `422` validation error (see Errors), nothing stored; `503` `{"detail": "database unavailable"}`, nothing stored |
| `GET /ready` | none | `200` `{"status": "ready"}` when the database answers; `503` when it does not (Kubernetes stops sending traffic) |
| `GET /health` | none | `200` `{"status": "ok"}` whenever the process runs, database or not |

The API stores the title with leading and trailing whitespace removed and returns it so. Dates in the past are
accepted. No pagination, no other endpoints, no events.

### Rules

```yaml
rules:
  - id: title-required
    endpoint: POST /tasks
    field: title
    kind: required
    value: true
    code: missing
    provider: taskboard47-api
    consumers: [taskboard47-web]
  - id: title-min
    endpoint: POST /tasks
    field: title
    kind: min_length
    value: 1
    code: string_too_short
    provider: taskboard47-api
    consumers: [taskboard47-web]
  - id: title-max
    endpoint: POST /tasks
    field: title
    kind: max_length
    value: 200
    code: string_too_long
    provider: taskboard47-api
    consumers: [taskboard47-web]
```

Prose rules no tool checks: the title length counts after trimming leading and trailing whitespace, so a
whitespace-only title fails `title-min`. `due_date` is null, absent, or a real calendar date `YYYY-MM-DD`
(`2027-02-30` fails, code `value_error`); the web's date picker only produces that form or empty, which it sends as null.

### Errors

`service-python` provider:

```yaml
errors:
  status: 422
  body: {list: detail, field: loc, rule: type, message: msg}
  unlisted: {message: "The task could not be saved. Please try again."}
  shown: {taskboard47-web: fixed}
```

`loc` is `["body", "title"]` or `["body", "due_date"]`; the web maps it by its last part. A 422 naming `title`
shows the web's own message `Enter a title of 1 to 200 characters.` at the title field (`shown: fixed`). `503`
means the database is down. Anything else, a 422 naming another field, a 5xx, another status, a body that is not
the listed JSON, a connection error or a timeout, is treated as unlisted: on submit the web shows `The task could
not be saved. Please try again.` keeping the input; on page load `Tasks could not be loaded. Please try again later.`
The web never shows the API's raw message or a stack trace.

### Timeouts

- web -> API `GET /tasks` (server-side render of `/`): 3 s. On timeout, connection error, 503 or unlisted response,
  the page answers 200 with `Tasks could not be loaded. Please try again later.` and the form.
- web -> API `POST /tasks`: 3 s, no retry (a retry could create the task twice). On failure, `The task could not be
  saved. Please try again.`, input kept. With the 3 s cap a successful submit appears well within the 5 s of AC-001.6.
- API -> Postgres: connect timeout 2 s, statement timeout 2 s, so a task call answers 503 within 3 s when the
  database is down or slow. `/ready` checks the database with a 1 s timeout; it recovers by itself once the database
  answers. The API starts and answers `/health` without a database.

### Contract rules

Copy: `contract/001-persistent-tasks-in-postgres-with-a-web.json`, from plan `001-persistent-tasks-in-postgres-with-a-web` at `ika100-demo/taskboard47-gitops@a0e8aa7`. The repo's contract check reads it.

| Rule | Endpoint | Field | Kind | Value | Status | Code | Role |
|---|---|---|---|---|---|---|---|
| title-max | POST /tasks | title | max_length | 200 | 422 | string_too_long | provider |
| title-min | POST /tasks | title | min_length | 1 | 422 | string_too_short | provider |
| title-required | POST /tasks | title | required | True | 422 | missing | provider |

Errors: status 422; body `detail[]` of objects with `loc`, `type`, `msg`; the message shown: the provider's message at the field; responses the contract does not list: show "The task could not be saved. Please try again.".

### Provided by the system

The gitops part of this plan wires these for this repo; rely on them, do not ask for them again:

- resource `postgres`: env `DATABASE_URL`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`
- replicas `2` in `dev`

### Notes for this repo

Connection from DATABASE_URL only (set by the gitops entry). Schema creation must be idempotent and safe when two
instances start at once. Creation order is ascending id. Tasks held in memory at the switch are dropped (A5).

## Stories

<!-- As a <persona>, I want <goal>, so that <benefit>. -->

## Acceptance criteria

- **AC-002.1** Given tasks were created through POST /tasks, when every instance of the service is replaced (restart or redeploy) and started again with the same DATABASE_URL, then GET /tasks answers 200 with every one of those tasks, each with the same id, title and due_date as before, in creation order (system AC-001.1) (replaces AC-001.7)
- **AC-002.2** Given two instances of the service run against the same database, when a task is created through POST /tasks on one of them, then every following GET /tasks on either instance contains that task exactly once, and ids stay unique across both (system AC-001.2)
- **AC-002.3** Given tasks are kept in the database, when a client sends POST /tasks with a valid body, then it answers 201 with a positive integer id, the trimmed title and due_date as YYYY-MM-DD or null, and a following GET /tasks answers 200 with a JSON array that contains the task as its last entry (system AC-001.3, AC-001.6)
- **AC-002.4** Given tasks are kept in the database, when a client sends POST /tasks with a title missing, not a string, empty or whitespace-only after trimming, or longer than 200 characters, or a due_date that is not a calendar date YYYY-MM-DD, then it answers 422 with the FastAPI detail list whose loc names title or due_date, and no task is stored (system AC-001.3)
- **AC-002.5** Given the database holds no task, when a client sends GET /tasks, then it answers 200 with [] (system AC-001.3) (replaces AC-001.4)
- **AC-002.6** Given the database cannot be reached, when a client sends GET /tasks or POST /tasks, then it answers 503 with {"detail": "database unavailable"} within 3 seconds and stores nothing, GET /ready answers 503, GET /health answers 200, and the service still starts when the database is down at start (system AC-001.8)
- **AC-002.7** Given the database was unreachable, when it becomes reachable again, then without a restart GET /ready answers 200 within 10 seconds and the task endpoints answer as before, the table being created on first connection if it does not exist (system AC-001.8, AC-001.1)

## Non-goals

## Assumptions

<!-- Spec 149: decisions taken by default, approved with the spec. One bullet each: - **A1** <the decision> (other option: <…>; affects AC-…). A revised one is struck through (~~…~~), never deleted. -->

## Open questions

<!-- Only what may not be decided by default (spec 149): security or access, money, destroying or migrating data, or a request too ambiguous to build. Approval is refused while any is open. Strike answered ones (~~…~~) and fold the answer into the criteria. -->

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-15 created from the system plan, with its criteria (spec 147)
- 2026-12-15 approved
- 2026-12-15 building
- 2026-12-15 done
