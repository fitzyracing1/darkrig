"""Find public repos whose latest default-branch Actions run concluded failure."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from .catalog import fixture_id, utcnow
from .classify import UNKNOWN, classify_logs
from .github import GitHub
from .inspect_ci import latest_default_failure, list_workflow_paths, repo_overview

BOT_QUERY = (
    "(topic:bot OR topic:chatbot OR topic:discord-bot OR topic:telegram-bot "
    "OR topic:slack-bot OR topic:github-app OR bot in:name OR agent in:name) "
    "is:public archived:false"
)
DEFAULT_QUERY = "is:public archived:false"

BOT_HINTS = (
    "bot",
    "chatbot",
    "github-app",
    "discord-bot",
    "telegram-bot",
    "slack-bot",
    "auto-gpt",
    "autogpt",
    "coding-agent",
    "ai-agent",
)


def looks_like_bot(repo: dict[str, Any]) -> bool:
    topics = [t.lower() for t in (repo.get("topics") or [])]
    if any(h in topics or t.endswith("-bot") or t.endswith("-agent") for t in topics for h in BOT_HINTS):
        return True
    blob = " ".join(
        [
            repo.get("full_name") or repo.get("repo") or "",
            repo.get("description") or "",
            " ".join(topics),
            repo.get("name") or "",
        ]
    ).lower()
    return any(
        hint in blob
        for hint in (
            "bot",
            "chatbot",
            "github-app",
            "github app",
            "discord bot",
            "telegram bot",
            "slack bot",
            "auto-gpt",
            "autogpt",
            "coding agent",
            "ai agent",
        )
    )


def build_query(query: Optional[str], *, stale_days: Optional[int], bots: bool) -> str:
    parts = []
    if query:
        parts.append(query.strip())
    elif bots:
        parts.append(BOT_QUERY)
    else:
        parts.append(DEFAULT_QUERY)
    if stale_days is not None and stale_days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=stale_days)
        parts.append(f"pushed:<{cutoff.strftime('%Y-%m-%d')}")
    text = " ".join(parts)
    if "is:public" not in text:
        text += " is:public"
    return text


def discover(
    gh: GitHub,
    *,
    query: Optional[str] = None,
    stale_days: Optional[int] = None,
    bots: bool = False,
    limit: int = 20,
    with_logs: bool = False,
    sleep: Optional[Callable[[float], None]] = None,
) -> list[dict[str, Any]]:
    q = build_query(query, stale_days=stale_days, bots=bots)
    hits: list[dict[str, Any]] = []
    nap = sleep or gh.sleep
    for item in gh.iter_search_repos(q):
        if item.get("fork"):
            continue
        if stale_days:
            pushed = item.get("pushed_at")
            if pushed:
                dt = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
                if datetime.now(timezone.utc) - dt < timedelta(days=stale_days):
                    continue
        if bots and not looks_like_bot(item):
            continue
        fixture = inspect_repo(gh, item, with_logs=with_logs)
        nap(0.15)
        if fixture is None:
            continue
        hits.append(fixture)
        if len(hits) >= limit:
            break
    return hits


def inspect_repo(gh: GitHub, item: dict[str, Any], *, with_logs: bool = False) -> Optional[dict[str, Any]]:
    owner_repo = item.get("full_name")
    if not owner_repo or "/" not in owner_repo:
        return None
    owner, name = owner_repo.split("/", 1)
    try:
        overview = repo_overview(gh, owner, name, item=item)
        paths = list_workflow_paths(gh, owner, name, overview["default_branch"])
        failure = latest_default_failure(gh, owner, name, overview["default_branch"], paths)
    except Exception:
        return None
    if failure is None:
        return None
    logs_text = None
    logs_available = False
    if with_logs:
        logs_text, logs_available = _try_logs(gh, owner, name, failure["id"])
    failure_class = classify_logs(logs_text) if logs_available else UNKNOWN
    return build_fixture(overview, paths, failure, failure_class, logs_available)


def build_fixture(
    overview: dict[str, Any],
    workflows: list[str],
    last_run: Optional[dict[str, Any]],
    failure_class: Optional[str],
    logs_available: bool,
    branch: Optional[str] = None,
) -> dict[str, Any]:
    from .branches import ci_state

    repo = overview["repo"]
    default_branch = overview["default_branch"]
    inspected = branch or default_branch
    run = last_run or None
    return {
        "id": fixture_id(repo, inspected, default_branch=default_branch),
        "repo": repo,
        "html_url": overview["html_url"],
        "description": overview.get("description") or "",
        "default_branch": default_branch,
        "branch": inspected,
        "head_sha": overview.get("head_sha") or (run or {}).get("head_sha"),
        "pushed_at": overview.get("pushed_at"),
        "archived": bool(overview.get("archived")),
        "stargazers_count": overview.get("stargazers_count") or 0,
        "language": overview.get("language"),
        "topics": overview.get("topics") or [],
        "is_bot": looks_like_bot(overview),
        "workflows": workflows,
        "last_run": run,
        "ci_state": ci_state(run),
        "failure_class": failure_class,
        "logs_available": logs_available,
        "ingested_at": utcnow(),
    }


def _try_logs(gh: GitHub, owner: str, repo: str, run_id: int) -> tuple[Optional[str], bool]:
    from .inspect_ci import download_run_logs

    try:
        text = download_run_logs(gh, owner, repo, run_id)
    except Exception:
        return None, False
    if not text:
        return None, False
    return text, True
