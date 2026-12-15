"""Acceptance tests for spec 001: create and list in-memory tasks."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from taskboard47_api.main import app


@pytest.fixture()
def tasks_client() -> Iterator[TestClient]:
    """A client on a fresh, empty task store."""
    from taskboard47_api.tasks import TaskStore, get_task_store

    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _error_fields(response) -> set[str]:
    return {str(e["loc"][-1]) for e in response.json()["detail"]}


def test_create_task_with_due_date():  # AC-001.1
    from taskboard47_api.tasks import TaskStore, get_task_store

    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        c = TestClient(app)
        r = c.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-31"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201
    body = r.json()
    assert isinstance(body["id"], int) and body["id"] > 0
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-31"


def test_create_task_title_is_stripped(tasks_client):  # AC-001.1
    r = tasks_client.post("/tasks", json={"title": "  Buy milk  "})
    assert r.status_code == 201
    assert r.json()["title"] == "Buy milk"


@pytest.mark.parametrize(
    "payload",
    [{"title": "Call Bob"}, {"title": "Call Bob", "due_date": None}],
)
def test_create_task_without_due_date(tasks_client, payload):  # AC-001.2
    r = tasks_client.post("/tasks", json=payload)
    assert r.status_code == 201
    body = r.json()
    assert body["title"] == "Call Bob"
    assert body["due_date"] is None


def test_list_tasks_in_creation_order_with_unique_ids(tasks_client):  # AC-001.3
    titles = ["first", "second", "third"]
    created = []
    for t in titles:
        r = tasks_client.post("/tasks", json={"title": t, "due_date": "2027-01-31"})
        assert r.status_code == 201
        created.append(r.json())
    r = tasks_client.get("/tasks")
    assert r.status_code == 200
    listed = r.json()
    assert listed == created
    assert [t["title"] for t in listed] == titles
    assert len({t["id"] for t in listed}) == 3


def test_list_tasks_empty(tasks_client):  # AC-001.4
    r = tasks_client.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"due_date": "2027-01-31"},
        {"title": 5},
        {"title": None},
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
    ],
)
def test_invalid_title_rejected(tasks_client, payload):  # AC-001.5
    r = tasks_client.post("/tasks", json=payload)
    assert r.status_code == 422
    assert "title" in _error_fields(r)
    assert tasks_client.get("/tasks").json() == []


def test_title_of_200_chars_accepted(tasks_client):  # AC-001.5
    r = tasks_client.post("/tasks", json={"title": "x" * 200})
    assert r.status_code == 201


@pytest.mark.parametrize("due", ["31.01.2027", "2027-02-30", "tomorrow", 20270131])
def test_invalid_due_date_rejected(tasks_client, due):  # AC-001.6
    r = tasks_client.post("/tasks", json={"title": "ok", "due_date": due})
    assert r.status_code == 422
    assert "due_date" in _error_fields(r)
    assert tasks_client.get("/tasks").json() == []


def test_restart_empties_tasks():  # AC-001.7
    from taskboard47_api.tasks import TaskStore, get_task_store

    store = TaskStore()
    app.dependency_overrides[get_task_store] = lambda: store
    try:
        c = TestClient(app)
        assert c.post("/tasks", json={"title": "before"}).status_code == 201
        assert len(c.get("/tasks").json()) == 1
        fresh = TaskStore()
        app.dependency_overrides[get_task_store] = lambda: fresh
        r = c.get("/tasks")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    assert r.json() == []
