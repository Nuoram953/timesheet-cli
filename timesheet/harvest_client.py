"""Minimal Harvest v2 REST client."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

API_BASE = "https://api.harvestapp.com/v2"


@dataclass
class HarvestProject:
    id: int
    name: str
    code: str | None


@dataclass
class HarvestTask:
    id: int
    name: str


class HarvestClient:
    def __init__(self, account_id: str, access_token: str):
        self.session = requests.Session()
        self.session.headers.update({
            "Harvest-Account-Id": str(account_id),
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "timesheet-cli (personal use)",
        })

    def _check_response(self, resp: requests.Response) -> None:
        if resp.ok:
            return
        msg = f"Harvest API error ({resp.status_code})"
        try:
            err_data = resp.json()
            if "message" in err_data:
                msg += f": {err_data['message']}"
            elif "error_description" in err_data:
                msg += f": {err_data['error_description']}"
            elif "error" in err_data:
                msg += f": {err_data['error']}"
        except Exception:
            if resp.text:
                msg += f": {resp.text[:300]}"
        raise requests.HTTPError(msg, response=resp)

    def list_active_projects(self) -> list[HarvestProject]:
        projects: list[HarvestProject] = []
        url = f"{API_BASE}/projects"
        params: dict[str, Any] | None = {"is_active": "true", "per_page": 100}
        while url:
            resp = self.session.get(url, params=params)
            self._check_response(resp)
            data = resp.json()
            for p in data.get("projects", []):
                projects.append(
                    HarvestProject(id=p["id"], name=p["name"], code=p.get("code"))
                )
            url = data.get("links", {}).get("next")
            params = None
        return projects

    def list_project_tasks(self, project_id: int) -> list[HarvestTask]:
        tasks: list[HarvestTask] = []
        url = f"{API_BASE}/projects/{project_id}/task_assignments"
        params: dict[str, Any] | None = {"is_active": "true", "per_page": 100}
        while url:
            resp = self.session.get(url, params=params)
            self._check_response(resp)
            data = resp.json()
            for ta in data.get("task_assignments", []):
                t = ta.get("task")
                if t and ta.get("is_active", True):
                    tasks.append(HarvestTask(id=t["id"], name=t["name"]))
            url = data.get("links", {}).get("next")
            params = None
        return tasks

    def list_time_entries(self, from_date: str, to_date: str) -> list[dict]:
        entries: list[dict] = []
        url = f"{API_BASE}/time_entries"
        params: dict[str, Any] | None = {
            "from": from_date,
            "to": to_date,
            "per_page": 100,
        }
        while url:
            resp = self.session.get(url, params=params)
            self._check_response(resp)
            data = resp.json()
            entries.extend(data.get("time_entries", []))
            url = data.get("links", {}).get("next")
            params = None
        return entries

    def create_time_entry(
        self,
        project_id: int,
        task_id: int,
        spent_date: str,
        hours: float,
        notes: str = "",
    ) -> dict:
        resp = self.session.post(
            f"{API_BASE}/time_entries",
            json={
                "project_id": project_id,
                "task_id": task_id,
                "spent_date": spent_date,
                "hours": round(hours, 2),
                "notes": notes,
            },
        )
        self._check_response(resp)
        return resp.json()

