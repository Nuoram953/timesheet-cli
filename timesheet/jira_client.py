"""Minimal Jira Cloud REST client -- just enough to find issues worked on
in a given week, and their parent/epic + story points.

No worklogs are used (per user's setup, worklogs aren't tracked); instead
we look at assigned/updated issues and read story points off a custom
field.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

import requests


@dataclass
class Issue:
    key: str
    summary: str
    story_points: float | None
    epic_key: str
    epic_name: str


class JiraClient:
    def __init__(
        self,
        base_url: str,
        email: str,
        api_token: str,
        story_points_field: str = "customfield_10016",
        epic_link_field: str = "customfield_10014",
    ):
        self.base_url = base_url.rstrip("/")
        self.story_points_field = story_points_field
        self.epic_link_field = epic_link_field
        token = base64.b64encode(f"{email}:{api_token}".encode()).decode()
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

    def search_issues(self, jql: str) -> list[Issue]:
        fields = [
            "summary",
            "parent",
            "issuetype",
            self.story_points_field,
            self.epic_link_field,
        ]
        issues: list[Issue] = []
        next_token: str | None = None
        start_at = 0
        max_results = 100

        while True:
            body: dict[str, Any] = {
                "jql": jql,
                "fields": fields,
                "maxResults": max_results,
            }
            if next_token:
                body["nextPageToken"] = next_token
            else:
                body["startAt"] = start_at

            resp = self._execute_search(body)
            data = resp.json()
            raw_issues = data.get("issues", [])
            for raw in raw_issues:
                issues.append(self._parse_issue(raw))

            # Handle pagination
            next_token = data.get("nextPageToken")
            total = data.get("total")

            if next_token:
                if not raw_issues:
                    break
            elif total is not None:
                start_at += len(raw_issues)
                if start_at >= total or not raw_issues:
                    break
            else:
                if not raw_issues or len(raw_issues) < max_results:
                    break
                start_at += len(raw_issues)

        return issues

    def _execute_search(self, body: dict[str, Any]) -> requests.Response:
        endpoints = [
            f"{self.base_url}/rest/api/3/search",
            f"{self.base_url}/rest/api/3/search/jql",
            f"{self.base_url}/rest/api/2/search",
        ]
        last_resp = None
        for endpoint in endpoints:
            try:
                resp = self.session.post(endpoint, json=body)
                if resp.status_code in (404, 405):
                    last_resp = resp
                    continue
                self._check_response(resp)
                return resp
            except requests.HTTPError:
                raise
            except Exception as e:
                # If connection failed or other issue, try next endpoint if 404/405 was not returned
                pass

        if last_resp is not None:
            self._check_response(last_resp)
        raise RuntimeError(f"Could not connect to Jira search endpoint at {self.base_url}")

    def _check_response(self, resp: requests.Response) -> None:
        if resp.ok:
            return
        msg = f"Jira API error ({resp.status_code})"
        try:
            err_data = resp.json()
            if "errorMessages" in err_data and err_data["errorMessages"]:
                msg += f": {'; '.join(err_data['errorMessages'])}"
            elif "errorMessage" in err_data:
                msg += f": {err_data['errorMessage']}"
            elif "message" in err_data:
                msg += f": {err_data['message']}"
            elif "errors" in err_data and err_data["errors"]:
                msg += f": {err_data['errors']}"
        except Exception:
            if resp.text:
                msg += f": {resp.text[:300]}"
        raise requests.HTTPError(msg, response=resp)

    def _parse_issue(self, raw: dict) -> Issue:
        f = raw.get("fields", {})
        sp_raw = f.get(self.story_points_field)
        story_points: float | None = None
        if sp_raw is not None:
            try:
                story_points = float(sp_raw)
            except (ValueError, TypeError):
                story_points = None

        key = raw.get("key", "")
        summary = f.get("summary", "")

        parent = f.get("parent")
        epic_link = f.get(self.epic_link_field)

        if parent and isinstance(parent, dict):
            parent_key = parent.get("key", key)
            parent_fields = parent.get("fields") or {}
            parent_summary = parent_fields.get("summary") or parent.get("summary") or parent_key
            epic_key = parent_key
            epic_name = parent_summary
        elif epic_link and isinstance(epic_link, str):
            epic_key = epic_link
            epic_name = epic_link
        else:
            # Standalone ticket / Epic itself
            epic_key = key
            epic_name = summary or key

        return Issue(
            key=key,
            summary=summary,
            story_points=story_points,
            epic_key=epic_key,
            epic_name=epic_name,
        )

