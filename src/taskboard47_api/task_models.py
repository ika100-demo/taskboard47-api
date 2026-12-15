"""Task models, the repository protocol and the storage-unavailable error."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Protocol

from pydantic import BaseModel, BeforeValidator, StringConstraints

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


class DatabaseUnavailable(Exception):  # noqa: N818
    """The task storage cannot be reached. The message never contains a URL."""


class TaskRepository(Protocol):
    def add(self, data: TaskCreate) -> Task: ...

    def list(self) -> list[Task]:
        """Return all tasks in ascending id order."""
        ...

    def ping(self) -> None:
        """Raise DatabaseUnavailable when the storage is not ready."""
        ...
