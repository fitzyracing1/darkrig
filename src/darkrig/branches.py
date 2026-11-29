"""Official/distro branch lines, and discover --branches."""

from __future__ import annotations

from typing import Any, Callable, Optional

from .classify import UNKNOWN, classify_logs
from .discover import build_fixture
from .github import GitHub, parse_repo
from .inspect_ci import latest_completed_run, list_branches, list_workflow_paths, repo_overview

# ROS 1 + ROS 2 distro names, including the forthcoming "lyrical" line.
ROS_DISTROS = frozenset(
    {
        "boxturtle",
        "c-turtle",
        "diamondback",
        "electric",
        "fuerte",
        "groovy",
        "hydro",
        "indigo",
        "jade",
        "kinetic",
        "lunar",
        "melodic",
        "noetic",
        "ardent",
        "bouncy",
        "crystal",
        "dashing",
        "eloquent",
        "foxy",
        "galactic",
        "humble",
        "iron",
        "jazzy",
        "kilted",
        "lyrical",
        "rolling",
    }
)

OFFICIAL_NAMES = frozenset({"main", "master", "stable", "beta"}) | ROS_DISTROS
OFFICIAL_PREFIXES = ("release/", "stable/", "beta/")
SKIP_PREFIXES = ("abi-test/",)
MERGIFY_PREFIX = "mergify/"
DEFAULT_MAX_BRANCHES = 40


def is_official_line(name: str) -> bool:
    """True for default, stable/beta, ROS distro, and release/* lines."""
    lower = (name or "").strip().lower()
    if not lower:
        return False
    if lower in OFFICIAL_NAMES:
        return True
    return any(lower.startswith(prefix) and lower != prefix for prefix in OFFICIAL_PREFIXES)


def should_skip_branch(name: str, *, include_mergify: bool = False) -> bool:
    """Default filters: abi-test/*, names ending -break, and mergify/* backports."""
    lower = (name or "").strip().lower()
    if not lower:
        return True
    if lower == "abi-test" or lower.startswith("abi-test/"):
        return True
    if lower.endswith("-break"):
        return True
    if lower.startswith(MERGIFY_PREFIX) and not include_mergify:
        return True
    return False


def is_candidate_branch(
    name: str,
    *,
    official_only: bool = True,
    include_mergify: bool = False,
) -> bool:
    if should_skip_branch(name, include_mergify=include_mergify):
        return False
    lower = (name or "").strip().lower()
    if include_mergify and lower.startswith(MERGIFY_PREFIX):
        return True
    if official_only:
        return is_official_line(name)
    return True


def ci_state(last_run: Optional[dict[str, Any]]) -> str:
    """Map a completed run (or its absence) to a catalog light state."""
    if not last_run:
        return "no_runs"
    conclusion = last_run.get("conclusion")
    if conclusion == "failure":
        return "dark"
    return conclusion or "unknown"


def snapshot_branch(
    gh: GitHub,
    owner: str,
    name: str,
    branch: Optional[str] = None,
    *,
    overview: Optional[dict[str, Any]] = None,
    with_logs: bool = False,
) -> dict[str, Any]:
    """Snapshot one branch. Missing completed runs become ci_state=no_runs."""
    overview = overview or repo_overview(gh, owner, name, branch=branch)
    target = branch or overview["default_branch"]
    paths = list_workflow_paths(gh, owner, name, target)
    run = latest_completed_run(gh, owner, name, target, paths)
    logs_available = False
    logs_text = None
    if with_logs and run and run.get("id") is not None:
        from .inspect_ci import download_run_logs

        try:
            logs_text = download_run_logs(gh, owner, name, int(run["id"]))
        except Exception:
            logs_text = None
        logs_available = bool(logs_text)
    failure_class = classify_logs(logs_text) if logs_available else UNKNOWN
    if run is None:
        failure_class = None
    return build_fixture(
        overview,
        paths,
        run,
        failure_class,
        logs_available,
        branch=target,
    )


def discover_branches(
    gh: GitHub,
    spec: str,
    *,
    max_branches: int = DEFAULT_MAX_BRANCHES,
    include_mergify: bool = False,
    release_lines: bool = True,
    with_logs: bool = False,
    limit: Optional[int] = None,
    sleep: Optional[Callable[[float], None]] = None,
) -> list[dict[str, Any]]:
    """Walk official/distro lines of one repo. Skip feature-branch piles."""
    owner, name = parse_repo(spec)
    overview = repo_overview(gh, owner, name)
    default = overview["default_branch"]
    candidates: list[dict[str, Any]] = []
    for item in list_branches(gh, owner, name):
        bname = item.get("name") or ""
        if not is_candidate_branch(
            bname,
            official_only=release_lines,
            include_mergify=include_mergify,
        ):
            continue
        candidates.append(item)
    candidates.sort(key=lambda item: (item.get("name") != default, item.get("name") or ""))
    if max_branches is not None and max_branches > 0:
        candidates = candidates[:max_branches]

    nap = sleep or gh.sleep
    hits: list[dict[str, Any]] = []
    for item in candidates:
        bname = item["name"]
        try:
            fixture = snapshot_branch(
                gh,
                owner,
                name,
                bname,
                with_logs=with_logs,
            )
        except Exception:
            nap(0.15)
            continue
        nap(0.15)
        if fixture.get("ci_state") not in {"dark", "no_runs"}:
            continue
        hits.append(fixture)
        if limit is not None and len(hits) >= limit:
            break
    return hits
