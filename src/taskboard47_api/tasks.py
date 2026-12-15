"""Tasks feature: in-memory store and router."""

from __future__ import annotations

import functools
import os
import threading
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from taskboard47_api.pg_store import PostgresTaskStore
from taskboard47_api.task_models import (
    DatabaseUnavailable,
    Task,
    TaskCreate,
    TaskRepository,
    _parse_iso_date,
)

__all__ = [
    "DatabaseUnavailable",
    "Task",
    "TaskCreate",
    "TaskRepository",
    "TaskStore",
    "_parse_iso_date",
    "database_unavailable_handler",
    "get_task_store",
    "router",
]

logger = structlog.get_logger(__name__)


class TaskStore:
    """Thread-safe in-memory task store."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: list[Task] = []
        self._counter = 0

    def add(self, data: TaskCreate) -> Task:
        with self._lock:
            self._counter += 1
            task = Task(id=self._counter, title=data.title, due_date=data.due_date)
            self._tasks.append(task)
            return task

    def list(self) -> list[Task]:
        with self._lock:
            return self._tasks.copy()

    def ping(self) -> None:
        return None


@functools.cache
def _postgres_store() -> PostgresTaskStore:
    return PostgresTaskStore(os.environ.get("DATABASE_URL"))


def get_task_store() -> PostgresTaskStore:
    """Process-wide Postgres store, created lazily (never connects here)."""
    return _postgres_store()


async def database_unavailable_handler(request: Request, exc: DatabaseUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "database unavailable"})


router = APIRouter(tags=["tasks"])


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(
    data: TaskCreate, store: Annotated[TaskRepository, Depends(get_task_store)]
) -> Task:
    task = store.add(data)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: Annotated[TaskRepository, Depends(get_task_store)]) -> list[Task]:
    return store.list()
