from __future__ import annotations

import pytest
import requests
import responses

from timesheet.harvest_client import HarvestClient, HarvestProject, HarvestTask


@pytest.fixture
def harvest():
    return HarvestClient(account_id="123456", access_token="test-access-token")


@responses.activate
def test_list_active_projects_pagination(harvest):
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/projects",
        json={
            "projects": [
                {"id": 101, "name": "Client Project A", "code": "CPA"},
            ],
            "links": {"next": "https://api.harvestapp.com/v2/projects?page=2"},
        },
        status=200,
    )
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/projects?page=2",
        json={
            "projects": [
                {"id": 102, "name": "Internal Project", "code": None},
            ],
            "links": {"next": None},
        },
        status=200,
    )

    projects = harvest.list_active_projects()
    assert len(projects) == 2
    assert projects[0] == HarvestProject(id=101, name="Client Project A", code="CPA")
    assert projects[1] == HarvestProject(id=102, name="Internal Project", code=None)


@responses.activate
def test_list_project_tasks(harvest):
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/projects/101/task_assignments",
        json={
            "task_assignments": [
                {
                    "id": 1,
                    "is_active": True,
                    "task": {"id": 201, "name": "Development"},
                },
                {
                    "id": 2,
                    "is_active": False,
                    "task": {"id": 202, "name": "Archived Task"},
                },
                {
                    "id": 3,
                    "is_active": True,
                    "task": {"id": 203, "name": "Meetings"},
                },
            ],
            "links": {"next": None},
        },
        status=200,
    )

    tasks = harvest.list_project_tasks(101)
    assert len(tasks) == 2
    assert tasks[0] == HarvestTask(id=201, name="Development")
    assert tasks[1] == HarvestTask(id=203, name="Meetings")


@responses.activate
def test_create_time_entry(harvest):
    def request_callback(request):
        import json
        payload = json.loads(request.body)
        assert payload["project_id"] == 101
        assert payload["task_id"] == 201
        assert payload["spent_date"] == "2026-07-06"
        assert payload["hours"] == 3.75
        assert payload["notes"] == "SCRUM-10 Fix authentication bug"
        return (201, {}, json.dumps({"id": 999, **payload}))

    responses.add_callback(
        responses.POST,
        "https://api.harvestapp.com/v2/time_entries",
        callback=request_callback,
        content_type="application/json",
    )

    res = harvest.create_time_entry(
        project_id=101,
        task_id=201,
        spent_date="2026-07-06",
        hours=3.75,
        notes="SCRUM-10 Fix authentication bug",
    )
    assert res["id"] == 999
    assert res["hours"] == 3.75


@responses.activate
def test_list_time_entries(harvest):
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/time_entries",
        json={
            "time_entries": [
                {"id": 1, "spent_date": "2026-07-06", "hours": 2.0},
                {"id": 2, "spent_date": "2026-07-07", "hours": 4.5},
            ],
            "links": {"next": None},
        },
        status=200,
    )

    entries = harvest.list_time_entries("2026-07-06", "2026-07-10")
    assert len(entries) == 2
    assert entries[0]["id"] == 1


@responses.activate
def test_harvest_error_handling(harvest):
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/projects",
        json={"message": "Account inactive"},
        status=403,
    )

    with pytest.raises(requests.HTTPError, match="Account inactive"):
        harvest.list_active_projects()
