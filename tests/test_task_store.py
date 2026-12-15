"""Unit tests for the tasks module (store, models, router)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from taskboard47_api.tasks import (
    DatabaseUnavailable,
    Task,
    TaskCreate,
    TaskStore,
    _parse_iso_date,
    database_unavailable_handler,
    get_task_store,
    router,
)


def test_ids_unique_and_ordered() -> None:
    store = TaskStore()
    tasks = [store.add(TaskCreate(title=f"t{i}")) for i in range(3)]
    assert [t.id for t in tasks] == [1, 2, 3]
    assert [t.title for t in store.list()] == ["t0", "t1", "t2"]


def test_list_returns_copy() -> None:
    store = TaskStore()
    store.add(TaskCreate(title="a"))
    store.list().clear()
    assert len(store.list()) == 1


def test_title_stripped_and_limits() -> None:
    assert TaskCreate(title="  hi  ").title == "hi"
    assert len(TaskCreate(title="x" * 200).title) == 200
    for bad in ("", "   ", "x" * 201):
        with pytest.raises(ValidationError):
            TaskCreate(title=bad)
    with pytest.raises(ValidationError):
        TaskCreate(title=5)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [None, "2027-01-31"])
def test_parse_iso_date_accepts(value: str | None) -> None:
    expected = None if value is None else date(2027, 1, 31)
    assert _parse_iso_date(value) == expected


@pytest.mark.parametrize(
    "value",
    ["31.01.2027", "2027-02-30", "tomorrow", "20270131", "2027-01-31T00:00:00", 20270131],
)
def test_parse_iso_date_rejects(value: object) -> None:
    with pytest.raises(ValueError):
        _parse_iso_date(value)


def _client(store: TaskStore) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_task_store] = lambda: store
    return TestClient(app)


def test_router_create_and_list() -> None:
    client = _client(TaskStore())
    assert client.get("/tasks").json() == []
    r = client.post("/tasks", json={"title": "Buy milk", "due_date": "2027-01-31"})
    assert r.status_code == 201
    assert r.json() == {"id": 1, "title": "Buy milk", "due_date": "2027-01-31"}
    assert client.get("/tasks").json() == [r.json()]


def test_router_rejects_invalid_and_stores_nothing() -> None:
    store = TaskStore()
    client = _client(store)
    r = client.post("/tasks", json={"title": " "})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == "title"
    r = client.post("/tasks", json={"title": "a", "due_date": "2027-02-30"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == "due_date"
    assert store.list() == []


class _DownStore:
    def add(self, data: TaskCreate) -> Task:
        raise DatabaseUnavailable("down")

    def list(self) -> list[Task]:
        raise DatabaseUnavailable("down")

    def ping(self) -> None:
        raise DatabaseUnavailable("down")


def _down_client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(DatabaseUnavailable, database_unavailable_handler)  # type: ignore[arg-type]
    app.dependency_overrides[get_task_store] = lambda: _DownStore()
    return TestClient(app)


def test_unavailable_store_answers_503() -> None:
    client = _down_client()
    for response in (client.get("/tasks"), client.post("/tasks", json={"title": "a"})):
        assert response.status_code == 503
        assert response.json() == {"detail": "database unavailable"}


def test_validation_happens_before_store_access() -> None:
    r = _down_client().post("/tasks", json={"title": " "})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == "title"


def test_in_memory_ping_returns_none() -> None:
    assert TaskStore().ping() is None


def test_default_store_is_one_postgres_store(monkeypatch: pytest.MonkeyPatch) -> None:
    from taskboard47_api.pg_store import PostgresTaskStore
    from taskboard47_api.tasks import _postgres_store

    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost:1/none")
    _postgres_store.cache_clear()
    try:
        first = get_task_store()
        assert isinstance(first, PostgresTaskStore)
        assert get_task_store() is first
    finally:
        _postgres_store.cache_clear()
