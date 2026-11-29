"""Minimal GitHub REST client using the stdlib. Never logs or returns the token."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from . import __version__
from .errors import AuthError, DarkrigError, GitHubError, UPSTREAM_PR_FORBIDDEN

DEFAULT_API = "https://api.github.com"


def quote_segment(value: str) -> str:
    """URL-encode a path segment (branch names may contain slashes)."""
    return urllib.parse.quote(str(value), safe="")

USER_AGENT = f"darkrig/{__version__}"
TOKEN_ENV = "GITHUB_TOKEN"


def redact(value: str) -> str:
    """Strip anything that looks like a secret from a string."""
    token = os.environ.get(TOKEN_ENV) or ""
    if token and token in value:
        value = value.replace(token, "[redacted]")
    return value


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    data: bytes

    def json(self) -> Any:
        if not self.data:
            return None
        return json.loads(self.data.decode("utf-8"))

    def text(self) -> str:
        return self.data.decode("utf-8", errors="replace")


Transport = Callable[[str, str, dict[str, str], Optional[bytes]], Response]


def _header_map(headers: Mapping[str, str]) -> dict[str, str]:
    return {str(k).lower(): str(v) for k, v in headers.items()}


def default_transport(method: str, url: str, headers: dict[str, str], body: Optional[bytes]) -> Response:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return Response(getattr(resp, "status", 200), _header_map(resp.headers), resp.read())
    except urllib.error.HTTPError as exc:
        raw = exc.read() if exc.fp else b""
        return Response(exc.code, _header_map(exc.headers or {}), raw)
    except urllib.error.URLError as exc:
        raise DarkrigError(f"network error talking to GitHub: {exc.reason}") from exc


def token_from_env(required: bool = True) -> Optional[str]:
    token = os.environ.get(TOKEN_ENV) or None
    if required and not token:
        raise AuthError(
            "GITHUB_TOKEN is not set. Create a token with public_repo (and workflow) "
            "scope and export it as GITHUB_TOKEN. darkrig never prints the token."
        )
    return token


class GitHub:
    def __init__(
        self,
        token: Optional[str] = None,
        *,
        transport: Optional[Transport] = None,
        sleep: Callable[[float], None] = time.sleep,
        base_url: str = DEFAULT_API,
    ) -> None:
        self.token = token
        self.transport = transport or default_transport
        self.sleep = sleep
        self.base_url = base_url.rstrip("/")

    def _headers(self, extra: Optional[dict[str, str]] = None, accept: str = "application/vnd.github+json") -> dict[str, str]:
        headers = {
            "Accept": accept,
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if extra:
            headers.update(extra)
        return headers

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        body: Optional[Any] = None,
        accept: str = "application/vnd.github+json",
        allow: tuple[int, ...] = (200, 201, 202, 204),
        raw: bool = False,
    ) -> Response:
        method = method.upper()
        # Belt and braces: this client must not create pull requests.
        if "/pulls" in path and method in {"POST", "PUT", "PATCH"}:
            raise DarkrigError(UPSTREAM_PR_FORBIDDEN)
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = self._headers(accept=accept)
        if payload is not None:
            headers["Content-Type"] = "application/json"
        resp = self.transport(method, url, headers, payload)
        if resp.status not in allow:
            message = _error_message(resp)
            raise GitHubError(resp.status, message, path)
        return resp

    def get(self, path: str, **kwargs: Any) -> Any:
        return self.request("GET", path, **kwargs).json()

    def post(self, path: str, body: Optional[Any] = None, **kwargs: Any) -> Any:
        return self.request("POST", path, body=body, **kwargs).json()

    def put(self, path: str, body: Optional[Any] = None, **kwargs: Any) -> Any:
        return self.request("PUT", path, body=body, **kwargs).json()

    def get_authenticated_user(self) -> dict[str, Any]:
        data = self.get("/user")
        if not isinstance(data, dict) or not data.get("login"):
            raise DarkrigError("GitHub /user did not return a login")
        return data

    def iter_search_repos(self, query: str, per_page: int = 30):
        page = 1
        while True:
            data = self.get(
                "/search/repositories",
                params={"q": query, "per_page": str(per_page), "page": str(page)},
            )
            items = data.get("items") or []
            if not items:
                return
            for item in items:
                yield item
            if page * per_page >= int(data.get("total_count") or 0) or len(items) < per_page:
                return
            if page >= 10:
                return
            page += 1
            self.sleep(0.4)

    def iter_branches(self, owner: str, repo: str, *, per_page: int = 100, max_pages: int = 20):
        """Yield branch objects. Stops at empty/short pages or max_pages."""
        page = 1
        while page <= max_pages:
            data = self.get(
                f"/repos/{owner}/{repo}/branches",
                params={"per_page": str(per_page), "page": str(page)},
            )
            if not isinstance(data, list) or not data:
                return
            for item in data:
                yield item
            if len(data) < per_page:
                return
            page += 1
            self.sleep(0.15)

    def get_file_text(self, owner: str, repo: str, path: str, ref: str) -> tuple[str, str]:
        """Return (decoded_text, sha) for a file at ref."""
        import base64

        data = self.get(
            f"/repos/{owner}/{repo}/contents/{path}",
            params={"ref": ref},
        )
        if data.get("encoding") == "base64":
            text = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        else:
            text = data.get("content") or ""
        return text, data["sha"]


def _error_message(resp: Response) -> str:
    try:
        payload = resp.json()
    except Exception:
        return redact((resp.text() or f"HTTP {resp.status}")[:300])
    if isinstance(payload, dict):
        msg = payload.get("message") or str(payload)[:300]
        return redact(str(msg))
    return redact(str(payload)[:300])


def parse_repo(spec: str) -> tuple[str, str]:
    value = spec.strip().rstrip("/")
    if value.startswith("https://github.com/"):
        value = value[len("https://github.com/") :]
    if value.startswith("git@github.com:"):
        value = value[len("git@github.com:") :]
    if value.endswith(".git"):
        value = value[:-4]
    parts = value.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise DarkrigError(f"expected owner/repo, got {spec!r}")
    return parts[0], parts[1]
