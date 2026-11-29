"""Recorded GitHub API fixtures. Tests must not touch the network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from darkrig.github import GitHub, Response

FIXTURES = Path(__file__).parent / "fixtures" / "github"


def load_json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _norm(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    return parsed.path.rstrip("/"), parsed.query


class FakeGitHub:
    """Route method+path to recorded payloads. Records every call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.routes: dict[tuple[str, str], Any] = {}
        self.query_routes: dict[tuple[str, str, str], Any] = {}
        self.status_overrides: dict[tuple[str, str], int] = {}

    def add(self, method: str, path: str, payload: Any, status: int = 200, query: str | None = None) -> None:
        key_path = path if path.startswith("/") else "/" + path
        if query is not None:
            self.query_routes[(method.upper(), key_path, query)] = (status, payload)
        else:
            self.routes[(method.upper(), key_path)] = (status, payload)

    def transport(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> Response:
        if "authorization" in {k.lower() for k in headers}:
            # The client may send a token; tests must never see it leak into errors.
            assert "[redacted]" not in (headers.get("Authorization") or "")
        path, query = _norm(url)
        # drop host if a full URL
        if path.startswith("/"):
            pass
        parsed = urlparse(url)
        path = parsed.path
        self.calls.append((method.upper(), path, json.loads(body) if body else None))
        status, payload = self._lookup(method.upper(), path, parsed.query)
        if isinstance(payload, (bytes, bytearray)):
            data = bytes(payload)
        elif payload is None:
            data = b""
        else:
            data = json.dumps(payload).encode("utf-8")
        return Response(status, {"content-type": "application/json"}, data)

    def _lookup(self, method: str, path: str, query: str) -> tuple[int, Any]:
        paths = [path]
        decoded = unquote(path)
        if decoded != path:
            paths.append(decoded)
        for candidate in paths:
            if (method, candidate, query) in self.query_routes:
                return self.query_routes[(method, candidate, query)]
            for (m, p, q), value in self.query_routes.items():
                if m == method and p == candidate and _qs_equal(q, query):
                    return value
            if (method, candidate) in self.routes:
                return self.routes[(method, candidate)]
        return 404, {"message": "Not Found"}

    def client(self, token: str = "test-token") -> GitHub:
        return GitHub(token, transport=self.transport, sleep=lambda _s: None)


def _qs_equal(a: str, b: str) -> bool:
    return parse_qs(a, keep_blank_values=True) == parse_qs(b, keep_blank_values=True)


@pytest.fixture
def api() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def seed_api(api: FakeGitHub) -> FakeGitHub:
    """A recorded search with one dark bot, one green repo, one stale bot."""
    search = load_json("search_repos.json")
    api.add("GET", "/search/repositories", search)
    for name in ("darkbot", "greenie", "stalebot"):
        repo = load_json(f"repo_{name}.json")
        owner = repo["owner"]["login"]
        repo_name = repo["name"]
        api.add("GET", f"/repos/{owner}/{repo_name}", repo)
        api.add(
            "GET",
            f"/repos/{owner}/{repo_name}/branches/{repo['default_branch']}",
            load_json(f"branch_{name}.json"),
        )
        api.add(
            "GET",
            f"/repos/{owner}/{repo_name}/contents/.github/workflows",
            load_json(f"workflows_{name}.json"),
        )
        api.add(
            "GET",
            f"/repos/{owner}/{repo_name}/actions/runs",
            load_json(f"runs_{name}.json"),
        )
    log_text = (FIXTURES / "logs_darkbot.txt").read_bytes()
    api.add("GET", "/repos/octo/darkbot/actions/runs/11/logs", log_text)
    api.add("GET", "/user", {"login": "fitzyracing1", "id": 1})
    api.add("GET", "/repos/octo/darkbot/contents/.github/workflows/ci.yml", load_json("file_ci.yml.json"))
    api.add("GET", "/repos/octo/darkbot/contents/.github/workflows/publish.yml", load_json("file_publish.yml.json"))
    return api


def seed_armbot_routes(api: FakeGitHub) -> FakeGitHub:
    """Recorded official/distro lines plus feature, abi-test, -break, and mergify branches."""
    repo = load_json("repo_armbot.json")
    api.add("GET", "/repos/octo/armbot", repo)
    api.add("GET", "/repos/octo/armbot/branches", load_json("branches_armbot.json"))
    for raw, fixture in (
        ("main", "branch_armbot_main.json"),
        ("humble", "branch_armbot_humble.json"),
        ("foxy", "branch_armbot_foxy.json"),
        ("release/kilted", "branch_armbot_release__kilted.json"),
        ("mergify/bp-humble", "branch_armbot_mergify__bp-humble.json"),
        ("feature/new-ik", "branch_armbot_feature__new-ik.json"),
        ("abi-test/rmw", "branch_armbot_abi-test__rmw.json"),
        ("rcl-break", "branch_armbot_rcl-break.json"),
    ):
        api.add("GET", f"/repos/octo/armbot/branches/{raw}", load_json(fixture))
        api.add(
            "GET",
            "/repos/octo/armbot/contents/.github/workflows",
            load_json("workflows_armbot.json"),
            query=f"ref={raw}",
        )
    # fallback without query so list_workflow_paths still hits
    api.add(
        "GET",
        "/repos/octo/armbot/contents/.github/workflows",
        load_json("workflows_armbot.json"),
    )
    run_map = {
        "main": "runs_armbot_main.json",
        "humble": "runs_armbot_humble.json",
        "foxy": "runs_armbot_foxy.json",
        "release/kilted": "runs_armbot_release_kilted.json",
        "mergify/bp-humble": "runs_armbot_mergify.json",
    }
    for branch, fixture in run_map.items():
        api.add(
            "GET",
            "/repos/octo/armbot/actions/runs",
            load_json(fixture),
            query=f"branch={branch}&per_page=30",
        )
    api.add("GET", "/user", {"login": "fitzyracing1", "id": 1})
    api.add("GET", "/repos/octo/armbot/contents/.github/workflows/ci.yml", load_json("file_ci.yml.json"))
    api.add(
        "GET",
        "/repos/octo/armbot/contents/.github/workflows/publish.yml",
        load_json("file_publish.yml.json"),
    )
    return api


@pytest.fixture
def armbot_api(api: FakeGitHub) -> FakeGitHub:
    return seed_armbot_routes(api)

