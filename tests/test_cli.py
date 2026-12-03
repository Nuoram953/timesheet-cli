from __future__ import annotations

import json
from pathlib import Path
from click.testing import CliRunner
import pytest
import responses
import yaml

from timesheet.cli import cli


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def config_file(tmp_path: Path):
    cfg_path = tmp_path / "config.yaml"
    initial_cfg = {
        "jira": {
            "base_url": "https://test.atlassian.net",
            "email": "dev@test.com",
            "jql": (
                '(assignee = currentUser() AND updated >= "{start}" AND updated <= "{end} 23:59") '
                'OR status CHANGED BY currentUser() DURING ("{start}", "{end} 23:59")'
            ),
            "story_points_field": "customfield_10016",
            "epic_link_field": "customfield_10014",
        },
        "harvest": {
            "account_id": "12345",
        },
        "points_to_hours_ratio": 2.0,
        "hours_per_day": 7.5,
        "work_days": ["mon", "tue", "wed", "thu", "fri"],
        "recurring": [],
        "epic_mapping": {},
        "fill_projects": [],
    }
    with open(cfg_path, "w") as f:
        yaml.safe_dump(initial_cfg, f)
    return cfg_path


def test_cli_config_commands(runner, tmp_path: Path):
    cfg_file = tmp_path / "new_config.yaml"
    res = runner.invoke(cli, ["--config", str(cfg_file), "config", "init"])
    assert res.exit_code == 0
    assert "Wrote default config" in res.output
    assert cfg_file.exists()

    res_show = runner.invoke(cli, ["--config", str(cfg_file), "config", "show"])
    assert res_show.exit_code == 0
    assert "hours_per_day: 7.5" in res_show.output

    res_path = runner.invoke(cli, ["--config", str(cfg_file), "config", "path"])
    assert res_path.exit_code == 0
    assert str(cfg_file) in res_path.output


def test_cli_recurring_commands(runner, config_file: Path):
    # Add recurring meeting
    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "recurring",
            "add",
            "--name",
            "Daily Standup",
            "--days",
            "mon,tue,wed,thu,fri",
            "--duration-hours",
            "0.25",
            "--harvest-project-id",
            "100",
            "--harvest-task-id",
            "200",
        ],
    )
    assert res.exit_code == 0
    assert "Added recurring meeting 'Daily Standup'" in res.output

    # List recurring meetings
    res_list = runner.invoke(cli, ["--config", str(config_file), "recurring", "list"])
    assert res_list.exit_code == 0
    assert "Daily Standup" in res_list.output
    assert "0.25h" in res_list.output

    # Remove recurring meeting
    res_rm = runner.invoke(cli, ["--config", str(config_file), "recurring", "remove", "0"])
    assert res_rm.exit_code == 0
    assert "Removed 'Daily Standup'" in res_rm.output

    # Verify empty
    res_list2 = runner.invoke(cli, ["--config", str(config_file), "recurring", "list"])
    assert "No recurring meetings configured" in res_list2.output


def test_cli_fill_projects_commands(runner, config_file: Path):
    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "fill-projects",
            "add",
            "--label",
            "Internal Tooling",
            "--harvest-project-id",
            "300",
            "--harvest-task-id",
            "400",
            "--percent",
            "100",
        ],
    )
    assert res.exit_code == 0

    res_list = runner.invoke(cli, ["--config", str(config_file), "fill-projects", "list"])
    assert res_list.exit_code == 0
    assert "Internal Tooling" in res_list.output
    assert "Total: 100.0%" in res_list.output

    res_rm = runner.invoke(cli, ["--config", str(config_file), "fill-projects", "remove", "0"])
    assert res_rm.exit_code == 0
    assert "Removed 'Internal Tooling'" in res_rm.output


def test_cli_epics_commands(runner, config_file: Path):
    # Set epic mapping
    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "epics",
            "set",
            "SCRUM-10",
            "--harvest-project-id",
            "500",
            "--harvest-task-id",
            "600",
        ],
    )
    assert res.exit_code == 0
    assert "Saved mapping: SCRUM-10" in res.output

    # List mappings
    res_list = runner.invoke(cli, ["--config", str(config_file), "epics", "list"])
    assert res_list.exit_code == 0
    assert "SCRUM-10 -> project 500 / task 600" in res_list.output

    # Unset mapping
    res_unset = runner.invoke(cli, ["--config", str(config_file), "epics", "unset", "SCRUM-10"])
    assert res_unset.exit_code == 0
    assert "Removed mapping for SCRUM-10" in res_unset.output


@responses.activate
def test_cli_fill_dry_run_and_prompt_for_parent(runner, config_file: Path, monkeypatch):
    monkeypatch.setenv("JIRA_API_TOKEN", "fake-jira-token")
    monkeypatch.setenv("HARVEST_ACCESS_TOKEN", "fake-harvest-token")

    # Mock Jira Search
    responses.add(
        responses.GET,
        "https://test.atlassian.net/rest/api/3/search/jql",
        json={
            "isLast": True,
            "issues": [
                {
                    "key": "DEV-101",
                    "fields": {
                        "summary": "Implement feature X",
                        "customfield_10016": 2.0,
                        "parent": {
                            "key": "DEV-50",
                            "fields": {"summary": "Core Feature Epic"},
                        },
                    },
                }
            ],
        },
        status=200,
    )

    # Mock Harvest list projects
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/projects",
        json={
            "projects": [
                {"id": 1111, "name": "Platform Team", "code": "PLT"},
            ],
            "links": {"next": None},
        },
        status=200,
    )

    # Mock Harvest list project tasks
    responses.add(
        responses.GET,
        "https://api.harvestapp.com/v2/projects/1111/task_assignments",
        json={
            "task_assignments": [
                {
                    "id": 1,
                    "is_active": True,
                    "task": {"id": 2222, "name": "Software Engineering"},
                }
            ],
            "links": {"next": None},
        },
        status=200,
    )

    # Input: select project 0, select task 0
    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "fill",
            "--week-start",
            "2026-07-06",
            "--dry-run",
        ],
        input="0\n0\n",
    )

    assert res.exit_code == 0
    assert (
        'Querying Jira: (assignee = currentUser() AND updated >= "2026-07-06" '
        'AND updated <= "2026-07-10 23:59") OR status CHANGED BY currentUser() '
        'DURING ("2026-07-06", "2026-07-10 23:59")'
    ) in res.output
    assert "No Harvest mapping yet for Jira parent/epic 'DEV-50'" in res.output
    assert "Plan preview:" in res.output
    assert "DEV-50 Core Feature Epic" in res.output
    assert "(dry run -- nothing written to Harvest)" in res.output

    # Verify that the mapping was persisted to config.yaml
    with open(config_file) as f:
        saved_cfg = yaml.safe_load(f)
    assert "DEV-50" in saved_cfg["epic_mapping"]
    assert saved_cfg["epic_mapping"]["DEV-50"]["harvest_project_id"] == 1111
    assert saved_cfg["epic_mapping"]["DEV-50"]["harvest_task_id"] == 2222


@responses.activate
def test_cli_fill_submit_yes(runner, config_file: Path, monkeypatch):
    monkeypatch.setenv("JIRA_API_TOKEN", "fake-jira-token")
    monkeypatch.setenv("HARVEST_ACCESS_TOKEN", "fake-harvest-token")

    # Add pre-existing epic mapping
    with open(config_file) as f:
        cfg = yaml.safe_load(f)
    cfg["epic_mapping"]["DEV-50"] = {
        "harvest_project_id": 1111,
        "harvest_task_id": 2222,
    }
    with open(config_file, "w") as f:
        yaml.safe_dump(cfg, f)

    # Mock Jira Search
    responses.add(
        responses.GET,
        "https://test.atlassian.net/rest/api/3/search/jql",
        json={
            "isLast": True,
            "issues": [
                {
                    "key": "DEV-101",
                    "fields": {
                        "summary": "Fix login bug",
                        "customfield_10016": 1.0,
                        "parent": {
                            "key": "DEV-50",
                            "fields": {"summary": "Core Feature Epic"},
                        },
                    },
                }
            ],
        },
        status=200,
    )

    # Mock Harvest create time entry
    responses.add(
        responses.POST,
        "https://api.harvestapp.com/v2/time_entries",
        json={"id": 9999, "hours": 2.0},
        status=201,
    )

    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "fill",
            "--week-start",
            "2026-07-06",
            "--yes",
        ],
    )

    assert res.exit_code == 0
    assert "Successfully submitted 1 entries to Harvest." in res.output


@responses.activate
def test_cli_fill_verbose_ok(runner, config_file: Path, monkeypatch):
    monkeypatch.setenv("JIRA_API_TOKEN", "fake-jira-token")
    monkeypatch.setenv("HARVEST_ACCESS_TOKEN", "fake-harvest-token")

    responses.add(
        responses.GET,
        "https://test.atlassian.net/rest/api/3/search/jql",
        json={"isLast": True, "issues": []},
        status=200,
    )

    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "fill",
            "--week-start",
            "2026-07-06",
            "--dry-run",
            "--verbose",
        ],
    )

    assert res.exit_code == 0
    assert "Jira HTTP 200" in res.output
    assert 'Jira response: {"isLast": true, "issues": []}' in res.output
    assert "Found 0 issue(s)." in res.output


@responses.activate
def test_cli_fill_verbose_error(runner, config_file: Path, monkeypatch):
    monkeypatch.setenv("JIRA_API_TOKEN", "fake-jira-token")
    monkeypatch.setenv("HARVEST_ACCESS_TOKEN", "fake-harvest-token")

    responses.add(
        responses.GET,
        "https://test.atlassian.net/rest/api/3/search/jql",
        json={"errorMessage": "Site temporarily unavailable"},
        status=404,
    )

    res = runner.invoke(
        cli,
        [
            "--config",
            str(config_file),
            "fill",
            "--week-start",
            "2026-07-06",
            "--dry-run",
            "-v",
        ],
    )

    assert res.exit_code != 0
    assert "Jira HTTP 404" in res.output
    assert "Site temporarily unavailable" in res.output
