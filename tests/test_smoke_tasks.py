"""Smoke tests for spec 001 (AC-001.1, AC-001.3): reach the service via its URL only."""

from __future__ import annotations

import json
import urllib.request
import uuid

import pytest


def _request(url: str, data: dict | None = None) -> tuple[int, object]:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return response.status, json.load(response)


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_create_task(smoke_base_url: str) -> None:  # AC-001.1
    title = f"smoke-{uuid.uuid4()}"
    status, body = _request(smoke_base_url + "/tasks", {"title": title, "due_date": "2027-01-31"})
    assert status == 201
    assert isinstance(body, dict)
    assert isinstance(body["id"], int)
    assert body["title"] == title
    assert body["due_date"] == "2027-01-31"


@pytest.mark.smoke
@pytest.mark.writes
def test_smoke_created_task_is_listed(smoke_base_url: str) -> None:  # AC-001.3
    title = f"smoke-{uuid.uuid4()}"
    _, created = _request(smoke_base_url + "/tasks", {"title": title})
    status, listed = _request(smoke_base_url + "/tasks")
    assert status == 200
    assert isinstance(listed, list)
    assert listed.count(created) == 1


@pytest.mark.smoke
def test_smoke_list_tasks_readable(smoke_base_url: str) -> None:  # AC-001.3
    status, listed = _request(smoke_base_url + "/tasks")
    assert status == 200
    assert isinstance(listed, list)
