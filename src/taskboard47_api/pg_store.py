"""PostgreSQL-backed task store: one short-lived connection per call, no pool."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

import psycopg
import structlog

from taskboard47_api.task_models import DatabaseUnavailable, Task, TaskCreate

logger = structlog.get_logger(__name__)

_T = TypeVar("_T")

_SCHEMA_LOCK_KEY = 470002

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title      TEXT NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    due_date   DATE NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class PostgresTaskStore:
    """Implements TaskRepository on PostgreSQL; never connects in __init__."""

    def __init__(
        self,
        database_url: str | None,
        *,
        connect_timeout: int = 2,
        statement_timeout_ms: int = 2000,
        ping_connect_timeout: int = 1,
        ping_statement_timeout_ms: int = 1000,
    ) -> None:
        self._url = database_url or ""
        self._connect_timeout = connect_timeout
        self._statement_timeout_ms = statement_timeout_ms
        self._ping_connect_timeout = ping_connect_timeout
        self._ping_statement_timeout_ms = ping_statement_timeout_ms
        self._schema_ready = False
        self._schema_lock = threading.Lock()
        if not self._url:
            logger.warning("database_url_missing")

    def add(self, data: TaskCreate) -> Task:
        def run(conn: psycopg.Connection) -> Task:
            with conn.transaction():
                row = conn.execute(
                    "INSERT INTO tasks (title, due_date) VALUES (%s, %s) "
                    "RETURNING id, title, due_date",
                    (data.title, data.due_date),
                ).fetchone()
            if row is None:
                raise RuntimeError("INSERT ... RETURNING returned no row")
            return Task(id=row[0], title=row[1], due_date=row[2])

        return self._call("add", run)

    def list(self) -> list[Task]:
        def run(conn: psycopg.Connection) -> list[Task]:
            rows = conn.execute("SELECT id, title, due_date FROM tasks ORDER BY id").fetchall()
            return [Task(id=r[0], title=r[1], due_date=r[2]) for r in rows]

        return self._call("list", run)

    def ping(self) -> None:
        def run(conn: psycopg.Connection) -> None:
            conn.execute("SELECT 1")

        self._call("ping", run, ping=True)

    def _call(
        self, operation: str, fn: Callable[[psycopg.Connection], _T], ping: bool = False
    ) -> _T:
        if not self._url:
            raise DatabaseUnavailable("database url missing")
        connect_timeout = self._ping_connect_timeout if ping else self._connect_timeout
        statement_ms = self._ping_statement_timeout_ms if ping else self._statement_timeout_ms
        try:
            conn = psycopg.connect(
                self._url,
                connect_timeout=connect_timeout,
                options=f"-c statement_timeout={statement_ms}",
            )
            try:
                if not self._schema_ready:
                    self._ensure_schema(conn)
                return fn(conn)
            finally:
                conn.close()
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            logger.warning("database_unavailable", operation=operation, error=type(exc).__name__)
            with self._schema_lock:
                self._schema_ready = False
            raise DatabaseUnavailable("database unavailable") from exc

    def _ensure_schema(self, conn: psycopg.Connection) -> None:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK_KEY,))
            conn.execute(_CREATE_TABLE)
        with self._schema_lock:
            self._schema_ready = True
