"""Plan (and optionally execute) a disposable try/fix-* branch on a fork the user owns.

Creating forks or branches happens only with --execute.
darkrig will never open an upstream pull request.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .errors import DarkrigError, UPSTREAM_PR_FORBIDDEN
from .github import GitHub, parse_repo
from .inspect_ci import list_workflow_paths, repo_overview

DEPLOY_HINTS = (
    "deploy",
    "publish",
    "release",
    "pypi",
    "npm-publish",
    "docker-publish",
    "gh-pages",
    "pages",
    "chrome-web-store",
    "heroku",
    "twine",
)

DISABLED_WORKFLOW = """# Disabled by darkrig: this workflow looked like a deploy or publish pipeline.
# Changed only on the fork branch. darkrig never opens an upstream pull request.
name: disabled-by-darkrig
on: workflow_dispatch
jobs:
  disabled:
    if: false
    runs-on: ubuntu-latest
    steps:
      - run: echo "disabled by darkrig"
"""


def branch_name(topic: Optional[str]) -> str:
    raw = (topic or "ci").strip().lower()
    if raw.startswith("try/fix-"):
        raw = raw[len("try/fix-"):]
    slug = re.sub(r"[^a-z0-9._-]+", "-", raw).strip("-") or "ci"
    return f"try/fix-{slug}"


def looks_like_deploy(path: str, content: str = "") -> bool:
    blob = f"{path}\n{content}".lower()
    return any(hint in blob for hint in DEPLOY_HINTS)


def plan_try(
    gh: GitHub,
    spec: str,
    *,
    fork_owner: Optional[str] = None,
    topic: Optional[str] = None,
    branch: Optional[str] = None,
    base_branch: Optional[str] = None,
) -> dict[str, Any]:
    owner, name = parse_repo(spec)
    overview = repo_overview(gh, owner, name, branch=base_branch)
    if not fork_owner:
        fork_owner = gh.get_authenticated_user()["login"]
    branch = branch or branch_name(topic)
    source = base_branch or overview["default_branch"]
    if base_branch and not overview.get("head_sha"):
        raise DarkrigError(f"{overview['repo']} has no branch {base_branch}")
    paths = list_workflow_paths(gh, owner, name, source)
    deploy_paths: list[str] = []
    for path in paths:
        try:
            text, _sha = gh.get_file_text(owner, name, path, source)
        except Exception:
            text = ""
        if looks_like_deploy(path, text):
            deploy_paths.append(path)
    return {
        "upstream": overview["repo"],
        "upstream_url": overview["html_url"],
        "default_branch": overview["default_branch"],
        "base_branch": source,
        "base_sha": overview.get("head_sha"),
        "fork_owner": fork_owner,
        "fork": f"{fork_owner}/{name}",
        "fork_url": f"https://github.com/{fork_owner}/{name}",
        "branch": branch,
        "deploy_workflows": deploy_paths,
        "execute": False,
        "will_open_upstream_pr": False,
        "note": UPSTREAM_PR_FORBIDDEN,
    }


def format_plan(plan: dict[str, Any], *, execute: bool = False) -> str:
    lines = []
    if execute:
        lines.append("execute plan: will create the fork (if needed) and branch on the fork you own")
    else:
        lines.append("dry run: no forks or branches will be created (pass --execute to perform the plan)")
    lines.append(
        f"upstream: {plan['upstream']} @ {plan.get('base_sha') or 'unknown sha'} "
        f"(base branch: {plan.get('base_branch') or plan.get('default_branch')})"
    )
    lines.append(f"fork:     {plan['fork']}")
    lines.append(f"branch:   {plan['branch']}")
    lines.append("steps:")
    lines.append(f"  1. fork {plan['upstream']} to {plan['fork_owner']} if that fork does not already exist")
    base_label = plan.get("base_branch") or plan.get("default_branch") or "the default branch tip"
    sha_label = plan.get("base_sha") or f"the tip of {base_label}"
    lines.append(f"  2. create branch {plan['branch']} on the fork from {base_label} @ {sha_label}")
    if plan.get("deploy_workflows"):
        names = ", ".join(plan["deploy_workflows"])
        lines.append(f"  3. disable deploy/publish workflows on that fork branch only: {names}")
    else:
        lines.append("  3. no deploy/publish workflows detected; nothing to disable")
    lines.append("  4. apply a fix on the fork branch yourself (or with an agent) and push")
    lines.append(f"  5. wait for full CI on the fork branch, then: darkrig judge {plan['fork']} --branch {plan['branch']}")
    lines.append("")
    lines.append(UPSTREAM_PR_FORBIDDEN + ".")
    return "\n".join(lines) + "\n"


def execute_plan(gh: GitHub, plan: dict[str, Any], *, max_wait: float = 30.0) -> dict[str, Any]:
    """Create the user's fork and try/fix-* branch. Never opens a pull request."""
    owner, name = parse_repo(plan["upstream"])
    fork_owner = plan["fork_owner"]
    branch = plan["branch"]
    sha = plan.get("base_sha")
    fork = _ensure_fork(gh, owner, name, fork_owner, max_wait=max_wait)
    if not sha:
        overview = repo_overview(gh, fork_owner, name)
        sha = overview.get("head_sha")
    if not sha:
        raise DarkrigError(f"could not resolve a base SHA for {fork}")
    _ensure_branch(gh, fork_owner, name, branch, sha)
    disabled = []
    for path in plan.get("deploy_workflows") or []:
        _disable_workflow(gh, fork_owner, name, path, branch)
        disabled.append(path)
    result = dict(plan)
    result.update({"execute": True, "fork_created_or_reused": fork, "disabled_workflows": disabled, "base_sha": sha})
    result["will_open_upstream_pr"] = False
    return result


def open_upstream_pull_request(*_args: Any, **_kwargs: Any) -> None:
    """Intentionally unimplemented and always refused."""
    raise DarkrigError(UPSTREAM_PR_FORBIDDEN)


def _ensure_fork(gh: GitHub, owner: str, name: str, fork_owner: str, *, max_wait: float) -> str:
    from .errors import GitHubError

    # Already have it?
    try:
        existing = gh.get(f"/repos/{fork_owner}/{name}")
        if existing.get("fork") or existing.get("full_name") == f"{fork_owner}/{name}":
            return existing.get("full_name") or f"{fork_owner}/{name}"
    except GitHubError as exc:
        if exc.status != 404:
            raise
    gh.post(f"/repos/{owner}/{name}/forks", body={})
    # Poll until the fork exists. Tests can set max_wait=0 after the first GET.
    waited = 0.0
    delay = 1.0
    while waited <= max_wait:
        try:
            existing = gh.get(f"/repos/{fork_owner}/{name}")
            return existing.get("full_name") or f"{fork_owner}/{name}"
        except GitHubError as exc:
            if exc.status != 404:
                raise
        gh.sleep(delay)
        waited += delay
    raise DarkrigError(f"timed out waiting for fork {fork_owner}/{name} to appear")


def _ensure_branch(gh: GitHub, owner: str, repo: str, branch: str, sha: str) -> None:
    from .errors import GitHubError

    ref = f"refs/heads/{branch}"
    try:
        gh.get(f"/repos/{owner}/{repo}/git/ref/{ref}")
        return
    except GitHubError as exc:
        if exc.status != 404:
            # some APIs use refs/ not ref/
            pass
    try:
        gh.get(f"/repos/{owner}/{repo}/git/refs/heads/{branch}")
        return
    except GitHubError as exc:
        if exc.status != 404:
            raise
    gh.post(f"/repos/{owner}/{repo}/git/refs", body={"ref": ref, "sha": sha})


def _disable_workflow(gh: GitHub, owner: str, repo: str, path: str, branch: str) -> None:
    import base64

    text, sha = gh.get_file_text(owner, repo, path, branch)
    if "disabled by darkrig" in text.lower():
        return
    content = base64.b64encode(DISABLED_WORKFLOW.encode("utf-8")).decode("ascii")
    gh.put(
        f"/repos/{owner}/{repo}/contents/{path}",
        body={
            "message": f"darkrig: disable deploy/publish workflow {path} on fork branch only",
            "content": content,
            "sha": sha,
            "branch": branch,
        },
    )
