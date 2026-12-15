"""Acceptance tests for spec 002: tasks kept in Postgres."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from scripts.outage_proxy import OutageProxy
from taskboard47_api.main import app

UNAVAILABLE = {"detail": "database unavailable"}


def _store(url: str):
    from taskboard47_api.pg_store import PostgresTaskStore

    return PostgresTaskStore(url)


def _use(store) -> TestClient:
    from taskboard47_api.tasks import get_task_store

    app.dependency_overrides[get_task_store] = lambda: store
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


def _error_fields(response) -> set[str]:
    return {str(e["loc"][-1]) for e in response.json()["detail"]}


def _wait_ready(c: TestClient, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if c.get("/ready").status_code == 200:
            return True
        time.sleep(0.25)
    return False


def test_tasks_survive_restart(postgres_url):  # AC-002.1
    c = _use(_store(postgres_url))
    created = []
    for title, due in [("first", "2027-01-31"), ("second", None), ("third", "2027-03-01")]:
        r = c.post("/tasks", json={"title": title, "due_date": due})
        assert r.status_code == 201
        created.append(r.json())
    c = _use(_store(postgres_url))  # every instance replaced
    r = c.get("/tasks")
    assert r.status_code == 200
    assert r.json() == created
    assert [t["title"] for t in r.json()] == ["first", "second", "third"]


def test_two_instances_share_tasks(postgres_url):  # AC-002.2
    a, b = _store(postgres_url), _store(postgres_url)
    ca = _use(a)
    created = ca.post("/tasks", json={"title": "shared"}).json()
    for store in (a, b):
        listed = _use(store).get("/tasks").json()
        assert [t for t in listed if t["id"] == created["id"]] == [created]
        assert len(listed) == 1
    created_b = _use(b).post("/tasks", json={"title": "from b"}).json()
    assert created_b["id"] != created["id"]
    for store in (a, b):
        listed = _use(store).get("/tasks").json()
        assert [t["title"] for t in listed] == ["shared", "from b"]
        assert len({t["id"] for t in listed}) == 2


def test_create_and_list_last_entry(postgres_url):  # AC-002.3
    c = _use(_store(postgres_url))
    assert c.post("/tasks", json={"title": "earlier"}).status_code == 201
    r = c.post("/tasks", json={"title": "  Buy milk  ", "due_date": "2027-01-31"})
    assert r.status_code == 201
    body = r.json()
    assert isinstance(body["id"], int) and body["id"] > 0
    assert body["title"] == "Buy milk"
    assert body["due_date"] == "2027-01-31"
    listed = c.get("/tasks")
    assert listed.status_code == 200
    assert isinstance(listed.json(), list)
    assert listed.json()[-1] == body


def test_create_without_due_date_is_null(postgres_url):  # AC-002.3
    c = _use(_store(postgres_url))
    r = c.post("/tasks", json={"title": "Call Bob"})
    assert r.status_code == 201
    assert r.json()["due_date"] is None
    assert c.get("/tasks").json()[-1]["due_date"] is None


def test_title_of_200_chars_accepted(postgres_url):  # AC-002.3
    c = _use(_store(postgres_url))
    assert c.post("/tasks", json={"title": "x" * 200}).status_code == 201


@pytest.mark.parametrize(
    "payload,field",
    [
        ({}, "title"),
        ({"due_date": "2027-01-31"}, "title"),
        ({"title": 5}, "title"),
        ({"title": None}, "title"),
        ({"title": ""}, "title"),
        ({"title": "   "}, "title"),
        ({"title": "x" * 201}, "title"),
        ({"title": "ok", "due_date": "31.01.2027"}, "due_date"),
        ({"title": "ok", "due_date": "2027-02-30"}, "due_date"),
        ({"title": "ok", "due_date": "tomorrow"}, "due_date"),
        ({"title": "ok", "due_date": 20270131}, "due_date"),
    ],
)
def test_invalid_input_rejected_and_not_stored(postgres_url, payload, field):  # AC-002.4
    c = _use(_store(postgres_url))
    r = c.post("/tasks", json=payload)
    assert r.status_code == 422
    assert field in _error_fields(r)
    assert c.get("/tasks").json() == []


def test_empty_database_lists_empty_array(postgres_url):  # AC-002.5
    c = _use(_store(postgres_url))
    r = c.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []


@pytest.fixture()
def proxy(postgres_url) -> Iterator[OutageProxy]:
    with OutageProxy.for_url(postgres_url) as p:
        yield p


def test_outage_answers_503_and_stores_nothing(postgres_url, proxy):  # AC-002.6
    c = _use(_store(proxy.url))
    assert c.post("/tasks", json={"title": "before"}).status_code == 201
    proxy.cut()

    start = time.monotonic()
    r = c.get("/tasks")
    assert time.monotonic() - start < 3
    assert r.status_code == 503
    assert r.json() == UNAVAILABLE

    start = time.monotonic()
    r = c.post("/tasks", json={"title": "during outage"})
    assert time.monotonic() - start < 3
    assert r.status_code == 503
    assert r.json() == UNAVAILABLE

    assert c.get("/ready").status_code == 503
    assert c.get("/health").status_code == 200
    assert c.get("/health").json() == {"status": "ok"}

    # nothing was stored: read through the direct URL
    direct = _use(_store(postgres_url)).get("/tasks").json()
    assert [t["title"] for t in direct] == ["before"]


def test_service_starts_while_database_is_down(postgres_url, proxy):  # AC-002.6
    proxy.cut()
    c = _use(_store(proxy.url))  # created while the database is unreachable
    assert c.get("/health").status_code == 200
    assert c.get("/ready").status_code == 503
    r = c.get("/tasks")
    assert r.status_code == 503
    assert r.json() == UNAVAILABLE
    r = c.post("/tasks", json={"title": "nope"})
    assert r.status_code == 503
    assert r.json() == UNAVAILABLE


def test_missing_database_url_means_unavailable():  # AC-002.6
    c = _use(_store(""))
    assert c.get("/health").status_code == 200
    assert c.get("/ready").status_code == 503
    assert c.get("/tasks").status_code == 503


def test_ready_without_outage(postgres_url):  # AC-002.7
    c = _use(_store(postgres_url))
    r = c.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready"}


def test_recovers_without_restart(postgres_url, proxy):  # AC-002.7
    c = _use(_store(proxy.url))
    assert c.post("/tasks", json={"title": "before"}).status_code == 201
    proxy.cut()
    assert c.get("/tasks").status_code == 503
    assert c.get("/ready").status_code == 503
    proxy.restore()
    assert _wait_ready(c, 10)
    r = c.get("/tasks")
    assert r.status_code == 200
    assert [t["title"] for t in r.json()] == ["before"]
    assert c.post("/tasks", json={"title": "after"}).status_code == 201
    assert [t["title"] for t in c.get("/tasks").json()] == ["before", "after"]


def test_table_created_on_first_connection_after_outage(postgres_url, proxy):  # AC-002.7
    proxy.cut()
    c = _use(_store(proxy.url))  # started while down; table does not exist yet
    assert c.get("/tasks").status_code == 503
    proxy.restore()
    assert _wait_ready(c, 10)
    r = c.get("/tasks")
    assert r.status_code == 200
    assert r.json() == []
    created = c.post("/tasks", json={"title": "first"})
    assert created.status_code == 201
    assert c.get("/tasks").json() == [created.json()]


def test_table_recreated_if_missing_after_outage(postgres_url, proxy):  # AC-002.7
    import psycopg

    c = _use(_store(proxy.url))
    assert c.get("/ready").status_code == 200  # the store creates the table
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        row = conn.execute("SELECT to_regclass('public.tasks')").fetchone()
        assert row is not None and row[0] is not None
        conn.execute("DROP TABLE tasks")
        row = conn.execute("SELECT to_regclass('public.tasks')").fetchone()
        assert row is not None and row[0] is None
    proxy.cut()
    assert c.get("/ready").status_code == 503
    proxy.restore()
    assert _wait_ready(c, 10)
    with psycopg.connect(postgres_url) as conn:
        row = conn.execute("SELECT to_regclass('public.tasks')").fetchone()
    assert row is not None and row[0] is not None
    assert c.get("/tasks").json() == []
