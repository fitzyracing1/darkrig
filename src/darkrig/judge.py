"""Decide whether a fork branch is honestly lit: CI success + fakegreen-clean diff."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any, Callable, Optional

from .errors import DarkrigError, JudgeFailed
from .github import GitHub, parse_repo
from .inspect_ci import latest_completed_run, list_workflow_paths, repo_overview

FAKEGREEN_CMD = ["npx", "--yes", "fakegreen", "--diff", "-"]


def judge(
    gh: GitHub,
    spec: str,
    *,
    branch: str,
    fork: Optional[str] = None,
    base: Optional[str] = None,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
) -> dict[str, Any]:
    """Return a verdict dict, or raise JudgeFailed if the light is dark or fakegreen flags the diff."""
    up_owner, up_name = parse_repo(spec)
    if fork:
        f_owner, f_name = parse_repo(fork)
    else:
        f_owner, f_name = up_owner, up_name
    overview = repo_overview(gh, f_owner, f_name)
    paths = list_workflow_paths(gh, f_owner, f_name, branch)
    if not paths:
        paths = list_workflow_paths(gh, f_owner, f_name, overview["default_branch"])
    run = latest_completed_run(gh, f_owner, f_name, branch, paths or None)
    if run is None:
        raise DarkrigError(f"no completed Actions run on {f_owner}/{f_name}@{branch}")
    lit = run.get("conclusion") == "success"
    base_ref = base or overview.get("default_branch") or "HEAD"
    diff = fetch_diff(gh, f_owner, f_name, base_ref, branch)
    green = run_fakegreen(diff, runner=runner)
    verdict = {
        "fork": f"{f_owner}/{f_name}",
        "branch": branch,
        "base": base_ref,
        "lit": lit,
        "run": run,
        "fakegreen_clean": green["clean"],
        "fakegreen": green,
        "success": bool(lit and green["clean"]),
        "rule": "fork CI conclusion is success AND fakegreen reports no findings",
    }
    if not verdict["success"]:
        reasons = []
        if not lit:
            reasons.append(f"fork CI concluded {run.get('conclusion')!r}, not success")
        if not green["clean"]:
            reasons.append("fakegreen flagged skipped tests or weakened assertions")
        raise JudgeFailed("; ".join(reasons), verdict)
    return verdict


def fetch_diff(gh: GitHub, owner: str, repo: str, base: str, head: str) -> str:
    data = gh.get(f"/repos/{owner}/{repo}/compare/{base}...{head}")
    patches: list[str] = []
    for file in data.get("files") or []:
        patch = file.get("patch")
        filename = file.get("filename") or "file"
        if patch:
            patches.append(f"--- a/{filename}\n+++ b/{filename}\n{patch}\n")
    return "".join(patches)


def run_fakegreen(
    diff: str,
    *,
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
) -> dict[str, Any]:
    run = runner or subprocess.run
    if runner is None and shutil.which("npx") is None:
        raise DarkrigError("npx is not on PATH; install Node.js 18+ to run fakegreen")
    try:
        proc = run(
            FAKEGREEN_CMD,
            input=diff,
            capture_output=True,
            text=True,
            timeout=180,
        )
    except FileNotFoundError as exc:
        raise DarkrigError("npx is not on PATH; install Node.js 18+ to run fakegreen") from exc
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    # fakegreen: 0 clean, 1 findings at or above fail-on, 2 usage/git error
    if proc.returncode == 2:
        raise DarkrigError((stderr or stdout or "fakegreen failed").strip()[:400])
    findings = _parse_findings(stdout + "\n" + stderr)
    return {
        "clean": proc.returncode == 0,
        "returncode": proc.returncode,
        "findings": findings,
        "stdout": stdout,
        "stderr": stderr,
    }


def _parse_findings(text: str) -> list[str]:
    findings: list[str] = []
    needles = (
        "skipped test",
        "skip test",
        "deleted test",
        "weakened assert",
        "weaken assertion",
        "@ts-ignore",
        "|| true",
        "fake green",
    )
    for line in text.splitlines():
        lowered = line.lower()
        if line.strip() and any(needle in lowered for needle in needles):
            findings.append(line.strip())
    return findings


def format_verdict(verdict: dict[str, Any]) -> str:
    lit = "lit" if verdict.get("lit") else "dark"
    fg = "clean" if verdict.get("fakegreen_clean") else "FINDINGS"
    ok = "PASS" if verdict.get("success") else "FAIL"
    run = verdict.get("run") or {}
    lines = [
        f"{ok}: {verdict.get('fork')}@{verdict.get('branch')} is {lit}, fakegreen {fg}",
        f"rule: {verdict.get('rule')}",
        f"run:  {run.get('html_url') or run.get('conclusion')}",
    ]
    for finding in (verdict.get("fakegreen") or {}).get("findings") or []:
        lines.append(f"  - {finding}")
    return "\n".join(lines) + "\n"
