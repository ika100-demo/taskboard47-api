"""Tasks feature: models, in-memory store and router."""

from __future__ import annotations

import re
import threading
from datetime import date
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends
from pydantic import BaseModel, BeforeValidator, StringConstraints

logger = structlog.get_logger(__name__)

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_iso_date(value: object) -> object:
    """Accept None or a YYYY-MM-DD string; reject everything else."""
    if value is None:
        return None
    if isinstance(value, str) and _ISO_DATE.match(value):
        return date.fromisoformat(value)
    raise ValueError("due_date must be a calendar date in the form YYYY-MM-DD")


class TaskCreate(BaseModel):
    title: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    ]
    due_date: Annotated[date | None, BeforeValidator(_parse_iso_date)] = None


class Task(BaseModel):
    id: int
    title: str
    due_date: date | None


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


_store = TaskStore()


def get_task_store() -> TaskStore:
    return _store


router = APIRouter(tags=["tasks"])


@router.post("/tasks", status_code=201, response_model=Task)
def create_task(data: TaskCreate, store: Annotated[TaskStore, Depends(get_task_store)]) -> Task:
    task = store.add(data)
    logger.info("task_created", task_id=task.id)
    return task


@router.get("/tasks", response_model=list[Task])
def list_tasks(store: Annotated[TaskStore, Depends(get_task_store)]) -> list[Task]:
    return store.list()
