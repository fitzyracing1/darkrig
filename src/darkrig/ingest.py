"""Snapshot one repo (or one of its branches) into the local catalog."""

from __future__ import annotations

from typing import Any, Optional

from .branches import snapshot_branch
from .errors import DarkrigError
from .github import GitHub, parse_repo
from .inspect_ci import repo_overview


def ingest(
    gh: GitHub,
    spec: str,
    *,
    branch: Optional[str] = None,
    with_logs: bool = True,
    require_failure: bool = False,
) -> dict[str, Any]:
    owner, name = parse_repo(spec)
    overview = repo_overview(gh, owner, name, branch=branch)
    target = branch or overview["default_branch"]
    if branch and not overview.get("head_sha"):
        raise DarkrigError(f"{overview['repo']} has no branch {branch}")
    fixture = snapshot_branch(
        gh,
        owner,
        name,
        target,
        overview=overview,
        with_logs=with_logs,
    )
    if require_failure and fixture.get("ci_state") != "dark":
        state = fixture.get("ci_state")
        if state == "no_runs":
            raise DarkrigError(
                f"{overview['repo']} branch {target} has no completed Actions run "
                f"for a workflow that still exists on that branch"
            )
        conclusion = (fixture.get("last_run") or {}).get("conclusion")
        raise DarkrigError(
            f"{overview['repo']} branch {target} latest run concluded {conclusion!r}, not failure"
        )
    return fixture
