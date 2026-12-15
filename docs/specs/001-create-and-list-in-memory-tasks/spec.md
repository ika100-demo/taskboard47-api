---
spec_id: 001-create-and-list-in-memory-tasks
title: Create and list in-memory tasks
status: done
priority: P1
shape: service-python
---

# 001 — Create and list in-memory tasks

## Problem

The Task API offers only health and metrics endpoints today, so a client has no way to record a task or see what is recorded. Users of the taskboard need to note tasks with a title and, when it matters, a due date, and to see them all in one list. Keeping them in memory is enough for this first step: it lets clients build against the API now, before any storage decision is taken.

## Stories

As a taskboard user, I want to create a task with a title and an optional due date, so that I can record what I have to do and by when.

As a taskboard user, I want to list all tasks I created, so that I can see everything that is open at a glance.

## Acceptance criteria

- **AC-001.1** Given the service is running, when a client sends `POST /tasks` with `{"title": "Buy milk", "due_date": "2027-01-31"}`, then it answers 201 with a JSON object holding a server-assigned `id`, `"title": "Buy milk"` and `"due_date": "2027-01-31"`. (smoke)
- **AC-001.2** Given the service is running, when a client sends `POST /tasks` with only `{"title": "Call Bob"}` (or with `"due_date": null`), then it answers 201 with the new task, whose `due_date` is `null`.
- **AC-001.3** Given tasks were created, when a client sends `GET /tasks`, then it answers 200 with a JSON array holding every created task (`id`, `title`, `due_date`) exactly once, in the order they were created, and each `id` is different from every other. (smoke)
- ~~**AC-001.4**~~ superseded by AC-002.5 on 2026-12-15: Given no task was created since the service started, when a client sends `GET /tasks`, then it answers 200 with an empty JSON array `[]`.
- **AC-001.5** Given the service is running, when a client sends `POST /tasks` with the `title` missing, not a string, empty, only whitespace, or longer than 200 characters, then it answers 422 with an error naming the field `title`, and a following `GET /tasks` does not contain a new task.
- **AC-001.6** Given the service is running, when a client sends `POST /tasks` with a `due_date` that is not a calendar date in the form `YYYY-MM-DD` (such as `"31.01.2027"`, `"2027-02-30"` or `"tomorrow"`), then it answers 422 with an error naming the field `due_date`, and a following `GET /tasks` does not contain a new task.
- ~~**AC-001.7**~~ superseded by AC-002.1 on 2026-12-15: Given tasks were created, when the service restarts, then `GET /tasks` answers 200 with `[]`.

## Non-goals

- Changing, completing or deleting tasks.
- Storing tasks durably (database, file) or sharing them between several running instances of the service.
- Filtering, sorting options, search or pagination of the list.
- Users, ownership or per-user task lists.
- Authentication and access control: every caller that reaches the service may create and list tasks; access control is a follow-up spec.
- Time of day or time zones on the due date.

## Assumptions

- **A1** The resource lives at `/tasks`: `POST /tasks` creates, `GET /tasks` lists (other option: a versioned prefix such as `/v1/tasks`; affects AC-001.1 to AC-001.7).
- **A2** The JSON field names are `id`, `title` and `due_date` (other option: `dueDate` in camelCase; affects AC-001.1 to AC-001.6).
- **A3** `id` is a positive integer assigned by the service, unique while it runs (other option: a UUID string; affects AC-001.1, AC-001.3).
- **A4** A due date is a calendar date without time in ISO form `YYYY-MM-DD`; dates in the past are accepted (other option: reject past dates, or accept a full timestamp; affects AC-001.1, AC-001.6).
- **A5** A title holds 1 to 200 characters after leading and trailing whitespace is removed, and is stored with that whitespace removed (other option: 500 characters, or store it verbatim; affects AC-001.5).
- **A6** Invalid input answers 422 with the framework's standard validation error body, which names the offending field (other option: 400 with a custom error body; affects AC-001.5, AC-001.6).
- **A7** The list returns all tasks in creation order, without a size limit or pagination, and the service sets no cap on the number of tasks it keeps (other option: cap at 10,000 tasks and refuse more; affects AC-001.3).
- **A8** Each running instance keeps its own tasks; with more than one replica a client may see different lists (other option: require a single replica in deployment; affects AC-001.3, AC-001.7).

## Open questions

- ~~Who may create and list tasks? Without authentication anyone who can reach the service can add tasks and read every task, and unbounded creation can exhaust the instance's memory. (suggested: no authentication in this spec, open to every caller that reaches the service, with access control as a follow-up spec; alternatives: require a shared API key from an environment variable, or keep the service reachable only inside the cluster; affects AC-001.1 to AC-001.6)~~ Answered 2026-12-15: no authentication in this spec; every caller may create and list tasks; access control is a follow-up spec (see Non-goals).

## Changelog

- 2026-12-15 created
- 2026-12-15 priority P1 proposed: P1: normal bug or feature
- 2026-12-15 amended: access question answered (no authentication in this spec), folded into Non-goals
- 2026-12-15 approved
- 2026-12-15 building
- 2026-12-15 done
- 2026-12-15 AC-001.7 superseded by AC-002.1
- 2026-12-15 AC-001.4 superseded by AC-002.5
