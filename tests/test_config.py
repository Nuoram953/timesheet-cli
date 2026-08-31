from __future__ import annotations

import os
from pathlib import Path
import pytest
import yaml

from timesheet import config as cfgmod


def test_default_config_structure():
    assert "jira" in cfgmod.DEFAULT_CONFIG
    assert "harvest" in cfgmod.DEFAULT_CONFIG
    assert cfgmod.DEFAULT_CONFIG["jira"]["story_points_field"] == "customfield_10016"
    assert cfgmod.DEFAULT_CONFIG["work_days"] == ["mon", "tue", "wed", "thu", "fri"]


def test_config_path_default_and_override():
    default_p = cfgmod.config_path()
    assert default_p == cfgmod.DEFAULT_CONFIG_PATH

    custom_p = cfgmod.config_path("/tmp/custom_config.yaml")
    assert custom_p == Path("/tmp/custom_config.yaml")


def test_load_and_save_config(tmp_path: Path):
    cfg_file = tmp_path / "config.yaml"
    assert not cfg_file.exists()

    with pytest.raises(FileNotFoundError):
        cfgmod.load_config(cfg_file)

    test_data = {
        "jira": {
            "base_url": "https://example.atlassian.net",
            "email": "dev@example.com",
        },
        "points_to_hours_ratio": 2.5,
        "recurring": [
            {
                "name": "Sync",
                "days": ["mon"],
                "duration_hours": 0.5,
                "harvest_project_id": 10,
                "harvest_task_id": 20,
            }
        ],
    }

    cfgmod.save_config(test_data, cfg_file)
    assert cfg_file.exists()

    loaded = cfgmod.load_config(cfg_file)
    assert loaded["jira"]["base_url"] == "https://example.atlassian.net"
    assert loaded["jira"]["email"] == "dev@example.com"
    # Preserved defaults
    assert loaded["jira"]["story_points_field"] == "customfield_10016"
    assert loaded["points_to_hours_ratio"] == 2.5
    assert len(loaded["recurring"]) == 1
    assert loaded["recurring"][0]["name"] == "Sync"


def test_get_secret(monkeypatch):
    monkeypatch.setenv("JIRA_API_TOKEN", "secret-token-123")
    assert cfgmod.get_secret("jira_api_token") == "secret-token-123"

    monkeypatch.delenv("JIRA_API_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="Missing required environment variable JIRA_API_TOKEN"):
        cfgmod.get_secret("jira_api_token")


def test_get_config_or_secret(monkeypatch):
    cfg = {
        "jira": {
            "base_url": "https://config-url.atlassian.net",
        }
    }
    # Found in config
    assert (
        cfgmod.get_config_or_secret(cfg, ["jira", "base_url"], "jira_base_url")
        == "https://config-url.atlassian.net"
    )

    # Missing in config, fallback to env var
    monkeypatch.setenv("JIRA_EMAIL", "env@example.com")
    assert (
        cfgmod.get_config_or_secret(cfg, ["jira", "email"], "jira_email")
        == "env@example.com"
    )
