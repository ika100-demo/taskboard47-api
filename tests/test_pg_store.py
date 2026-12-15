"""Unit tests of PostgresTaskStore on a throwaway Postgres database."""

from __future__ import annotations

import threading
import time
from datetime import date

import psycopg
import pytest

from scripts.outage_proxy import OutageProxy
from taskboard47_api.pg_store import PostgresTaskStore
from taskboard47_api.task_models import DatabaseUnavailable, TaskCreate


def _task(title: str, due: str | None = None) -> TaskCreate:
    return TaskCreate.model_validate({"title": title, "due_date": due})


def test_ids_increase_and_list_is_ordered(postgres_url: str) -> None:
    store = PostgresTaskStore(postgres_url)
    first = store.add(_task("a"))
    second = store.add(_task("b", "2030-01-02"))
    assert 0 < first.id < second.id
    assert [t.title for t in store.list()] == ["a", "b"]
    assert store.list()[1].due_date == date(2030, 1, 2)


def test_empty_database_lists_nothing(postgres_url: str) -> None:
    assert PostgresTaskStore(postgres_url).list() == []


def test_two_stores_see_each_others_tasks_once(postgres_url: str) -> None:
    a, b = PostgresTaskStore(postgres_url), PostgresTaskStore(postgres_url)
    created = a.add(_task("shared"))
    assert a.list() == [created]
    assert b.list() == [created]
    other = b.add(_task("other"))
    assert other.id != created.id


def test_new_store_sees_earlier_tasks(postgres_url: str) -> None:
    created = PostgresTaskStore(postgres_url).add(_task("kept"))
    assert PostgresTaskStore(postgres_url).list() == [created]


def test_concurrent_first_use_creates_table(postgres_url: str) -> None:
    stores = [PostgresTaskStore(postgres_url) for _ in range(4)]
    errors: list[BaseException] = []
    barrier = threading.Barrier(len(stores))

    def work(store: PostgresTaskStore) -> None:
        try:
            barrier.wait()
            store.add(_task("x"))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    tasks = stores[0].list()
    assert len(tasks) == len(stores)
    assert len({t.id for t in tasks}) == len(stores)


def test_long_title_and_null_due_date_round_trip(postgres_url: str) -> None:
    store = PostgresTaskStore(postgres_url)
    title = "t" * 200
    created = store.add(_task(title))
    assert created.title == title
    assert created.due_date is None
    assert store.list() == [created]


def test_missing_url_raises_database_unavailable() -> None:
    for url in (None, ""):
        store = PostgresTaskStore(url)
        with pytest.raises(DatabaseUnavailable):
            store.add(_task("x"))
        with pytest.raises(DatabaseUnavailable):
            store.list()
        with pytest.raises(DatabaseUnavailable):
            store.ping()


def test_outage_raises_within_three_seconds_then_recovers(postgres_url: str) -> None:
    with OutageProxy.for_url(postgres_url) as proxy:
        store = PostgresTaskStore(proxy.url)
        before = store.add(_task("before"))
        proxy.cut()
        for call in (lambda: store.add(_task("lost")), store.list, store.ping):
            start = time.monotonic()
            with pytest.raises(DatabaseUnavailable):
                call()
            assert time.monotonic() - start < 3
        proxy.restore()
        store.ping()
        assert store.list() == [before]
    with psycopg.connect(postgres_url) as conn:
        assert conn.execute("SELECT count(*) FROM tasks").fetchone() == (1,)


def test_store_created_during_outage_works_after_restore(postgres_url: str) -> None:
    with OutageProxy.for_url(postgres_url) as proxy:
        proxy.cut()
        store = PostgresTaskStore(proxy.url)
        with pytest.raises(DatabaseUnavailable):
            store.ping()
        proxy.restore()
        store.ping()
        created = store.add(_task("late"))
        assert store.list() == [created]
