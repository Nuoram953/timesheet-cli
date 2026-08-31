from __future__ import annotations

import json
import pytest
import responses

from timesheet.jira_client import JiraClient, Issue


@pytest.fixture
def jira():
    return JiraClient(
        base_url="https://test.atlassian.net",
        email="user@test.com",
        api_token="dummy-token",
        story_points_field="customfield_10016",
        epic_link_field="customfield_10014",
    )


def test_parse_issue_with_parent_epic(jira):
    raw = {
        "key": "DEV-101",
        "fields": {
            "summary": "Implement feature A",
            "customfield_10016": 3.5,
            "parent": {
                "key": "DEV-50",
                "fields": {
                    "summary": "Core System Epic",
                    "issuetype": {"name": "Epic"},
                },
            },
        },
    }
    issue = jira._parse_issue(raw)
    assert issue.key == "DEV-101"
    assert issue.summary == "Implement feature A"
    assert issue.story_points == 3.5
    assert issue.epic_key == "DEV-50"
    assert issue.epic_name == "Core System Epic"


def test_parse_issue_with_parent_story_or_task(jira):
    raw = {
        "key": "DEV-102",
        "fields": {
            "summary": "Sub-task for UI fixes",
            "customfield_10016": 1.0,
            "parent": {
                "key": "DEV-80",
                "fields": {
                    "summary": "User Interface Overhaul",
                    "issuetype": {"name": "Story"},
                },
            },
        },
    }
    issue = jira._parse_issue(raw)
    assert issue.key == "DEV-102"
    assert issue.summary == "Sub-task for UI fixes"
    assert issue.story_points == 1.0
    assert issue.epic_key == "DEV-80"
    assert issue.epic_name == "User Interface Overhaul"


def test_parse_issue_with_classic_epic_link(jira):
    raw = {
        "key": "DEV-103",
        "fields": {
            "summary": "Backend API task",
            "customfield_10016": 2,
            "customfield_10014": "DEV-20",
        },
    }
    issue = jira._parse_issue(raw)
    assert issue.key == "DEV-103"
    assert issue.summary == "Backend API task"
    assert issue.story_points == 2.0
    assert issue.epic_key == "DEV-20"
    assert issue.epic_name == "DEV-20"


def test_parse_standalone_issue_no_parent(jira):
    raw = {
        "key": "DEV-104",
        "fields": {
            "summary": "Ad-hoc task",
            "customfield_10016": None,
        },
    }
    issue = jira._parse_issue(raw)
    assert issue.key == "DEV-104"
    assert issue.summary == "Ad-hoc task"
    assert issue.story_points is None
    assert issue.epic_key == "DEV-104"
    assert issue.epic_name == "Ad-hoc task"


@responses.activate
def test_search_issues_pagination_start_at(jira):
    responses.add(
        responses.POST,
        "https://test.atlassian.net/rest/api/3/search",
        json={
            "startAt": 0,
            "total": 2,
            "issues": [
                {
                    "key": "DEV-1",
                    "fields": {
                        "summary": "Issue 1",
                        "customfield_10016": 1.0,
                    },
                }
            ],
        },
        status=200,
    )
    responses.add(
        responses.POST,
        "https://test.atlassian.net/rest/api/3/search",
        json={
            "startAt": 1,
            "total": 2,
            "issues": [
                {
                    "key": "DEV-2",
                    "fields": {
                        "summary": "Issue 2",
                        "customfield_10016": 2.0,
                    },
                }
            ],
        },
        status=200,
    )

    issues = jira.search_issues("project = DEV")
    assert len(issues) == 2
    assert issues[0].key == "DEV-1"
    assert issues[1].key == "DEV-2"


@responses.activate
def test_search_issues_pagination_next_page_token(jira):
    responses.add(
        responses.POST,
        "https://test.atlassian.net/rest/api/3/search",
        json={
            "nextPageToken": "token-page-2",
            "issues": [
                {
                    "key": "DEV-1",
                    "fields": {
                        "summary": "Issue 1",
                        "customfield_10016": 1.0,
                    },
                }
            ],
        },
        status=200,
    )
    responses.add(
        responses.POST,
        "https://test.atlassian.net/rest/api/3/search",
        json={
            "nextPageToken": None,
            "issues": [
                {
                    "key": "DEV-2",
                    "fields": {
                        "summary": "Issue 2",
                        "customfield_10016": 2.0,
                    },
                }
            ],
        },
        status=200,
    )

    issues = jira.search_issues("project = DEV")
    assert len(issues) == 2


@responses.activate
def test_search_issues_fallback_to_jql_endpoint(jira):
    responses.add(
        responses.POST,
        "https://test.atlassian.net/rest/api/3/search",
        status=404,
    )
    responses.add(
        responses.POST,
        "https://test.atlassian.net/rest/api/3/search/jql",
        json={
            "issues": [
                {
                    "key": "DEV-1",
                    "fields": {
                        "summary": "Issue 1",
                    },
                }
            ]
        },
        status=200,
    )

    issues = jira.search_issues("project = DEV")
    assert len(issues) == 1
    assert issues[0].key == "DEV-1"
