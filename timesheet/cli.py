from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import groupby

import click

from . import config as cfgmod
from . import fill as fillmod
from .harvest_client import HarvestClient
from .jira_client import JiraClient


def _load(ctx) -> dict:
    return cfgmod.load_config(ctx.obj["config_path"])


@click.group()
@click.option("--config", "config_file", default=None,
              help="Path to config.yaml (default: ~/.config/timesheet/config.yaml)")
@click.pass_context
def cli(ctx, config_file):
    """A tiny CLI for turning your week's Jira/meeting work into Harvest entries."""
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = cfgmod.config_path(config_file)


# ------------------------------------------------------------------ config

@cli.group()
def config():
    """Manage timesheet config."""


@config.command("init")
@click.pass_context
def config_init(ctx):
    """Create a default config file to edit."""
    path = ctx.obj["config_path"]
    if path.exists():
        click.confirm(f"{path} already exists. Overwrite with defaults?", abort=True)
    cfgmod.save_config(cfgmod.DEFAULT_CONFIG, path)
    click.echo(f"Wrote default config to {path}")
    click.echo(
        "Edit it, then set these environment variables before running fill:\n"
        "  export JIRA_API_TOKEN=...\n"
        "  export HARVEST_ACCESS_TOKEN=..."
    )


@config.command("show")
@click.pass_context
def config_show(ctx):
    """Print the resolved config."""
    import yaml
    click.echo(yaml.safe_dump(_load(ctx), sort_keys=False))


@config.command("path")
@click.pass_context
def config_show_path(ctx):
    click.echo(str(ctx.obj["config_path"]))


# --------------------------------------------------------------- recurring

@cli.group()
def recurring():
    """Manage recurring meetings (cron-like, fixed duration)."""


@recurring.command("list")
@click.pass_context
def recurring_list(ctx):
    cfg = _load(ctx)
    items = cfg["recurring"]
    if not items:
        click.echo("No recurring meetings configured.")
        return
    for i, m in enumerate(items):
        click.echo(
            f"[{i}] {m['name']}: {','.join(m['days'])} "
            f"{m['duration_hours']}h -> project {m['harvest_project_id']} "
            f"/ task {m['harvest_task_id']}"
        )


@recurring.command("add")
@click.option("--name", required=True)
@click.option("--days", required=True,
              help="Comma-separated: mon,tue,wed,thu,fri")
@click.option("--duration-hours", required=True, type=float)
@click.option("--harvest-project-id", required=True, type=int)
@click.option("--harvest-task-id", required=True, type=int)
@click.pass_context
def recurring_add(ctx, name, days, duration_hours, harvest_project_id,
                   harvest_task_id):
    cfg = _load(ctx)
    cfg["recurring"].append({
        "name": name,
        "days": [d.strip().lower() for d in days.split(",")],
        "duration_hours": duration_hours,
        "harvest_project_id": harvest_project_id,
        "harvest_task_id": harvest_task_id,
    })
    cfgmod.save_config(cfg, ctx.obj["config_path"])
    click.echo(f"Added recurring meeting '{name}'.")


@recurring.command("remove")
@click.argument("index", type=int)
@click.pass_context
def recurring_remove(ctx, index):
    cfg = _load(ctx)
    try:
        removed = cfg["recurring"].pop(index)
    except IndexError:
        raise click.ClickException(f"No recurring meeting at index {index}.")
    cfgmod.save_config(cfg, ctx.obj["config_path"])
    click.echo(f"Removed '{removed['name']}'.")


# ------------------------------------------------------------- fill-list

@cli.group("fill-projects")
def fill_projects_grp():
    """Manage the %-based fill-list used for leftover capacity."""


@fill_projects_grp.command("list")
@click.pass_context
def fp_list(ctx):
    cfg = _load(ctx)
    items = cfg["fill_projects"]
    if not items:
        click.echo("No fill projects configured.")
        return
    total = 0
    for i, fp in enumerate(items):
        click.echo(
            f"[{i}] {fp.get('label', '')} project {fp['harvest_project_id']} "
            f"/ task {fp['harvest_task_id']}: {fp['percent']}%"
        )
        total += fp["percent"]
    click.echo(f"Total: {total}%")


@fill_projects_grp.command("add")
@click.option("--label", default="")
@click.option("--harvest-project-id", required=True, type=int)
@click.option("--harvest-task-id", required=True, type=int)
@click.option("--percent", required=True, type=float)
@click.pass_context
def fp_add(ctx, label, harvest_project_id, harvest_task_id, percent):
    cfg = _load(ctx)
    cfg["fill_projects"].append({
        "label": label,
        "harvest_project_id": harvest_project_id,
        "harvest_task_id": harvest_task_id,
        "percent": percent,
    })
    cfgmod.save_config(cfg, ctx.obj["config_path"])
    click.echo("Added fill project.")


@fill_projects_grp.command("remove")
@click.argument("index", type=int)
@click.pass_context
def fp_remove(ctx, index):
    cfg = _load(ctx)
    try:
        removed = cfg["fill_projects"].pop(index)
    except IndexError:
        raise click.ClickException(f"No fill project at index {index}.")
    cfgmod.save_config(cfg, ctx.obj["config_path"])
    click.echo(f"Removed '{removed.get('label') or removed['harvest_project_id']}'.")


# ------------------------------------------------------------------ epics

@cli.group()
def epics():
    """Inspect / edit saved epic -> Harvest project+task mappings."""


@epics.command("list")
@click.pass_context
def epics_list(ctx):
    cfg = _load(ctx)
    mapping = cfg.get("epic_mapping", {})
    if not mapping:
        click.echo("No epic mappings saved yet.")
        return
    for key, m in mapping.items():
        click.echo(f"{key} -> project {m['harvest_project_id']} / task {m['harvest_task_id']}")


@epics.command("set")
@click.argument("epic_key")
@click.option("--harvest-project-id", required=True, type=int, help="Harvest Project ID")
@click.option("--harvest-task-id", required=True, type=int, help="Harvest Task ID")
@click.pass_context
def epics_set(ctx, epic_key, harvest_project_id, harvest_task_id):
    """Set or update the Harvest project and task mapping for an epic/parent."""
    cfg = _load(ctx)
    if "epic_mapping" not in cfg:
        cfg["epic_mapping"] = {}
    cfg["epic_mapping"][epic_key] = {
        "harvest_project_id": harvest_project_id,
        "harvest_task_id": harvest_task_id,
    }
    cfgmod.save_config(cfg, ctx.obj["config_path"])
    click.echo(f"Saved mapping: {epic_key} -> project {harvest_project_id} / task {harvest_task_id}.")


@epics.command("unset")
@click.argument("epic_key")
@click.pass_context
def epics_unset(ctx, epic_key):
    """Remove a saved epic/parent mapping."""
    cfg = _load(ctx)
    if epic_key in cfg.get("epic_mapping", {}):
        del cfg["epic_mapping"][epic_key]
        cfgmod.save_config(cfg, ctx.obj["config_path"])
        click.echo(f"Removed mapping for {epic_key}.")
    else:
        click.echo(f"No mapping for {epic_key}.")


# -------------------------------------------------------------------- fill

def _prompt_for_epic_mapping(cfg, harvest: HarvestClient, epic_key: str, epic_name: str) -> dict:
    click.echo(f"\nNo Harvest mapping yet for Jira parent/epic '{epic_key}' ({epic_name}).")
    projects = harvest.list_active_projects()
    if not projects:
        raise click.ClickException("No active projects found in Harvest.")

    for i, p in enumerate(projects):
        code = f" [{p.code}]" if p.code else ""
        click.echo(f"  [{i}] {p.name}{code} (ID: {p.id})")

    idx = click.prompt(
        "Pick the Harvest project number",
        type=click.IntRange(0, len(projects) - 1),
    )
    project = projects[idx]

    tasks = harvest.list_project_tasks(project.id)
    if not tasks:
        raise click.ClickException(f"Project '{project.name}' has no active tasks assigned.")

    for i, t in enumerate(tasks):
        click.echo(f"  [{i}] {t.name} (ID: {t.id})")

    tidx = click.prompt(
        "Pick the Harvest task number",
        type=click.IntRange(0, len(tasks) - 1),
    )
    task = tasks[tidx]

    if "epic_mapping" not in cfg:
        cfg["epic_mapping"] = {}
    cfg["epic_mapping"][epic_key] = {
        "harvest_project_id": project.id,
        "harvest_task_id": task.id,
    }
    return cfg["epic_mapping"][epic_key]


@cli.command()
@click.option("--week-start", default=None,
              help="Monday of the target week, YYYY-MM-DD (defaults to current week's Monday).")
@click.option("--yes", is_flag=True, help="Skip the confirmation prompt.")
@click.option("--dry-run", is_flag=True, help="Never write to Harvest, just preview.")
@click.option("--verbose", "-v", is_flag=True, help="Print Jira HTTP status and response details.")
@click.pass_context
def fill(ctx, week_start, yes, dry_run, verbose):
    """Compute the week's plan (meetings + Jira epics + %-fill) and push it
    to Harvest."""
    cfg = _load(ctx)
    path = ctx.obj["config_path"]

    if not week_start:
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        week_start = monday.isoformat()
        click.echo(f"No --week-start provided; using current week: {week_start}")

    try:
        week_start_date = datetime.strptime(week_start, "%Y-%m-%d").date()
    except ValueError:
        raise click.ClickException(f"Invalid date format '{week_start}'. Expected YYYY-MM-DD.")

    if week_start_date.weekday() != 0:
        click.echo(
            f"Note: {week_start_date} is a {week_start_date.strftime('%A')}, "
            f"not a Monday -- using it as given anyway."
        )

    days = fillmod.week_dates(week_start_date, cfg.get("work_days", ["mon", "tue", "wed", "thu", "fri"]))
    if not days:
        raise click.ClickException("No valid work days configured.")
    week_end_date = days[-1]

    # --- meetings ---
    meeting_entries = fillmod.build_meeting_entries(cfg.get("recurring", []), days)

    # --- jira ---
    jira_base_url = cfgmod.get_config_or_secret(cfg, ["jira", "base_url"], "jira_base_url")
    jira_email = cfgmod.get_config_or_secret(cfg, ["jira", "email"], "jira_email")
    jira_token = cfgmod.get_secret("jira_api_token")

    def _log_jira_response(resp) -> None:
        click.echo(f"Jira HTTP {resp.status_code} ({resp.url})")
        click.echo(f"Jira response: {resp.text[:500]}")

    jira = JiraClient(
        base_url=jira_base_url,
        email=jira_email,
        api_token=jira_token,
        story_points_field=cfg.get("jira", {}).get("story_points_field", "customfield_10016"),
        epic_link_field=cfg.get("jira", {}).get("epic_link_field", "customfield_10014"),
        on_response=_log_jira_response if verbose else None,
    )
    jql_template = (
        cfg.get("jira", {}).get("jql")
        or cfgmod.DEFAULT_CONFIG["jira"]["jql"]
    )
    jql = jql_template.format(
        start=week_start_date.isoformat(), end=week_end_date.isoformat()
    )
    click.echo(f"Querying Jira: {jql}")
    issues = jira.search_issues(jql)
    click.echo(f"Found {len(issues)} issue(s).")
    epic_groups = fillmod.group_by_epic(issues)

    # --- harvest (needed for prompting new epic mappings too) ---
    harvest_account_id = cfgmod.get_config_or_secret(cfg, ["harvest", "account_id"], "harvest_account_id")
    harvest_token = cfgmod.get_secret("harvest_access_token")
    harvest = HarvestClient(harvest_account_id, harvest_token)

    for key, eg in epic_groups.items():
        if eg.total_points <= 0:
            continue
        if key not in cfg.get("epic_mapping", {}):
            _prompt_for_epic_mapping(cfg, harvest, key, eg.epic_name)
            cfgmod.save_config(cfg, path)  # persist immediately

    entries, warnings = fillmod.build_plan(
        days=days,
        hours_per_day=float(cfg.get("hours_per_day", 7.5)),
        meeting_entries=meeting_entries,
        epic_groups=epic_groups,
        epic_mapping=cfg.get("epic_mapping", {}),
        points_to_hours_ratio=float(cfg.get("points_to_hours_ratio", 1.0)),
        fill_projects=cfg.get("fill_projects", []),
    )

    _print_preview(entries, warnings)

    if not entries:
        click.echo("Nothing to submit.")
        return

    if dry_run:
        click.echo("\n(dry run -- nothing written to Harvest)")
        return

    if not yes:
        click.confirm(
            f"\nSubmit {len(entries)} time entries to Harvest?", abort=True
        )

    for e in entries:
        harvest.create_time_entry(
            project_id=e.harvest_project_id,
            task_id=e.harvest_task_id,
            spent_date=e.day.isoformat(),
            hours=e.hours,
            notes=e.label,
        )
    click.echo(f"Successfully submitted {len(entries)} entries to Harvest.")


def _print_preview(entries: list[fillmod.PlanEntry], warnings: list[str]):
    if not entries:
        click.echo("\nNo entries to show.")
    else:
        click.echo("\nPlan preview:")
        entries_sorted = sorted(entries, key=lambda e: (e.day, e.source))
        total_week_hours = 0.0
        for day, group in groupby(entries_sorted, key=lambda e: e.day):
            click.echo(f"\n{day.isoformat()} ({day.strftime('%A')})")
            day_total = 0.0
            for e in group:
                click.echo(f"  [{e.source:7s}] {e.hours:5.2f}h  {e.label}")
                day_total += e.hours
            click.echo(f"  {'':7s}  {day_total:5.2f}h  (day total)")
            total_week_hours += day_total
        click.echo(f"\nTotal Week Hours: {total_week_hours:5.2f}h")
    if warnings:
        click.echo("\nWarnings:")
        for w in warnings:
            click.echo(f"  - {w}")


def main():
    cli(obj={})


if __name__ == "__main__":
    main()

