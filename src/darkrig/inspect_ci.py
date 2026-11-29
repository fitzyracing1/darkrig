"""Read a repo's workflows and its latest default-branch Actions run."""

from __future__ import annotations

import io
import zipfile
from typing import Any, Optional

from .errors import GitHubError
from .github import GitHub


def repo_overview(gh: GitHub, owner: str, repo: str, item: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    data = item or gh.get(f"/repos/{owner}/{repo}")
    default_branch = data.get("default_branch") or "main"
    head_sha = None
    try:
        branch = gh.get(f"/repos/{owner}/{repo}/branches/{default_branch}")
        commit = branch.get("commit") or {}
        head_sha = (commit.get("sha") if isinstance(commit, dict) else None) or None
    except GitHubError:
        head_sha = None
    return {
        "repo": data.get("full_name") or f"{owner}/{repo}",
        "name": data.get("name") or repo,
        "html_url": data.get("html_url") or f"https://github.com/{owner}/{repo}",
        "description": data.get("description") or "",
        "default_branch": default_branch,
        "head_sha": head_sha,
        "pushed_at": data.get("pushed_at"),
        "archived": bool(data.get("archived")),
        "stargazers_count": data.get("stargazers_count") or 0,
        "language": data.get("language"),
        "topics": data.get("topics") or [],
        "fork": bool(data.get("fork")),
    }


def list_workflow_paths(gh: GitHub, owner: str, repo: str, ref: str) -> list[str]:
    try:
        data = gh.get(f"/repos/{owner}/{repo}/contents/.github/workflows", params={"ref": ref})
    except GitHubError as exc:
        if exc.status == 404:
            return []
        raise
    if isinstance(data, dict):
        data = [data]
    paths: list[str] = []
    for item in data or []:
        name = item.get("name") or ""
        if item.get("type") == "file" and name.endswith((".yml", ".yaml")):
            paths.append(item.get("path") or f".github/workflows/{name}")
    return sorted(paths)


def latest_completed_run(
    gh: GitHub,
    owner: str,
    repo: str,
    branch: str,
    existing_paths: Optional[list[str]] = None,
) -> Optional[dict[str, Any]]:
    """Latest completed Actions run on branch whose workflow file still exists."""
    try:
        data = gh.get(
            f"/repos/{owner}/{repo}/actions/runs",
            params={"branch": branch, "per_page": "30"},
        )
    except GitHubError as exc:
        if exc.status in {403, 404}:
            return None
        raise
    allowed = set(existing_paths) if existing_paths else None
    for run in data.get("workflow_runs") or []:
        path = run.get("path") or ""
        if allowed is not None and path and path not in allowed:
            continue
        if run.get("status") != "completed":
            continue
        return summarize_run(run)
    return None


def latest_default_failure(
    gh: GitHub,
    owner: str,
    repo: str,
    branch: str,
    existing_paths: list[str],
) -> Optional[dict[str, Any]]:
    run = latest_completed_run(gh, owner, repo, branch, existing_paths)
    if run is None or run.get("conclusion") != "failure":
        return None
    return run


def summarize_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": run.get("id"),
        "name": run.get("name"),
        "path": run.get("path"),
        "conclusion": run.get("conclusion"),
        "status": run.get("status"),
        "event": run.get("event"),
        "head_sha": run.get("head_sha"),
        "head_branch": run.get("head_branch"),
        "html_url": run.get("html_url"),
        "created_at": run.get("created_at"),
        "updated_at": run.get("updated_at"),
        "display_title": run.get("display_title"),
        "workflow_id": run.get("workflow_id"),
    }


def download_run_logs(gh: GitHub, owner: str, repo: str, run_id: int, *, limit: int = 200_000) -> Optional[str]:
    """Fetch a run's logs (zip or job text). Returns None if they have expired."""
    try:
        resp = gh.request(
            "GET",
            f"/repos/{owner}/{repo}/actions/runs/{run_id}/logs",
            allow=(200, 302),
            accept="application/vnd.github+json",
        )
    except GitHubError as exc:
        if exc.status in {404, 410, 403}:
            return None
        raise
    data = resp.data or b""
    if data[:2] == b"PK":
        text = _unzip_logs(data)
    else:
        text = data.decode("utf-8", errors="replace")
    if len(text) > limit:
        text = text[-limit:]
    return text


def _unzip_logs(blob: bytes) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            raw = zf.read(info)
            parts.append(f"===== {info.filename} =====\n")
            parts.append(raw.decode("utf-8", errors="replace"))
    return "".join(parts)
