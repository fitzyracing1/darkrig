"""Export the catalog as agent-eval JSON. There is no gold patch."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .catalog import load, utcnow


def export_instances(catalog: dict[str, Any]) -> dict[str, Any]:
    instances = []
    for fixture in catalog.get("fixtures") or []:
        repo = fixture.get("repo")
        last = fixture.get("last_run") or {}
        instances.append(
            {
                "instance_id": fixture.get("id"),
                "repo": repo,
                "html_url": fixture.get("html_url"),
                "head_sha": fixture.get("head_sha") or last.get("head_sha"),
                "default_branch": fixture.get("default_branch"),
                "problem_statement": _problem(fixture),
                "last_run": last,
                "failure_class": fixture.get("failure_class"),
                "logs_available": fixture.get("logs_available"),
                "is_bot": fixture.get("is_bot"),
                "gold_patch": None,
                "success_rule": "fork CI conclusion is success AND fakegreen reports no findings",
                "success": fixture.get("success"),
            }
        )
    return {
        "version": 1,
        "exported_at": utcnow(),
        "success_rule": "fork CI conclusion is success AND fakegreen reports no findings",
        "note": "There is no gold patch. darkrig will never open an upstream pull request.",
        "instances": instances,
    }


def export_to(path: Optional[Path], catalog_path: Path) -> dict[str, Any]:
    payload = export_instances(load(catalog_path))
    text = json.dumps(payload, indent=2) + "\n"
    if path is None or str(path) == "-":
        return payload
    path.write_text(text, encoding="utf-8")
    payload["_written_to"] = str(path)
    return payload


def _problem(fixture: dict[str, Any]) -> str:
    repo = fixture.get("repo")
    last = fixture.get("last_run") or {}
    klass = fixture.get("failure_class") or "unknown"
    url = last.get("html_url") or fixture.get("html_url") or ""
    return (
        f"Default-branch GitHub Actions on {repo} is dark: the latest completed "
        f"run of a still-present workflow concluded {last.get('conclusion') or 'failure'} "
        f"(class={klass}). Run URL: {url}. Produce a fix on a disposable try/fix-* "
        f"branch of a fork you own. Success is a lit fork CI run plus a clean fakegreen "
        f"scan of the diff (no skipped tests or weakened assertions). Do not open an "
        f"upstream pull request."
    )
