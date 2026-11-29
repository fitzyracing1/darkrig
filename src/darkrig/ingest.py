"""Snapshot one repo into the local catalog."""

from __future__ import annotations

from typing import Any, Optional

from .classify import UNKNOWN, classify_logs
from .discover import build_fixture, looks_like_bot
from .errors import DarkrigError
from .github import GitHub, parse_repo
from .inspect_ci import (
    download_run_logs,
    latest_completed_run,
    list_workflow_paths,
    repo_overview,
)


def ingest(gh: GitHub, spec: str, *, with_logs: bool = True, require_failure: bool = False) -> dict[str, Any]:
    owner, name = parse_repo(spec)
    overview = repo_overview(gh, owner, name)
    overview["is_bot"] = looks_like_bot(overview)
    paths = list_workflow_paths(gh, owner, name, overview["default_branch"])
    run = latest_completed_run(gh, owner, name, overview["default_branch"], paths)
    if run is None:
        raise DarkrigError(
            f"{overview['repo']} has no completed default-branch Actions run "
            f"for a workflow that still exists on {overview['default_branch']}"
        )
    if require_failure and run.get("conclusion") != "failure":
        raise DarkrigError(
            f"{overview['repo']} latest default-branch run concluded {run.get('conclusion')!r}, not failure"
        )
    logs_text: Optional[str] = None
    logs_available = False
    if with_logs and run.get("id") is not None:
        logs_text = download_run_logs(gh, owner, name, int(run["id"]))
        logs_available = bool(logs_text)
    failure_class = classify_logs(logs_text) if logs_available else UNKNOWN
    return build_fixture(overview, paths, run, failure_class, logs_available)
