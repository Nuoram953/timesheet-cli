from __future__ import annotations

from datetime import date
import pytest

from timesheet import fill as fillmod
from timesheet.jira_client import Issue


def test_normalize_day():
    assert fillmod.normalize_day("mon") == "mon"
    assert fillmod.normalize_day("Monday") == "mon"
    assert fillmod.normalize_day("tue") == "tue"
    assert fillmod.normalize_day("Tuesday") == "tue"
    assert fillmod.normalize_day("wednesday") == "wed"
    assert fillmod.normalize_day("Thu") == "thu"
    assert fillmod.normalize_day("Friday") == "fri"

    with pytest.raises(ValueError):
        fillmod.normalize_day("Funday")


def test_week_dates():
    start = date(2026, 7, 6)  # Monday
    days = fillmod.week_dates(start, ["mon", "wed", "fri"])
    assert days == [date(2026, 7, 6), date(2026, 7, 8), date(2026, 7, 10)]


def test_group_by_epic():
    issues = [
        Issue(
            key="DEV-101",
            summary="Subtask 1",
            story_points=2.0,
            epic_key="DEV-50",
            epic_name="Epic 50",
        ),
        Issue(
            key="DEV-102",
            summary="Subtask 2",
            story_points=3.0,
            epic_key="DEV-50",
            epic_name="Epic 50",
        ),
        Issue(
            key="DEV-201",
            summary="Standalone",
            story_points=1.5,
            epic_key="DEV-201",
            epic_name="Standalone",
        ),
    ]

    groups = fillmod.group_by_epic(issues)
    assert len(groups) == 2
    assert groups["DEV-50"].total_points == 5.0
    assert groups["DEV-50"].issue_keys == ["DEV-101", "DEV-102"]
    assert groups["DEV-201"].total_points == 1.5
    assert groups["DEV-201"].issue_keys == ["DEV-201"]


def test_build_meeting_entries():
    days = [date(2026, 7, 6), date(2026, 7, 7)]  # Mon, Tue
    recurring = [
        {
            "name": "Daily Standup",
            "days": ["monday", "tuesday"],
            "duration_hours": 0.5,
            "harvest_project_id": 10,
            "harvest_task_id": 20,
        },
        {
            "name": "Sprint Planning",
            "days": ["mon"],
            "duration_hours": 1.0,
            "harvest_project_id": 10,
            "harvest_task_id": 21,
        },
    ]

    entries = fillmod.build_meeting_entries(recurring, days)
    assert len(entries) == 3
    # Monday: Standup (0.5) + Planning (1.0)
    mon_entries = [e for e in entries if e.day == date(2026, 7, 6)]
    assert len(mon_entries) == 2
    assert sum(e.hours for e in mon_entries) == 1.5

    # Tuesday: Standup (0.5)
    tue_entries = [e for e in entries if e.day == date(2026, 7, 7)]
    assert len(tue_entries) == 1
    assert tue_entries[0].hours == 0.5


def test_build_plan_layered_allocation():
    days = [date(2026, 7, 6), date(2026, 7, 7)]  # Mon, Tue (2 days, 7.5h each = 15h total)
    hours_per_day = 7.5

    # Layer 1: 0.5h meeting each day -> 7.0h remaining capacity each day (14.0h total)
    recurring = [
        {
            "name": "Standup",
            "days": ["mon", "tue"],
            "duration_hours": 0.5,
            "harvest_project_id": 10,
            "harvest_task_id": 20,
        }
    ]
    meeting_entries = fillmod.build_meeting_entries(recurring, days)

    # Layer 2: Epic work: 5 points * 2.0 ratio = 10.0h
    # Should fill Monday (7.0h) + Tuesday (3.0h), leaving 4.0h capacity on Tuesday
    epic_groups = {
        "DEV-50": fillmod.EpicGroup(
            epic_key="DEV-50",
            epic_name="Auth Epic",
            total_points=5.0,
            issue_keys=["DEV-1"],
        )
    }
    epic_mapping = {
        "DEV-50": {
            "harvest_project_id": 100,
            "harvest_task_id": 200,
        }
    }

    # Layer 3: Fill projects: 60% Project A, 40% Project B
    # Tuesday remaining 4.0h -> 2.4h Project A, 1.6h Project B
    fill_projects = [
        {"label": "Tooling", "harvest_project_id": 300, "harvest_task_id": 400, "percent": 60.0},
        {"label": "Support", "harvest_project_id": 500, "harvest_task_id": 600, "percent": 40.0},
    ]

    entries, warnings = fillmod.build_plan(
        days=days,
        hours_per_day=hours_per_day,
        meeting_entries=meeting_entries,
        epic_groups=epic_groups,
        epic_mapping=epic_mapping,
        points_to_hours_ratio=2.0,
        fill_projects=fill_projects,
    )

    assert len(warnings) == 0

    mon_entries = [e for e in entries if e.day == date(2026, 7, 6)]
    assert sum(e.hours for e in mon_entries) == 7.5
    assert [(e.source, e.hours) for e in mon_entries] == [("meeting", 0.5), ("epic", 7.0)]

    tue_entries = [e for e in entries if e.day == date(2026, 7, 7)]
    assert sum(e.hours for e in tue_entries) == 7.5
    assert [(e.source, e.hours) for e in tue_entries] == [
        ("meeting", 0.5),
        ("epic", 3.0),
        ("fill", 2.4),
        ("fill", 1.6),
    ]


def test_build_plan_warnings():
    days = [date(2026, 7, 6)]
    hours_per_day = 7.5

    # Meeting exceeds capacity
    recurring = [
        {
            "name": "Full Day Workshop",
            "days": ["mon"],
            "duration_hours": 8.0,
            "harvest_project_id": 10,
            "harvest_task_id": 20,
        }
    ]
    meeting_entries = fillmod.build_meeting_entries(recurring, days)

    # Unmapped epic and zero point epic
    epic_groups = {
        "DEV-1": fillmod.EpicGroup("DEV-1", "Unmapped Epic", 2.0, ["DEV-1"]),
        "DEV-2": fillmod.EpicGroup("DEV-2", "Zero Points Epic", 0.0, ["DEV-2"]),
    }
    epic_mapping = {}

    fill_projects = [{"harvest_project_id": 1, "harvest_task_id": 2, "percent": 50.0}]

    entries, warnings = fillmod.build_plan(
        days=days,
        hours_per_day=hours_per_day,
        meeting_entries=meeting_entries,
        epic_groups=epic_groups,
        epic_mapping=epic_mapping,
        points_to_hours_ratio=1.0,
        fill_projects=fill_projects,
    )

    assert any("exceed daily capacity" in w for w in warnings)
    assert any("has 0 story points" in w for w in warnings)
    assert any("has no Harvest mapping" in w for w in warnings)
    assert any("Fill-list percentages add up to 50.0%" in w for w in warnings)
