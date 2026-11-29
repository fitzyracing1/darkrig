"""Local YAML/JSON catalog of dark-CI fixtures."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from .errors import DarkrigError

SCHEMA_VERSION = 1
DEFAULT_PATH = Path("darkrig-catalog.yaml")


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_catalog() -> dict[str, Any]:
    return {"version": SCHEMA_VERSION, "updated_at": utcnow(), "fixtures": []}


def load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return default_catalog()
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text) if text.strip() else default_catalog()
    else:
        data = yaml.safe_load(text) or default_catalog()
    if not isinstance(data, dict) or "fixtures" not in data:
        raise DarkrigError(f"catalog {path} is missing a fixtures list")
    data.setdefault("version", SCHEMA_VERSION)
    data.setdefault("fixtures", [])
    return data


def save(path: Path, data: dict[str, Any]) -> None:
    data = dict(data)
    data["version"] = SCHEMA_VERSION
    data["updated_at"] = utcnow()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".json":
        path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        return
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def fixture_id(
    repo: str,
    branch: Optional[str] = None,
    *,
    default_branch: Optional[str] = None,
) -> str:
    """Stable catalog id. The default branch keeps owner__repo for compatibility."""
    base = repo.replace("/", "__")
    if not branch or (default_branch is not None and branch == default_branch):
        return base
    return f"{base}__{branch.replace('/', '__')}"


def upsert(data: dict[str, Any], fixture: dict[str, Any]) -> dict[str, Any]:
    fixtures = list(data.get("fixtures") or [])
    key = fixture["id"]
    fixtures = [f for f in fixtures if f.get("id") != key]
    fixtures.append(fixture)
    fixtures.sort(key=lambda f: f.get("id") or "")
    data["fixtures"] = fixtures
    return data


def get(
    data: dict[str, Any],
    repo: str,
    branch: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if branch:
        key = fixture_id(repo, branch)
        for fixture in data.get("fixtures") or []:
            if fixture.get("id") == key:
                return fixture
            if fixture.get("repo") == repo and fixture.get("branch") == branch:
                return fixture
        # Default-branch fixtures keep the unsuffixed id.
        key_default = fixture_id(repo)
        for fixture in data.get("fixtures") or []:
            if fixture.get("id") == key_default and fixture.get("repo") == repo:
                inspected = fixture.get("branch") or fixture.get("default_branch")
                if inspected == branch:
                    return fixture
        return None
    key = fixture_id(repo)
    for fixture in data.get("fixtures") or []:
        if fixture.get("id") == key:
            return fixture
    for fixture in data.get("fixtures") or []:
        if fixture.get("repo") != repo:
            continue
        inspected = fixture.get("branch") or fixture.get("default_branch")
        if inspected and fixture.get("default_branch") and inspected == fixture.get("default_branch"):
            return fixture
    return None


def fixtures_for(
    data: dict[str, Any],
    repo: Optional[str] = None,
    branch: Optional[str] = None,
) -> list[dict[str, Any]]:
    items = list(data.get("fixtures") or [])
    if repo:
        items = [fx for fx in items if fx.get("repo") == repo]
    if branch:
        items = [fx for fx in items if (fx.get("branch") or fx.get("default_branch")) == branch]
    return items
